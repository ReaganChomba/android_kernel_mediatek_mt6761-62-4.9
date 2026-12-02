// SPDX-License-Identifier: GPL-2.0
/* X652 AW3644 reconstructed from stock Image-elf. See Documentation/x652-aw3644.md.
 * Native framework structures replace stock byte offsets. No donor current table.
 */
#include <linux/module.h>
#include <linux/err.h>
#include <linux/i2c.h>
#include <linux/platform_device.h>
#include <linux/pinctrl/consumer.h>
#include <linux/hrtimer.h>
#include <linux/workqueue.h>
#include <linux/mutex.h>
#include <linux/slab.h>
#include <linux/delay.h>
#include "flashlight-core.h"

#define AW_NAME "flashlights-aw3644"

struct aw_channel {
	struct hrtimer timer;
	struct work_struct work;
	struct aw_chip *chip;
};

struct aw_chip {
	struct i2c_client *client;
	struct mutex io_lock;
	struct aw_channel channel[2];
	unsigned int timeout[2];
	int level[2], pending[2], users, decouple, scenario;
};

static DEFINE_MUTEX(aw_lock);
static struct aw_chip *aw;
static struct pinctrl *aw_pins;
static struct pinctrl_state *aw_high, *aw_low;

/* Stock .rodata, not the similar LM3644/AW364x donor tables. */
static const u8 aw_torch0[] = { 50 };
static const u8 aw_flash0[] = { 5, 41 };
static const u8 aw_torch1[] = { 7, 24, 42, 59, 76, 93, 96, 102 };
static const u8 aw_flash1[] = {
	1, 5, 9, 13, 18, 22, 26, 31, 35, 39, 43, 48, 52, 56, 60,
	65, 69, 73, 77, 82, 86, 90, 95, 99, 103, 107, 112, 116, 117, 126
};

static int aw_read(struct aw_chip *chip, u8 reg)
{
	int ret;

	mutex_lock(&chip->io_lock);
	ret = i2c_smbus_read_byte_data(chip->client, reg);
	mutex_unlock(&chip->io_lock);
	if (ret < 0)
		dev_err(&chip->client->dev, "read reg %#x: %d\n", reg, ret);
	return ret;
}

static void aw_write(struct aw_chip *chip, u8 reg, u8 value)
{
	int ret;

	mutex_lock(&chip->io_lock);
	ret = i2c_smbus_write_byte_data(chip->client, reg, value);
	mutex_unlock(&chip->io_lock);
	if (ret < 0)
		dev_err(&chip->client->dev, "write reg %#x: %d\n", reg, ret);
}

static void aw_raw_brightness(struct aw_chip *chip, int channel,
			      unsigned int value, bool flash)
{
	u8 reg = flash ? 3 : 5;

	if (channel == 1) {
		if (chip->scenario == 1)
			aw_write(chip, reg, aw_read(chip, reg) & 0x7f);
		else
			aw_write(chip, reg, 0);
		reg++;
	}
	aw_write(chip, reg, value);
	udelay(3000);
}

static void aw_level(struct aw_chip *chip, int channel, int level)
{
	int limit = channel ? ARRAY_SIZE(aw_flash1) : ARRAY_SIZE(aw_flash0);
	int threshold = channel ? ARRAY_SIZE(aw_torch1) : ARRAY_SIZE(aw_torch0);

	level = clamp(level, 0, limit - 1);
	chip->level[channel] = level;
	if (channel)
		aw_raw_brightness(chip, channel,
			level < threshold ? aw_torch1[level] : aw_flash1[level],
			level >= threshold);
	else
		aw_raw_brightness(chip, channel,
			level < threshold ? aw_torch0[level] : aw_flash0[level],
			level >= threshold);
}

static void aw_enable(struct aw_chip *chip, int channel)
{
	u8 value;

	if (chip->pending[channel] == 2)
		value = channel ? 14 : 13;
	else {
		value = channel ? 10 : 9;
		if (chip->scenario == 1)
			value |= aw_read(chip, 1);
	}
	aw_write(chip, 1, value);
}

static void aw_uninit(struct aw_chip *chip)
{
	chip->pending[0] = chip->pending[1] = -1;
	chip->decouple = chip->scenario = 0;
	aw_write(chip, 1, 0);
	pinctrl_select_state(aw_pins, aw_low);
}

static void aw_put_locked(struct aw_chip *chip)
{
	if (--chip->users == 0)
		aw_uninit(chip);
	if (chip->users < 0)
		chip->users = 0;
}

static int aw_set_driver(int set)
{
	int ret = 0;

	mutex_lock(&aw_lock);
	if (!aw) {
		ret = -ENODEV;
		goto out;
	}
	if (set) {
		if (!aw->users) {
			aw->pending[0] = aw->pending[1] = 0;
			aw->decouple = aw->scenario = 0;
			pinctrl_select_state(aw_pins, aw_high);
			udelay(3000);
			aw_write(aw, 1, 0);
			aw_write(aw, 7, 9);
			aw_write(aw, 8, 31);
		}
		aw->users++;
	} else
		aw_put_locked(aw);
out:
	mutex_unlock(&aw_lock);
	return ret;
}

static int aw_open(void)
{
	return 0;
}

static int aw_release(void)
{
	return aw_set_driver(0);
}

static void aw_disable_work(struct work_struct *work)
{
	struct aw_channel *channel = container_of(work, struct aw_channel, work);

	/* Both stock channel workers turn off the complete chip, not one bit. */
	aw_write(channel->chip, 1, 0);
}

static enum hrtimer_restart aw_timer(struct hrtimer *timer)
{
	struct aw_channel *channel = container_of(timer, struct aw_channel, timer);

	schedule_work(&channel->work);
	return HRTIMER_NORESTART;
}

static int aw_ioctl(unsigned int command, unsigned long argument)
{
	struct flashlight_dev_arg *arg = (void *)argument;
	int channel = arg->channel, threshold, value, ret = 0;
	unsigned int timeout;

	/* Stock trusts framework channels; reject invalid input instead of OOB. */
	if (channel < 0 || channel > 1)
		return -EINVAL;
	mutex_lock(&aw_lock);
	if (!aw) {
		ret = -ENODEV;
		goto out;
	}
	switch (command) {
	case FLASH_IOC_SET_TIME_OUT_TIME_MS:
		aw->timeout[channel] = arg->arg;
		break;
	case FLASH_IOC_SET_DUTY:
		aw_level(aw, channel, arg->arg);
		break;
	case FLASH_IOC_SET_SCENARIO:
		aw->decouple = arg->arg & 2;
		aw->scenario = arg->arg & 3;
		break;
	case 20: /* Stock direct raw torch command, not an encoded ioctl number. */
	case 21: /* Stock direct raw strobe command. */
		value = clamp(arg->arg, 0, 127);
		arg->arg = value;
		aw->level[channel] = command == 20 ? (channel ? 7 : 0) :
			(channel ? 8 : 1);
		aw_raw_brightness(aw, channel, value, command == 21);
		break;
	case FLASH_IOC_SET_ONOFF:
		value = arg->arg;
		threshold = channel ? ARRAY_SIZE(aw_torch1) : ARRAY_SIZE(aw_torch0);
		if (aw->level[channel] >= threshold && value)
			value = 2;
		aw->pending[channel] = value;
		if (aw->decouple) {
			aw->pending[1 - channel] = 0;
			aw->timeout[1 - channel] = 0;
		}
		if (aw->pending[0] == -1 || aw->pending[1] == -1)
			break;
		if (!aw->pending[0] && !aw->pending[1]) {
			aw_write(aw, 1, 0);
			hrtimer_cancel(&aw->channel[0].timer);
			hrtimer_cancel(&aw->channel[1].timer);
		} else {
			int i;

			for (i = 0; i < 2; i++) {
				timeout = aw->timeout[i];
				if (aw->pending[i] && timeout)
					hrtimer_start(&aw->channel[i].timer,
						ktime_set(timeout / 1000,
						(timeout % 1000) * 1000000), HRTIMER_MODE_REL);
			}
			aw_enable(aw, channel);
		}
		if (aw->scenario)
			aw->pending[1 - channel] = -1;
		else
			aw->pending[0] = aw->pending[1] = -1;
		break;
	default:
		ret = -ENOTTY;
	}
out:
	mutex_unlock(&aw_lock);
	return ret;
}

static ssize_t aw_strobe_store(struct flashlight_arg arg)
{
	/* Preserve the verified stock sysfs path, including its initial put.
	 * It is distinct from the normal HAL set-driver/duty/on-off sequence. */
	mutex_lock(&aw_lock);
	if (!aw) {
		mutex_unlock(&aw_lock);
		return -ENODEV;
	}
	if (arg.channel < 0 || arg.channel > 1 || arg.dur < 0) {
		mutex_unlock(&aw_lock);
		return -EINVAL;
	}
	aw_put_locked(aw);
	aw_level(aw, arg.channel, arg.level);
	aw_enable(aw, arg.channel);
	mdelay(arg.dur);
	aw_write(aw, 1, 0);
	aw_put_locked(aw);
	mutex_unlock(&aw_lock);
	return 0;
}

static struct flashlight_operations aw_ops = {
	.flashlight_open = aw_open,
	.flashlight_release = aw_release,
	.flashlight_ioctl = aw_ioctl,
	.flashlight_strobe_store = aw_strobe_store,
	.flashlight_set_driver = aw_set_driver,
};

static int aw_i2c_probe(struct i2c_client *client,
			const struct i2c_device_id *id)
{
	struct aw_chip *chip;
	int i, ret;

	if (!i2c_check_functionality(client->adapter, I2C_FUNC_I2C))
		return -ENODEV;
	chip = kzalloc(sizeof(*chip), GFP_KERNEL);
	if (!chip)
		return -ENOMEM;
	chip->client = client;
	mutex_init(&chip->io_lock);
	for (i = 0; i < 2; i++) {
		chip->channel[i].chip = chip;
		INIT_WORK(&chip->channel[i].work, aw_disable_work);
		hrtimer_init(&chip->channel[i].timer, CLOCK_MONOTONIC, HRTIMER_MODE_REL);
		chip->channel[i].timer.function = aw_timer;
		chip->timeout[i] = 100;
	}
	mutex_lock(&aw_lock);
	if (aw) {
		ret = -EBUSY;
		goto fail;
	}
	aw = chip;
	i2c_set_clientdata(client, chip);
	ret = flashlight_dev_register(AW_NAME, &aw_ops);
	if (ret) {
		aw = NULL;
		i2c_set_clientdata(client, NULL);
		goto fail;
	}
	mutex_unlock(&aw_lock);
	dev_info(&client->dev, "X652 AW3644 registered\n");
	return 0;
fail:
	mutex_unlock(&aw_lock);
	kfree(chip);
	return ret;
}

static int aw_i2c_remove(struct i2c_client *client)
{
	struct aw_chip *chip = i2c_get_clientdata(client);
	int i;

	/* Native core unregister takes fl_mutex. Keep its -> aw_lock ordering. */
	flashlight_dev_unregister(AW_NAME);
	mutex_lock(&aw_lock);
	for (i = 0; i < 2; i++)
		hrtimer_cancel(&chip->channel[i].timer);
	for (i = 0; i < 2; i++)
		cancel_work_sync(&chip->channel[i].work);
	aw_uninit(chip);
	aw = NULL;
	i2c_set_clientdata(client, NULL);
	mutex_unlock(&aw_lock);
	kfree(chip);
	return 0;
}

static const struct of_device_id aw_i2c_match[] = {
	{ .compatible = "mediatek,strobe_main" }, { }
};
MODULE_DEVICE_TABLE(of, aw_i2c_match);
static const struct i2c_device_id aw_i2c_id[] = { { AW_NAME, 0 }, { } };
MODULE_DEVICE_TABLE(i2c, aw_i2c_id);
static struct i2c_driver aw_i2c_driver = {
	.probe = aw_i2c_probe,
	.remove = aw_i2c_remove,
	.id_table = aw_i2c_id,
	.driver = { .name = AW_NAME, .of_match_table = aw_i2c_match },
};

static int aw_probe(struct platform_device *pdev)
{
	aw_pins = devm_pinctrl_get(&pdev->dev);
	if (IS_ERR(aw_pins))
		return PTR_ERR(aw_pins);
	aw_high = pinctrl_lookup_state(aw_pins, "hwen_high");
	if (IS_ERR(aw_high))
		return PTR_ERR(aw_high);
	aw_low = pinctrl_lookup_state(aw_pins, "hwen_low");
	if (IS_ERR(aw_low))
		return PTR_ERR(aw_low);
	return i2c_add_driver(&aw_i2c_driver);
}

static int aw_remove(struct platform_device *pdev)
{
	i2c_del_driver(&aw_i2c_driver);
	return 0;
}

static const struct of_device_id aw_match[] = {
	{ .compatible = "mediatek,flashlights_aw3644" }, { }
};
MODULE_DEVICE_TABLE(of, aw_match);
static struct platform_driver aw_driver = {
	.probe = aw_probe,
	.remove = aw_remove,
	.driver = { .name = AW_NAME, .of_match_table = aw_match },
};
module_platform_driver(aw_driver);
MODULE_DESCRIPTION("X652 stock-reconstructed AW3644 flashlight");
MODULE_LICENSE("GPL");
