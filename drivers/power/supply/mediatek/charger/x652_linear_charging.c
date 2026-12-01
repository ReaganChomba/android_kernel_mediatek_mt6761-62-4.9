// SPDX-License-Identifier: GPL-2.0
/*
 * X652 charger-manager LinearCharging, reconstructed from the stock Image-elf.
 * Evidence and framework adaptations: Documentation/x652-linear-charging.md.
 * This uses native charger_manager/charger_class declarations, not stock offsets.
 */
#include <linux/delay.h>
#include <linux/err.h>
#include <linux/kthread.h>
#include <linux/of.h>
#include <linux/pinctrl/consumer.h>
#include <linux/platform_device.h>
#include <linux/slab.h>
#include <linux/time.h>
#include <mt-plat/mtk_boot.h>
#include <mt-plat/mtk_thermal_monitor.h>
#include <mt-plat/mtk_auxadc_intf.h>
#include <mt-plat/upmu_common.h>
#include <mach/upmu_sw.h>
#include "mtk_charger_intf.h"

/* Actual native declarations: auxadc/mtk_auxadc.h and battery_internal.h. */
extern int IMM_GetOneChannelValue_Cali(int channel, int *voltage);
extern int force_get_tbat(bool update);
extern int pmic_get_avg_charging_current(void);

#define X652_CHR_DUAL 16
#define X652_DUAL_RAMP 2
#define X652_DUAL_HOLD 3
#define X652_DUAL_STOP 4

struct x652_linear {
	int state;
	bool disable_charging;
	struct mutex current_lock;
	u32 total_seconds, cc_seconds, topoff_seconds;
	struct timespec topoff_begin, charging_begin;
	u32 recharge_offset, topoff_voltage, full_current;
	u32 full_count;
	struct charger_manager *info;
	struct pinctrl *pinctrl;
	struct pinctrl_state *pins_init, *pins_high, *pins_low;
	struct mutex dual_lock;
	int adapter, dual_state, dual_current;
	bool dual_enabled, dual_blocked, dual_hot, wake_worker, stopping;
	u32 dual_max_seconds, dual_max_current, dual_low_current;
	u32 dual_max_mv, dual_drop_mv, step1_mv, step1_ua, step2_mv, step2_ua;
	struct timespec dual_begin;
	struct hrtimer dual_timer;
	wait_queue_head_t dual_wait;
	struct task_struct *dual_thread;
};

/* Stock change_current_by_pcb_temp, default (no factory override) coefficients. */
static int x652_pcb_reduction(int temperature)
{
	if (temperature == -127000)
		return 0;
	if ((u32)(temperature - 41001) <= 1999)
		return 200 * temperature - 8200000;
	if (temperature >= 43001)
		return max(100 * temperature - 3900000, 0);
	return 0;
}

static void x652_select_cv(struct charger_manager *info)
{
	u32 cv = info->data.battery_cv;

	if (info->enable_sw_jeita && info->sw_jeita.cv)
		cv = info->sw_jeita.cv;
	else
		mtk_get_dynamic_cv(info, &cv);
	charger_dev_set_constant_voltage(info->chg1_dev, cv);
}

static int x652_select_current(struct charger_manager *info)
{
	struct x652_linear *alg = info->algorithm_data;
	struct charger_data *data = &info->chg1_data;
	u32 minimum = 0;
	int ret, mode, reduction, base;

	mutex_lock(&alg->current_lock);
	if (data->force_charging_current > 0) {
		data->charging_current_limit = data->force_charging_current;
	} else if (info->usb_unlimited &&
		(info->chr_type == STANDARD_HOST || info->chr_type == CHARGING_HOST)) {
		data->charging_current_limit = info->data.ac_charger_current;
	} else {
		switch (info->chr_type) {
		case STANDARD_HOST:
			mode = get_boot_mode();
			data->charging_current_limit =
				(mode == NORMAL_BOOT || mode == KERNEL_POWER_OFF_CHARGING_BOOT ||
				 mode == LOW_POWER_OFF_CHARGING_BOOT) ?
				info->data.usb_charger_current : 500000;
			break;
		case CHARGING_HOST:
			data->charging_current_limit = info->data.charging_host_charger_current;
			break;
		case NONSTANDARD_CHARGER:
			data->charging_current_limit = info->data.non_std_ac_charger_current;
			break;
		case STANDARD_CHARGER:
			data->charging_current_limit = battery_get_uisoc() < 11 ?
				1200000 : info->data.ac_charger_current;
			break;
		case APPLE_1_0A_CHARGER:
			data->charging_current_limit = info->data.apple_1_0a_charger_current;
			break;
		case APPLE_2_1A_CHARGER:
			data->charging_current_limit = info->data.apple_2_1a_charger_current;
			break;
		default:
			data->charging_current_limit = 0;
			break;
		}
		if (info->enable_sw_jeita && info->sw_jeita.sm == TEMP_T0_TO_T1)
			data->charging_current_limit = 350000;
		/* Stock set_jeita_charging_current applies to standard adapters only. */
		if (info->chr_type == STANDARD_CHARGER) {
			switch (info->sw_jeita.sm) {
			case TEMP_BELOW_T0:
				data->input_current_limit = 800000;
				data->charging_current_limit = 0;
				break;
			case TEMP_T0_TO_T1:
			case TEMP_T1_TO_T2:
				data->input_current_limit = 800000;
				data->charging_current_limit = 800000;
				break;
			case TEMP_T2_TO_T3:
			case TEMP_T3_TO_T4:
				data->input_current_limit = 1880000;
				data->charging_current_limit = 1880000;
				break;
			case TEMP_ABOVE_T4:
				data->input_current_limit = 1000000;
				data->charging_current_limit = 0;
				break;
			}
			mode = get_boot_mode();
			if (mode != KERNEL_POWER_OFF_CHARGING_BOOT &&
			    mode != LOW_POWER_OFF_CHARGING_BOOT &&
			    info->sw_jeita.sm != TEMP_BELOW_T0 &&
			    info->sw_jeita.sm != TEMP_ABOVE_T4) {
				base = info->data.ac_charger_current;
				reduction = max(base - data->charging_current_limit,
					x652_pcb_reduction(mtk_thermal_get_temp(MTK_THERMAL_SENSOR_AP)));
				if (reduction >= base)
					reduction = base - 1180000;
				reduction = max(reduction, 0);
				data->charging_current_limit = max(base - reduction, 1180000);
				data->input_current_limit = data->charging_current_limit;
			}
		}
	}
	/* Native cooling clients own these limits; retain their effective ceiling. */
	if (data->thermal_charging_current_limit >= 0)
		data->charging_current_limit = min(data->charging_current_limit,
			data->thermal_charging_current_limit);
	ret = charger_dev_get_min_charging_current(info->chg1_dev, &minimum);
	if (ret != -ENOTSUPP && data->charging_current_limit < minimum)
		data->charging_current_limit = 0;
	charger_dev_set_charging_current(info->chg1_dev, data->charging_current_limit);
	if (data->charging_current_limit > 0 && info->can_charging &&
	    !alg->disable_charging)
		charger_dev_enable(info->chg1_dev, true);
	mutex_unlock(&alg->current_lock);
	return 0;
}

static void x652_turn_on(struct charger_manager *info)
{
	struct x652_linear *alg = info->algorithm_data;
	int mode = get_boot_mode();

	if (alg->state == CHR_ERROR || mode == META_BOOT || mode == ADVMETA_BOOT) {
		charger_dev_enable(info->chg1_dev, false);
		return;
	}
	x652_select_current(info);
	if (!info->chg1_data.charging_current_limit) {
		charger_dev_enable(info->chg1_dev, false);
		return;
	}
	x652_select_cv(info);
	charger_dev_enable(info->chg1_dev, info->can_charging && !alg->disable_charging);
}

static void x652_dual_end(struct x652_linear *alg)
{
	mutex_lock(&alg->dual_lock);
	if (alg->dual_state != X652_DUAL_STOP) {
		alg->dual_state = X652_DUAL_STOP;
		_wake_up_charger(alg->info);
	}
	mutex_unlock(&alg->dual_lock);
}

static int x652_dual_safety(struct x652_linear *alg)
{
	int voltage = pmic_get_battery_voltage();
	int temperature = force_get_tbat(true);
	int sense = pmic_get_auxadc_value(9);
	int vbus = pmic_get_vbus();
	int i;

	if (voltage > alg->dual_max_mv) {
		alg->dual_blocked = true;
		goto stop;
	}
	if (alg->dual_state == X652_DUAL_HOLD) {
		if (vbus - sense > alg->dual_drop_mv) {
			alg->dual_blocked = true;
			goto stop;
		}
		for (i = 0; i < 5; i++) {
			if (pmic_get_register_value(PMIC_RGS_VBAT_CV_DET)) {
				alg->dual_blocked = true;
				goto stop;
			}
			msleep(10);
		}
	}
	if (temperature >= 42) {
		alg->dual_hot = true;
		alg->dual_blocked = true;
		goto stop;
	}
	if (temperature < 15 || voltage <= 3399)
		goto stop;
	return 0;
stop:
	x652_dual_end(alg);
	return -1;
}

static bool x652_dual_ready(struct x652_linear *alg)
{
	int temperature = force_get_tbat(true);

	if (temperature <= 37 && alg->adapter == 1 && alg->dual_enabled && alg->dual_hot) {
		alg->dual_hot = false;
		alg->dual_blocked = false;
	}
	if ((alg->adapter == 2 || (alg->adapter == 1 && alg->dual_enabled)) &&
	    !alg->dual_blocked && !x652_dual_safety(alg)) {
		alg->state = X652_CHR_DUAL;
		alg->dual_state = X652_DUAL_RAMP;
		get_monotonic_boottime(&alg->dual_begin);
		alg->wake_worker = true;
		wake_up(&alg->dual_wait);
		return true;
	}
	alg->state = CHR_CC;
	return false;
}

static enum hrtimer_restart x652_dual_timer(struct hrtimer *timer)
{
	struct x652_linear *alg = container_of(timer, struct x652_linear, dual_timer);

	WRITE_ONCE(alg->wake_worker, true);
	wake_up(&alg->dual_wait);
	return HRTIMER_NORESTART;
}

static int x652_dual_thread(void *argument)
{
	struct x652_linear *alg = argument;
	struct charger_manager *info = alg->info;
	struct timespec now, elapsed;
	int charge_ua, voltage;

	while (!kthread_should_stop()) {
		wait_event_interruptible(alg->dual_wait,
			READ_ONCE(alg->wake_worker) || kthread_should_stop());
		if (kthread_should_stop())
			break;
		WRITE_ONCE(alg->wake_worker, false);
		/* Serialize with the native manager's policy and plug transitions. */
		mutex_lock(&info->charger_lock);
		if (!info->can_charging || info->chr_type == CHARGER_UNKNOWN ||
		    alg->disable_charging || alg->state != X652_CHR_DUAL) {
			x652_dual_end(alg);
			goto next;
		}
		get_monotonic_boottime(&now);
		elapsed = timespec_sub(now, alg->dual_begin);
		if (elapsed.tv_sec >= alg->dual_max_seconds)
			x652_dual_end(alg);
		if (alg->dual_state == X652_DUAL_RAMP || alg->dual_state == X652_DUAL_HOLD) {
			charge_ua = alg->dual_current;
			voltage = pmic_get_battery_voltage();
			if (alg->dual_state == X652_DUAL_HOLD) {
				charge_ua = min(charge_ua + (int)alg->step2_ua, (int)alg->dual_max_current);
			} else {
				charge_ua = max(charge_ua, (int)alg->dual_low_current);
				if (voltage > alg->step2_mv)
					charge_ua += alg->step2_ua;
				else if (voltage > alg->step1_mv)
					charge_ua += alg->step1_ua;
				if (charge_ua >= alg->dual_max_current) {
					charge_ua = alg->dual_max_current;
					alg->dual_state = X652_DUAL_HOLD;
				}
			}
			alg->dual_current = charge_ua;
			/* Keep native thermal ceilings effective in this asynchronous path. */
			if (info->chg1_data.thermal_charging_current_limit >= 0)
				charge_ua = min(charge_ua, info->chg1_data.thermal_charging_current_limit);
			charger_dev_set_charging_current(info->chg1_dev, charge_ua);
			charger_dev_set_constant_voltage(info->chg1_dev, info->data.jeita_temp_t2_to_t3_cv);
			charger_dev_enable(info->chg1_dev, charge_ua > 0);
			msleep(200);
		}
		if (alg->dual_state != X652_DUAL_STOP)
			x652_dual_safety(alg);
next:
		if (alg->dual_state != X652_DUAL_STOP && !READ_ONCE(alg->stopping))
			hrtimer_start(&alg->dual_timer, ktime_set(1, 0), HRTIMER_MODE_REL);
		mutex_unlock(&info->charger_lock);
	}
	return 0;
}

static void x652_adaptor_check(struct x652_linear *alg)
{
	int high = 0, low = 0, ratio;

	if (alg->info->chr_type != STANDARD_CHARGER || IS_ERR_OR_NULL(alg->pinctrl) ||
	    IS_ERR_OR_NULL(alg->pins_high) || IS_ERR_OR_NULL(alg->pins_low))
		return;
	/* Stock hw_charging_get_charger_type calls this after DCP classification. */
	pmic_set_register_value(PMIC_RG_CHRWDT_EN, 0);
	pmic_set_register_value(PMIC_RG_CHR_EN, 0);
	pinctrl_select_state(alg->pinctrl, alg->pins_high);
	msleep(50);
	IMM_GetOneChannelValue_Cali(2, &high);
	pinctrl_select_state(alg->pinctrl, alg->pins_low);
	msleep(50);
	IMM_GetOneChannelValue_Cali(2, &low);
	if (high > 0) {
		ratio = low * 1000 / high;
		alg->adapter = ratio <= 409 ? 0 : ratio < 480 ? 1 : ratio < 580 ? 2 : 3;
	}
	pinctrl_select_state(alg->pinctrl, alg->pins_high);
}

static int x652_plug_in(struct charger_manager *info)
{
	struct x652_linear *alg = info->algorithm_data;

	alg->state = CHR_CC;
	alg->disable_charging = false;
	info->polling_interval = CHARGING_INTERVAL;
	get_monotonic_boottime(&alg->charging_begin);
	x652_adaptor_check(alg);
	charger_manager_notifier(info, CHARGER_NOTIFY_START_CHARGING);
	return 0;
}

static int x652_plug_out(struct charger_manager *info)
{
	struct x652_linear *alg = info->algorithm_data;

	alg->total_seconds = alg->cc_seconds = alg->topoff_seconds = 0;
	mutex_lock(&alg->dual_lock);
	alg->state = CHR_CC;
	alg->dual_state = X652_DUAL_STOP;
	alg->adapter = 3;
	alg->dual_blocked = alg->dual_hot = false;
	alg->dual_current = alg->dual_low_current;
	mutex_unlock(&alg->dual_lock);
	charger_manager_notifier(info, CHARGER_NOTIFY_STOP_CHARGING);
	return 0;
}

static int x652_do_charging(struct charger_manager *info, bool enable)
{
	struct x652_linear *alg = info->algorithm_data;

	alg->disable_charging = !enable;
	if (enable) {
		alg->state = CHR_CC;
		get_monotonic_boottime(&alg->charging_begin);
		charger_manager_notifier(info, CHARGER_NOTIFY_NORMAL);
	} else {
		alg->state = CHR_ERROR;
		x652_dual_end(alg);
		charger_manager_notifier(info, CHARGER_NOTIFY_ERROR);
		charger_dev_enable(info->chg1_dev, false);
	}
	return 0;
}

static int x652_charger_event(struct notifier_block *nb, unsigned long event, void *argument)
{
	struct charger_manager *info = container_of(nb, struct charger_manager, chg1_nb);
	struct chgdev_notify *notification = argument;

	switch (event) {
	case CHARGER_DEV_NOTIFY_VBUS_OVP:
		info->vbusov_stat = notification->vbusov_stat;
		break;
	case CHARGER_DEV_NOTIFY_EOC:
		charger_manager_notifier(info, CHARGER_NOTIFY_EOC);
		break;
	case CHARGER_DEV_NOTIFY_RECHG:
		charger_manager_notifier(info, CHARGER_NOTIFY_START_CHARGING);
		break;
	case CHARGER_DEV_NOTIFY_SAFETY_TIMEOUT:
		info->safety_timeout = true;
		break;
	default:
		return NOTIFY_DONE;
	}
	if (!info->chg1_dev->is_polling_mode)
		_wake_up_charger(info);
	return NOTIFY_DONE;
}

static int x652_linear_run(struct charger_manager *info)
{
	struct x652_linear *alg = info->algorithm_data;
	struct timespec now, elapsed;
	u32 voltage, cv;
	int charge_ua, threshold, mode;

	charger_dev_kick_wdt(info->chg1_dev);
	get_monotonic_boottime(&now);
	switch (alg->state) {
	case CHR_CC:
		elapsed = timespec_sub(now, alg->charging_begin);
		alg->total_seconds = alg->cc_seconds = elapsed.tv_sec;
		alg->topoff_seconds = 0;
		if (x652_dual_ready(alg))
			break;
		if (info->chr_type != STANDARD_HOST) {
			charger_dev_set_charging_current(info->chg1_dev, 200000);
			msleep(200);
			charger_dev_enable(info->chg1_dev, false);
			msleep(1000);
		}
		voltage = battery_get_bat_voltage() * 1000;
		if (voltage > alg->topoff_voltage) {
			alg->state = CHR_TOPOFF;
			get_monotonic_boottime(&alg->topoff_begin);
		}
		x652_turn_on(info);
		break;
	case CHR_TOPOFF:
		elapsed = timespec_sub(now, alg->charging_begin);
		alg->total_seconds = elapsed.tv_sec;
		alg->cc_seconds = 0;
		elapsed = timespec_sub(now, alg->topoff_begin);
		alg->topoff_seconds = elapsed.tv_sec;
		x652_turn_on(info);
		if ((alg->topoff_seconds >> 4) > 674)
			goto full;
		threshold = alg->full_current;
		mode = get_boot_mode();
		if (mode == KERNEL_POWER_OFF_CHARGING_BOOT || mode == LOW_POWER_OFF_CHARGING_BOOT) {
			threshold += 30000;
			charge_ua = pmic_get_avg_charging_current();
		} else {
			charge_ua = pmic_get_charging_current();
		}
		if (charge_ua * 1000 > threshold) {
			alg->full_count = 0;
		} else if (++alg->full_count >= 6) {
			alg->full_count = 0;
			charger_dev_do_event(info->chg1_dev, EVENT_EOC, 0);
			goto full;
		}
		break;
	case CHR_BATFULL:
		alg->total_seconds = alg->cc_seconds = alg->topoff_seconds = 0;
		x652_select_cv(info);
		info->polling_interval = CHARGING_FULL_INTERVAL;
		cv = info->enable_sw_jeita && info->sw_jeita.cv ?
			info->sw_jeita.cv : info->data.battery_cv;
		if ((u32)(battery_get_bat_voltage() * 1000) < cv - alg->recharge_offset) {
			alg->state = CHR_CC;
			charger_dev_do_event(info->chg1_dev, EVENT_RECHARGE, 0);
			info->enable_dynamic_cv = true;
			get_monotonic_boottime(&alg->charging_begin);
			info->polling_interval = CHARGING_INTERVAL;
		}
		break;
	case CHR_ERROR:
		if (info->enable_sw_jeita) {
			if (info->sw_jeita.sm == TEMP_BELOW_T0 || info->sw_jeita.sm == TEMP_ABOVE_T4)
				info->sw_jeita.error_recovery_flag = false;
			else if (!info->sw_jeita.error_recovery_flag) {
				info->sw_jeita.error_recovery_flag = true;
				alg->state = CHR_CC;
				get_monotonic_boottime(&alg->charging_begin);
			}
		}
		alg->total_seconds = alg->cc_seconds = alg->topoff_seconds = 0;
		charger_dev_enable(info->chg1_dev, false);
		break;
	case X652_CHR_DUAL:
		if (alg->dual_state == X652_DUAL_STOP)
			alg->state = CHR_CC;
		break;
	}
	if (info->enable_sw_safety_timer && alg->total_seconds >= info->data.max_charging_time)
		charger_dev_notify(info->chg1_dev, CHARGER_DEV_NOTIFY_SAFETY_TIMEOUT);
	charger_dev_dump_registers(info->chg1_dev);
	return 0;
full:
	alg->state = CHR_BATFULL;
	charger_dev_enable(info->chg1_dev, false);
	if (info->enable_sw_safety_timer && alg->total_seconds >= info->data.max_charging_time)
		charger_dev_notify(info->chg1_dev, CHARGER_DEV_NOTIFY_SAFETY_TIMEOUT);
	charger_dev_dump_registers(info->chg1_dev);
	return 0;
}

static void x652_linear_release(void *argument)
{
	struct x652_linear *alg = argument;

	WRITE_ONCE(alg->stopping, true);
	if (!IS_ERR_OR_NULL(alg->dual_thread))
		kthread_stop(alg->dual_thread);
	hrtimer_cancel(&alg->dual_timer);
}

static u32 x652_dt_u32(struct device_node *node, const char *name, u32 fallback)
{
	u32 value;

	return of_property_read_u32(node, name, &value) ? fallback : value;
}

int mtk_linear_charging_init(struct charger_manager *info)
{
	struct device *dev = &info->pdev->dev;
	struct device_node *node = dev->of_node;
	struct x652_linear *alg;
	int ret;

	info->chg1_dev = get_charger_by_name("primary_chg");
	if (!info->chg1_dev)
		return -EPROBE_DEFER;
	alg = devm_kzalloc(dev, sizeof(*alg), GFP_KERNEL);
	if (!alg)
		return -ENOMEM;
	alg->info = info;
	mutex_init(&alg->current_lock);
	mutex_init(&alg->dual_lock);
	init_waitqueue_head(&alg->dual_wait);
	hrtimer_init(&alg->dual_timer, CLOCK_MONOTONIC, HRTIMER_MODE_REL);
	alg->dual_timer.function = x652_dual_timer;
	alg->recharge_offset = x652_dt_u32(node, "recharge_offset", 150000);
	alg->topoff_voltage = x652_dt_u32(node, "topoff_voltage", 4200000);
	alg->full_current = x652_dt_u32(node, "chg_full_current", 150000);
	alg->dual_enabled = of_property_read_bool(node, "en_2a_dual_chg");
	alg->dual_max_seconds = x652_dt_u32(node, "max_dual_charger_time", 21600);
	alg->dual_max_current = x652_dt_u32(node, "max_dual_bat_cur", 1500000);
	alg->dual_low_current = x652_dt_u32(node, "low_dual_cur_bound", 1200000);
	alg->dual_max_mv = x652_dt_u32(node, "max_dual_cv1", 4450);
	alg->dual_drop_mv = x652_dt_u32(node, "vbus_to_rsense_drop", 520);
	alg->step1_mv = x652_dt_u32(node, "dual_step1_cv", 3400);
	alg->step1_ua = x652_dt_u32(node, "dual_step1_cc", 200000);
	alg->step2_mv = x652_dt_u32(node, "dual_step2_cv", 3800);
	alg->step2_ua = x652_dt_u32(node, "dual_step2_cc", 200000);
	alg->dual_current = alg->dual_low_current;
	alg->dual_state = X652_DUAL_STOP;
	alg->adapter = 3;
	alg->pinctrl = devm_pinctrl_get(dev);
	if (!IS_ERR(alg->pinctrl)) {
		alg->pins_init = pinctrl_lookup_state(alg->pinctrl, "dual_gpio_init");
		alg->pins_high = pinctrl_lookup_state(alg->pinctrl, "dual_gpio_high");
		alg->pins_low = pinctrl_lookup_state(alg->pinctrl, "dual_gpio_low");
	}
	if (IS_ERR_OR_NULL(alg->pinctrl) || IS_ERR_OR_NULL(alg->pins_high) ||
	    IS_ERR_OR_NULL(alg->pins_low))
		dev_warn(dev, "X652 dual-linear pins unavailable; adapter classification stays unknown\n");
	info->algorithm_data = alg;
	alg->dual_thread = kthread_run(x652_dual_thread, alg, "x652_dual_linear");
	if (IS_ERR(alg->dual_thread))
		return PTR_ERR(alg->dual_thread);
	ret = devm_add_action_or_reset(dev, x652_linear_release, alg);
	if (ret)
		return ret;
	info->do_algorithm = x652_linear_run;
	info->plug_in = x652_plug_in;
	info->plug_out = x652_plug_out;
	info->do_charging = x652_do_charging;
	info->do_event = x652_charger_event;
	info->change_current_setting = x652_select_current;
	dev_info(dev, "X652 LinearCharging registered, primary=%s\n",
		info->chg1_dev->props.alias_name);
	return 0;
}
