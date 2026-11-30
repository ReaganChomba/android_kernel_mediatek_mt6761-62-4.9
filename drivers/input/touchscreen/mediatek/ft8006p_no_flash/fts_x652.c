// SPDX-License-Identifier: GPL-2.0
/*
 * X652 FT8006P no-flash touchscreen.
 *
 * Protocol, reset/ID timing, input format, suspend sequencing, SPI mode and
 * worker topology are reconstructed from the X652 stock Image.  The SPI
 * message plumbing follows the public FocalTech SPI implementation, but this
 * file is deliberately a TPD driver rather than a standalone input driver.
 */
#include <linux/delay.h>
#include <linux/firmware.h>
#include <linux/input/mt.h>
#include <linux/interrupt.h>
#include <linux/kthread.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/of_irq.h>
#include <linux/pinctrl/consumer.h>
#include <linux/slab.h>
#include <linux/spi/spi.h>
#include <linux/wait.h>
#include <linux/proc_fs.h>
#include <linux/uaccess.h>
#include <linux/bitmap.h>
#include "../../../../misc/mediatek/video/mt6765/videox/disp_dts_gpio.h"
#include "../tpd.h"
#include "../../../../misc/mediatek/lcm/x652_lcm_state.h"

#define X652_FTS_NAME             "fts_ts"
#define X652_FTS_MAX_POINTS       5
#define X652_FTS_REPORT_LEN       91
#define X652_FTS_BUF_LEN          256
#define X652_FTS_SPI_MAX_HZ       6000000
#define X652_FTS_IDLE_TRIES       350
#define X652_FTS_IDLE_DELAY_US    150
#define X652_FTS_FW_MAX           0x20000

struct x652_fts {
	struct spi_device *spi;
	struct input_dev *input; /* owned and registered by MTK TPD */
	struct mutex report_lock;
	struct mutex bus_lock;
	struct mutex state_lock;
	spinlock_t irq_lock;
	wait_queue_head_t wait;
	struct task_struct *thread;
	struct workqueue_struct *wq;
	struct delayed_work esd_work;
	struct work_struct fw_work;
	struct pinctrl *pinctrl;
	struct pinctrl_state *state_spi;
	u8 *spibuf;
	u8 *report;
	u32 active_slots;
	int irq;
	bool irq_disabled;
	bool irq_requested;
	bool irq_pending;
	bool suspended;
	bool fw_loading;
	bool gesture_active;
	bool shutting_down;
	bool fw_running;
	bool fw_recovery;
	bool irq_wake;
	u8 flow_last;
	u8 flow_same;
	u8 chip_id;
	DECLARE_BITMAP(gesture_mask, 256);
	bool gesture_letters, gesture_double, gesture_swipe;
	u8 last_gesture;
	struct proc_dir_entry *gesture_proc;
	struct proc_dir_entry *gesture_state_proc;
	char firmware_name[64];
};

static struct x652_fts *x652_fts;

static u16 x652_fts_crc(const u8 *data, size_t len)
{
	u16 crc = 0xffff;
	unsigned int i, bit;

	for (i = 0; i < len; i++) {
		crc ^= data[i];
		for (bit = 0; bit < 8; bit++)
			crc = (crc & 1) ? (crc >> 1) ^ 0x8408 : crc >> 1;
	}
	return crc;
}

static int x652_fts_spi_xfer(struct x652_fts *ts, const void *tx, void *rx,
				     size_t len)
{
	struct spi_message msg;
	struct spi_transfer xfer[2] = { };
	u8 *dma_tx, *dma_rx;
	int ret;

	/* SPI masters may DMA command/status bytes too: no stack buffers. */
	dma_tx = kzalloc(max_t(size_t, len, 5), GFP_KERNEL);
	dma_rx = kzalloc(max_t(size_t, len, 5), GFP_KERNEL);
	if (!dma_tx || !dma_rx) {
		kfree(dma_tx);
		kfree(dma_rx);
		return -ENOMEM;
	}
	memcpy(dma_tx, tx, len);
	xfer[0].tx_buf = dma_tx;
	xfer[0].len = 1;
	xfer[0].delay_usecs = 30;
	xfer[1].tx_buf = dma_tx + 4;
	xfer[1].rx_buf = dma_rx + 4;
	xfer[1].len = len > 4 ? len - 4 : 0;
	spi_message_init(&msg);
	spi_message_add_tail(&xfer[0], &msg);
	if (len > 4)
		spi_message_add_tail(&xfer[1], &msg);
	ret = spi_sync(ts->spi, &msg);
	if (!ret) {
		if (rx)
			memcpy(rx, dma_rx, len);
		udelay(150);
	}
	kfree(dma_tx);
	kfree(dma_rx);
	return ret;
}

static int x652_fts_wait_idle(struct x652_fts *ts, bool fw_running)
{
	u8 tx[5] = { 0x05 }, rx[5];
	unsigned int i;
	u8 want = fw_running ? 0x11 : 0x01;

	for (i = 0; i < X652_FTS_IDLE_TRIES; i++) {
		udelay(X652_FTS_IDLE_DELAY_US);
		memset(rx, 0, sizeof(rx));
		if (!x652_fts_spi_xfer(ts, tx, rx, sizeof(tx)) &&
		    (rx[4] & 0xb1) == want)
			return 0;
	}
	return -EIO;
}

static int x652_fts_cmd(struct x652_fts *ts, bool read, const u8 *cmd,
				size_t len, size_t payload, bool fw_running)
{
	u8 packet[16] = { 0xc0 };
	size_t extra = fw_running && (read || payload) ? 2 : 0;

	if (!cmd || !len || len + extra > 11)
		return -EINVAL;
	packet[4] = (read ? 0xa0 : 0x00) | (len + extra);
	memcpy(packet + 5, cmd, len);
	if (extra) {
		packet[5 + len] = payload >> 8;
		packet[6 + len] = payload;
	}
	if (x652_fts_wait_idle(ts, fw_running))
		return -EIO;
	if (x652_fts_spi_xfer(ts, packet, NULL, len + extra + 5))
		return -EIO;
	return 0;
}

static int x652_fts_data(struct x652_fts *ts, const u8 *input, u8 *output,
				 size_t len)
{
	size_t wire_len = len + (output ? 6 : 4);
	u8 *tx, *rx;
	u16 crc;
	int ret;

	tx = wire_len <= X652_FTS_BUF_LEN / 2 ? ts->spibuf : kzalloc(wire_len, GFP_KERNEL);
	rx = wire_len <= X652_FTS_BUF_LEN / 2 ? ts->spibuf + X652_FTS_BUF_LEN / 2 : kzalloc(wire_len, GFP_KERNEL);
	if (!tx || !rx) {
		if (tx && tx != ts->spibuf)
			kfree(tx);
		if (rx && rx != ts->spibuf + X652_FTS_BUF_LEN / 2)
			kfree(rx);
		return -ENOMEM;
	}
	memset(tx, 0, wire_len);
	memset(rx, 0, wire_len);
	tx[0] = 0x3f;
	if (input)
		memcpy(tx + 4, input, len);
	ret = x652_fts_spi_xfer(ts, tx, rx, wire_len);
	if (!ret && output) {
		memcpy(output, rx + 4, len);
		crc = x652_fts_crc(output, len);
		if (crc != ((u16)rx[4 + len] | ((u16)rx[5 + len] << 8)))
			ret = -EIO;
	}
	if (tx != ts->spibuf)
		kfree(tx);
	if (rx != ts->spibuf + X652_FTS_BUF_LEN / 2)
		kfree(rx);
	return ret;
}

static int x652_fts_read(struct x652_fts *ts, const u8 *cmd, size_t cmdlen,
			 u8 *data, size_t len, bool fw_running)
{
	int ret;

	if (!data || !len)
		return -EINVAL;
	mutex_lock(&ts->bus_lock);
	ret = x652_fts_cmd(ts, true, cmd, cmdlen, len, fw_running);
	if (!ret)
		ret = x652_fts_wait_idle(ts, fw_running);
	if (ret)
		goto out;
	ret = x652_fts_data(ts, NULL, data, len);
out:
	mutex_unlock(&ts->bus_lock);
	return ret;
}

static int x652_fts_write(struct x652_fts *ts, const u8 *buf, size_t len,
			  bool fw_running)
{
	size_t cmdlen;
	int ret;

	if (!buf || !len)
		return -EINVAL;
	mutex_lock(&ts->bus_lock);
	if (fw_running && len > 1) {
		ret = x652_fts_cmd(ts, false, buf, 1, len - 1, true);
		if (!ret)
			ret = x652_fts_wait_idle(ts, true);
		if (!ret)
			ret = x652_fts_data(ts, buf + 1, NULL, len - 1);
	} else {
		cmdlen = 1;
		if (buf[0] == 0x85 || buf[0] == 0xae || buf[0] == 0xf2)
			cmdlen = 6;
		else if (buf[0] == 0xcc)
			cmdlen = 7;
		if (cmdlen > len)
			ret = -EINVAL;
		else
			ret = x652_fts_cmd(ts, false, buf, cmdlen, len - cmdlen, false);
		if (!ret && len > cmdlen)
			ret = x652_fts_wait_idle(ts, false);
		if (!ret && len > cmdlen) {
			ret = x652_fts_data(ts, buf + cmdlen, NULL, len - cmdlen);
		}
	}
	mutex_unlock(&ts->bus_lock);
	return ret;
}

static int x652_fts_read_reg(struct x652_fts *ts, u8 reg, u8 *value)
{
	return x652_fts_read(ts, &reg, 1, value, 1, ts->fw_running);
}

static int x652_fts_write_reg(struct x652_fts *ts, u8 reg, u8 value)
{
	u8 buf[2] = { reg, value };
	return x652_fts_write(ts, buf, sizeof(buf), ts->fw_running);
}

static void x652_fts_reset(struct x652_fts *ts, unsigned int delay_ms)
{
	/* Stock fts_reset_proc: TPD reset selector 0, low 5 ms, then high. */
	tpd_gpio_output(GTP_RST_PORT, 0);
	msleep(5);
	tpd_gpio_output(GTP_RST_PORT, 1);
	if (delay_ms)
		msleep(delay_ms);
}

static int x652_fts_wait_valid(struct x652_fts *ts)
{
	u8 id = 0;
	int i;

	for (i = 0; i < 5; i++) {
		if (!x652_fts_read_reg(ts, 0xa3, &id) && id == ts->chip_id)
			return 0;
		msleep(200);
	}
	return -EIO;
}

static void x652_fts_irq_set(struct x652_fts *ts, bool disable)
{
	unsigned long flags;

	spin_lock_irqsave(&ts->irq_lock, flags);
	if (disable && !ts->irq_disabled) {
		disable_irq_nosync(ts->irq);
		ts->irq_disabled = true;
	} else if (!disable && ts->irq_disabled) {
		enable_irq(ts->irq);
		ts->irq_disabled = false;
	}
	spin_unlock_irqrestore(&ts->irq_lock, flags);
}

static void x652_fts_release_all(struct x652_fts *ts)
{
	int i;

	mutex_lock(&ts->report_lock);
	for (i = 0; i < X652_FTS_MAX_POINTS; i++) {
		input_mt_slot(ts->input, i);
		input_mt_report_slot_state(ts->input, MT_TOOL_FINGER, false);
	}
	input_report_key(ts->input, BTN_TOUCH, 0);
	input_sync(ts->input);
	ts->active_slots = 0;
	mutex_unlock(&ts->report_lock);
}

static int x652_fts_gesture_suspend(struct x652_fts *ts)
{
	static const u8 mask[] = { 0xd1, 0xd2, 0xd5, 0xd6, 0xd7, 0xd8 };
	u8 value = 0xff;
	int i, attempt;

	if (!x652_ft8006p_gesture_enabled)
		return -EINVAL;
	for (attempt = 0; attempt < 5; attempt++) {
		for (i = 0; i < ARRAY_SIZE(mask); i++)
			x652_fts_write_reg(ts, mask[i], 0xff);
		x652_fts_write_reg(ts, 0xd0, 1);
		msleep(1);
		if (!x652_fts_read_reg(ts, 0xd0, &value) && value == 1) {
			if (!ts->irq_wake)
				ts->irq_wake = !irq_set_irq_wake(ts->irq, 1);
			ts->gesture_active = true;
			return 0;
		}
	}
	return -EIO;
}

static int x652_fts_gesture_resume(struct x652_fts *ts)
{
	u8 value = 0xff;
	int attempt;

	if (!ts->gesture_active)
		return -EINVAL;
	ts->gesture_active = false;
	/* Balance wake ownership even if communication fails on resume. */
	if (ts->irq_wake) {
		irq_set_irq_wake(ts->irq, 0);
		ts->irq_wake = false;
	}
	for (attempt = 0; attempt < 5; attempt++) {
		x652_fts_write_reg(ts, 0xd0, 0);
		msleep(1);
		if (!x652_fts_read_reg(ts, 0xd0, &value) && value == 0) {
			return 0;
		}
	}
	return -EIO;
}

static void x652_fts_report(struct x652_fts *ts, const u8 *buf)
{
	u32 active = 0;
	unsigned int n = buf[1] & 0x0f;
	unsigned int i;

	if (n > X652_FTS_MAX_POINTS)
		return;
	/* Validate the whole frame before changing any live slot. */
	for (i = 0; i < X652_FTS_MAX_POINTS; i++) {
		const u8 *p = buf + 2 + i * 6;
		u8 id = p[2] >> 4;
		if (id >= 10)
			break;
		if (id >= X652_FTS_MAX_POINTS || ((p[0] >> 6) != 1 && !n))
			return;
	}
	mutex_lock(&ts->report_lock);
	for (i = 0; i < X652_FTS_MAX_POINTS; i++) {
		const u8 *p = buf + 2 + i * 6;
		u8 id = p[2] >> 4;
		u8 event = p[0] >> 6;
		u16 x = ((p[0] & 0x0f) << 8) | p[1];
		u16 y = ((p[2] & 0x0f) << 8) | p[3];

		if (id >= 10)
			break;
		if (id >= X652_FTS_MAX_POINTS || (event != 1 && !n))
			break;
		input_mt_slot(ts->input, id);
		if (event == 1) {
			input_mt_report_slot_state(ts->input, MT_TOOL_FINGER, false);
			continue;
		}
		input_mt_report_slot_state(ts->input, MT_TOOL_FINGER, true);
		input_report_abs(ts->input, ABS_MT_TOUCH_MAJOR, p[5] >> 4 ?: 9);
		/* Stock X652 does not report ABS_MT_PRESSURE. */
		input_report_abs(ts->input, ABS_MT_POSITION_X, x);
		input_report_abs(ts->input, ABS_MT_POSITION_Y, y);
		active |= BIT(id);
	}
	for (i = 0; i < X652_FTS_MAX_POINTS; i++)
		if ((ts->active_slots & BIT(i)) && !(active & BIT(i))) {
			input_mt_slot(ts->input, i);
			input_mt_report_slot_state(ts->input, MT_TOOL_FINGER, false);
		}
	ts->active_slots = active;
	input_report_key(ts->input, BTN_TOUCH, !!active);
	input_sync(ts->input);
	mutex_unlock(&ts->report_lock);
}

static void x652_fts_process_irq(struct x652_fts *ts)
{
	u8 cmd = 0x01;

	if (ts->shutting_down ||
	    (ts->suspended && !ts->gesture_active) || ts->fw_loading)
		return;
	memset(ts->report, 0xff, X652_FTS_REPORT_LEN);
	if (x652_fts_read(ts, &cmd, 1, ts->report, X652_FTS_REPORT_LEN, true)) {
		if ((ts->report[0] & 0xf0) != 0x90) {
			ts->fw_recovery = true;
			queue_work(ts->wq, &ts->fw_work);
		}
		return;
	}
	if ((ts->report[0] & 0xf0) != 0x90)
		return;
	if (ts->suspended && ts->gesture_active) {
		static const u8 ids[] = {
			0x20, 0x21, 0x22, 0x23, 0x24, 0x30, 0x31,
			0x32, 0x33, 0x34, 0x46, 0x54, 0x65
		};
		static const u8 codes[] = {
			0xbb, 0xaa, 0xba, 0xab, 0xcc, 'o', 'w',
			'm', 'e', 'c', 's', 'v', 'z'
		};
		const u8 *g = ts->report + 62;
		unsigned int i;
		if (g[0] != 1)
			return;
		for (i = 0; i < ARRAY_SIZE(ids); i++)
			if (g[2] == ids[i] && test_bit(codes[i], ts->gesture_mask) &&
			    (codes[i] < 'a' || codes[i] > 'z' || ts->gesture_letters)) {
				ts->last_gesture = codes[i];
				input_report_key(ts->input, KEY_F13, 1);
				input_sync(ts->input);
				input_report_key(ts->input, KEY_F13, 0);
				input_sync(ts->input);
				break;
			}
		return;
	}
	if ((ts->report[0] & 0xf1) == 0x91) {
		input_report_key(ts->input, KEY_F14, 1);
		input_sync(ts->input);
		input_report_key(ts->input, KEY_F14, 0);
		input_sync(ts->input);
	}
	if (ts->report[1] == 0xff && ts->report[2] == 0xff &&
	    ts->report[3] == 0xff && ts->report[4] == 0xff &&
	    ts->report[5] == 0xff) {
		x652_fts_release_all(ts);
		x652_fts_wait_valid(ts);
		return;
	}
	x652_fts_report(ts, ts->report);
}

static int x652_fts_thread(void *arg)
{
	struct x652_fts *ts = arg;

	while (!kthread_should_stop()) {
		wait_event_interruptible(ts->wait, ts->irq_pending ||
					 kthread_should_stop());
		if (kthread_should_stop())
			break;
		WRITE_ONCE(ts->irq_pending, false);
		mutex_lock(&ts->state_lock);
		if (!ts->shutting_down)
			x652_fts_process_irq(ts);
		mutex_unlock(&ts->state_lock);
	}
	return 0;
}

static irqreturn_t x652_fts_irq(int irq, void *data)
{
	struct x652_fts *ts = data;

	WRITE_ONCE(ts->irq_pending, true);
	wake_up_interruptible(&ts->wait);
	return IRQ_HANDLED;
}

static void x652_fts_esd_work(struct work_struct *work)
{
	struct x652_fts *ts = container_of(to_delayed_work(work),
					struct x652_fts, esd_work);
	u8 id = 0, flow = 0, mode = 0;
	int i;

	mutex_lock(&ts->state_lock);
	if (ts->shutting_down || ts->suspended || ts->fw_loading || !ts->fw_running)
		goto out;
	x652_fts_read_reg(ts, 0x8d, &mode);
	if (mode == 0xa5)
		goto out;
	if (x652_fts_read_reg(ts, 0, &mode) || !(mode & 0x70)) {
		for (i = 0; i < 3; i++) {
			if (!x652_fts_read_reg(ts, 0xa3, &id) && id == ts->chip_id) {
				if (!x652_fts_read_reg(ts, 0x91, &flow)) {
					ts->flow_same = flow == ts->flow_last ? ts->flow_same + 1 : 0;
					ts->flow_last = flow;
				}
				if (ts->flow_same < 5)
					break;
			}
			msleep(10);
		}
		if (i == 3) {
			ts->flow_same = 0;
			x652_fts_reset(ts, 200);
			x652_fts_release_all(ts);
			queue_work(ts->wq, &ts->fw_work);
		}
	}
	mode = 0;
	x652_fts_read_reg(ts, 0xc8, &mode);
	if (mode == 1) {
		disp_dts_gpio_select_state(DTS_GPIO_STATE_LCD_BIAS_ENN_LOW);
		msleep(5);
		disp_dts_gpio_select_state(DTS_GPIO_STATE_LCD_BIAS_ENP_LOW);
		msleep(6);
		disp_dts_gpio_select_state(DTS_GPIO_STATE_LCD_BIAS_ENP_HIGH);
		msleep(5);
		disp_dts_gpio_select_state(DTS_GPIO_STATE_LCD_BIAS_ENN_HIGH);
		x652_fts_write_reg(ts, 0xc9, 1);
	}
out:
	if (!ts->shutting_down && !ts->suspended)
		queue_delayed_work(ts->wq, &ts->esd_work, 8 * HZ);
	mutex_unlock(&ts->state_lock);
}

/* RAM ECC is word-oriented, initialized to zero (not the bus CRC). */
static u16 x652_fts_pram_ecc(const u8 *fw, unsigned int len)
{
	u16 ecc = 0;
	unsigned int i, bit;

	for (i = 0; i < len; i += 2) {
		ecc ^= (fw[i] << 8) | fw[i + 1];
		for (bit = 0; bit < 16; bit++)
			ecc = (ecc & 1) ? (ecc >> 1) ^ 0x8408 : ecc >> 1;
	}
	return ecc;
}

static int x652_fts_enter_boot(struct x652_fts *ts)
{
	u8 start = 0x55, cmd = 0x90, id[2];
	int i, j;

	ts->fw_running = false;
	for (i = 0; i < 30; i++) {
		x652_fts_reset(ts, 0);
		mdelay(8);
		for (j = 0; j < 3; j++) {
			if (x652_fts_write(ts, &start, 1, false))
				continue;
			mdelay(8);
			if (!x652_fts_read(ts, &cmd, 1, id, 2, false) &&
			    id[0] == 0x86 && id[1] == 0x22)
				return 0;
		}
	}
	return -EIO;
}

static int x652_fts_download(struct x652_fts *ts, const u8 *fw, size_t size,
			     bool force_boot)
{
	unsigned int len, off, chunk, attempt, poll;
	u8 *packet, cmd, ecc_data[2], done;
	u16 ecc;
	int ret = -EIO;

	if (!fw || size < 288 || size > X652_FTS_FW_MAX)
		return -EINVAL;
	len = (fw[256] << 8) | fw[257];
	if (len < 288 || len > size || (len & 1) ||
	    len + ((fw[258] << 8) | fw[259]) != 0xffff)
		return -EINVAL;
	packet = kmalloc(32752 + 6, GFP_KERNEL);
	if (!packet)
		return -ENOMEM;
	ecc = x652_fts_pram_ecc(fw, len);
	for (attempt = 0; attempt < 3; attempt++) {
		ts->fw_running = false;
		ret = force_boot ? x652_fts_enter_boot(ts) : 0;
		if (ret)
			continue;
		for (off = 0; off < len; off += chunk) {
			chunk = min_t(unsigned int, 32752, len - off);
			packet[0] = 0xae;
			packet[1] = off >> 16;
			packet[2] = off >> 8;
			packet[3] = off;
			packet[4] = chunk >> 8;
			packet[5] = chunk;
			memcpy(packet + 6, fw + off, chunk);
			ret = x652_fts_write(ts, packet, chunk + 6, false);
			if (ret)
				break;
		}
		if (ret)
			continue;
		memset(packet, 0, 7);
		packet[0] = 0xcc;
		packet[5] = len >> 8;
		packet[6] = len;
		ret = x652_fts_write(ts, packet, 7, false);
		if (ret)
			continue;
		mdelay(2);
		cmd = 0xce;
		for (poll = 0; poll < 100; poll++) {
			ret = x652_fts_read(ts, &cmd, 1, &done, 1, false);
			if (ret || done == 0)
				break;
			mdelay(1);
		}
		if (ret || poll == 100) {
			ret = -EIO;
			continue;
		}
		cmd = 0xcd;
		ret = x652_fts_read(ts, &cmd, 1, ecc_data, 2, false);
		if (ret || ecc != ((ecc_data[0] << 8) | ecc_data[1])) {
			ret = -EIO;
			continue;
		}
		cmd = 0x08;
		ret = x652_fts_write(ts, &cmd, 1, false);
		if (!ret) {
			ts->fw_running = true;
			break;
		}
	}
	kfree(packet);
	return ret;
}

static void x652_fts_fw_work(struct work_struct *work)
{
	struct x652_fts *ts = container_of(work, struct x652_fts, fw_work);
	const struct firmware *fw;
	bool recovery;
	u8 cmd = 0x90, id[2], mode = 0;
	int ret;

	mutex_lock(&ts->state_lock);
	if (ts->shutting_down || ts->suspended)
		goto unlock;
	recovery = ts->fw_recovery;
	ts->fw_recovery = false;
	if (recovery) {
		/* Stock recovery reloads without resetting only in ROM mode D0=2. */
		ts->fw_running = false;
		ret = x652_fts_read(ts, &cmd, 1, id, sizeof(id), false);
		if (ret || id[0] != 0x86 || id[1] != 0x22 ||
		    x652_fts_read_reg(ts, 0xd0, &mode) || mode != 2) {
			ts->fw_running = true;
			goto unlock;
		}
	}
	ret = request_firmware(&fw, ts->firmware_name, &ts->spi->dev);
	if (ret) {
		dev_err(&ts->spi->dev, "firmware %s unavailable: %d\n",
			ts->firmware_name, ret);
		goto unlock;
	}
	ts->fw_loading = true;
	x652_fts_irq_set(ts, true);
	synchronize_irq(ts->irq);
	ret = x652_fts_download(ts, fw->data, fw->size, !recovery);
	if (!ret) {
		msleep(50);
		ret = x652_fts_wait_valid(ts);
	}
	dev_info(&ts->spi->dev, "firmware download status: %d\n", ret);
	release_firmware(fw);
	ts->fw_loading = false;
	if (!ts->shutting_down)
		x652_fts_irq_set(ts, false);
unlock:
	mutex_unlock(&ts->state_lock);
}

static int x652_fts_identify(struct x652_fts *ts)
{
	u8 start[] = { 0x55, 0xaa }, cmd = 0x90, id[2];
	int i;

	for (i = 0; i < 3; i++) {
		x652_fts_reset(ts, 0);
		mdelay(8); /* target executes eight calibrated 1 ms busy waits */
		if (x652_fts_write(ts, start, sizeof(start), false))
			continue;
		msleep(10);
		if (!x652_fts_read(ts, &cmd, 1, id, sizeof(id), false) &&
		    id[0] == 0x86 && (id[1] | 0x80) == 0xa2) {
			ts->chip_id = id[0];
			return 0;
		}
	}
	return -ENODEV;
}

/* Stock gesture_function accepts three-byte selector/enable commands. */
static ssize_t x652_fts_gesture_write(struct file *file, const char __user *user,
				     size_t count, loff_t *pos)
{
	struct x652_fts *ts = PDE_DATA(file_inode(file));
	char buf[4] = { 0 };
	unsigned int code;
	bool enable;

	if (count < 3 || copy_from_user(buf, user, 3))
		return -EINVAL;
	if (buf[2] != '1' && buf[2] != '2')
		return -EINVAL;
	enable = buf[2] == '1';
	mutex_lock(&ts->state_lock);
	if (buf[1] == 'l') {
		ts->gesture_letters = enable;
	} else {
		if (buf[1] == '0')
			code = (u8)buf[0];
		else {
			buf[2] = 0;
			if (kstrtouint(buf, 16, &code) || code > 255) {
				mutex_unlock(&ts->state_lock);
				return -EINVAL;
			}
		}
		if (enable)
			set_bit(code, ts->gesture_mask);
		else
			clear_bit(code, ts->gesture_mask);
		if (code == 0xcc)
			ts->gesture_double = enable;
		if (code == 0xaa || code == 0xab || code == 0xba || code == 0xbb)
			ts->gesture_swipe = enable;
	}
	WRITE_ONCE(x652_ft8006p_gesture_enabled,
		   ts->gesture_letters || ts->gesture_double || ts->gesture_swipe);
	mutex_unlock(&ts->state_lock);
	return count;
}

static ssize_t x652_fts_gesture_read(struct file *file, char __user *user,
				    size_t count, loff_t *pos)
{
	struct x652_fts *ts = PDE_DATA(file_inode(file));
	char value[2];

	mutex_lock(&ts->state_lock);
	value[0] = ts->last_gesture == 0xcc ? 'f' : ts->last_gesture;
	value[1] = '\n';
	mutex_unlock(&ts->state_lock);
	return simple_read_from_buffer(user, count, pos, value, sizeof(value));
}

static ssize_t x652_fts_gesture_state_read(struct file *file, char __user *user,
					  size_t count, loff_t *pos)
{
	struct x652_fts *ts = PDE_DATA(file_inode(file));
	static const char letters[] = { 'w', 'o', 'm', 'e', 'c',
				       'z', 's', 'v', '^', '>' };
	char value[128];
	size_t len = 0;
	unsigned int i;

	mutex_lock(&ts->state_lock);
	for (i = 0; i < ARRAY_SIZE(letters); i++)
		len += scnprintf(value + len, sizeof(value) - len, "%c:%d;\n",
				 letters[i], !!test_bit(letters[i], ts->gesture_mask));
	len += scnprintf(value + len, sizeof(value) - len, "all:%d;\ncc:%d;\n",
			 ts->gesture_letters, !!test_bit(0xcc, ts->gesture_mask));
	mutex_unlock(&ts->state_lock);
	return simple_read_from_buffer(user, count, pos, value, len);
}

static ssize_t x652_fts_gesture_state_write(struct file *file,
		const char __user *user, size_t count, loff_t *pos)
{
	/* Original gesture_status_write returns zero without state changes. */
	return 0;
}

static const struct file_operations x652_fts_gesture_state_fops = {
	.owner = THIS_MODULE,
	.read = x652_fts_gesture_state_read,
	.write = x652_fts_gesture_state_write,
};

static const struct file_operations x652_fts_gesture_fops = {
	.owner = THIS_MODULE,
	.read = x652_fts_gesture_read,
	.write = x652_fts_gesture_write,
};

static int x652_fts_probe(struct spi_device *spi)
{
	struct x652_fts *ts;
	struct device_node *touch;
	int ret;

	if (x652_fts)
		return -EBUSY;
	spi->mode = SPI_MODE_1;
	spi->bits_per_word = 8;
	if (spi->max_speed_hz > X652_FTS_SPI_MAX_HZ)
		spi->max_speed_hz = X652_FTS_SPI_MAX_HZ;
	ret = spi_setup(spi);
	if (ret)
		return ret;
	if (!tpd || !tpd->dev)
		return -EPROBE_DEFER;
	ts = devm_kzalloc(&spi->dev, sizeof(*ts), GFP_KERNEL);
	if (!ts)
		return -ENOMEM;
	ts->spi = spi;
	ts->input = tpd->dev;
	/* Live stock input axes, distinct from the recovered DT resolution. */
	TPD_RES_X = 720;
	TPD_RES_Y = 1600;
	ts->spibuf = devm_kzalloc(&spi->dev, X652_FTS_BUF_LEN, GFP_KERNEL);
	ts->report = devm_kzalloc(&spi->dev, X652_FTS_REPORT_LEN, GFP_KERNEL);
	if (!ts->spibuf || !ts->report)
		return -ENOMEM;
	mutex_init(&ts->report_lock);
	mutex_init(&ts->bus_lock);
	mutex_init(&ts->state_lock);
	spin_lock_init(&ts->irq_lock);
	init_waitqueue_head(&ts->wait);
	strlcpy(ts->firmware_name,
		"focaltech_ts_fw_ft8006p_hdp_dsi_vdo_tm_tm_x652.bin",
		sizeof(ts->firmware_name));
	spi_set_drvdata(spi, ts);
	x652_fts = ts;
	/* Stock fts_spi_parse_dt looks up bias_pull_pin_def and state_spi then
	 * selects state_spi.  They are optional here because the recovered X652
	 * overlay supplies no SPI-child pinctrl states and the stock path logs
	 * lookup failures without making them probe-fatal. */
	ts->pinctrl = devm_pinctrl_get(&spi->dev);
	if (!IS_ERR(ts->pinctrl)) {
		ts->state_spi = pinctrl_lookup_state(ts->pinctrl, "state_spi");
		if (!IS_ERR(ts->state_spi))
			pinctrl_select_state(ts->pinctrl, ts->state_spi);
	}
	{
		const char *name;
		if (!of_property_read_string(spi->dev.of_node, "firmware-name", &name))
			strlcpy(ts->firmware_name, name, sizeof(ts->firmware_name));
	}

	ret = input_mt_init_slots(ts->input, X652_FTS_MAX_POINTS, INPUT_MT_DIRECT);
	if (ret)
		goto err_global;
	input_set_abs_params(ts->input, ABS_MT_TRACKING_ID, 0,
			     X652_FTS_MAX_POINTS - 1, 0, 0);
	input_set_capability(ts->input, EV_KEY, KEY_F13);
	input_set_capability(ts->input, EV_KEY, KEY_F14);
	tpd_gpio_output(GTP_RST_PORT, 1);
	ret = x652_fts_identify(ts);
	if (ret)
		goto err_global;
	ts->wq = create_singlethread_workqueue("fts_x652");
	if (!ts->wq) {
		ret = -ENOMEM;
		goto err_global;
	}
	INIT_DELAYED_WORK(&ts->esd_work, x652_fts_esd_work);
	INIT_WORK(&ts->fw_work, x652_fts_fw_work);
	touch = of_find_matching_node(NULL, touch_of_match);
	if (!touch) {
		ret = -ENODEV;
		goto err_wq;
	}
	tpd_gpio_as_int(GTP_INT_PORT);
	ts->irq = irq_of_parse_and_map(touch, 0);
	of_node_put(touch);
	if (!ts->irq) {
		ret = -EINVAL;
		goto err_wq;
	}
	ts->thread = kthread_run(x652_fts_thread, ts, "mtk-tpd");
	if (IS_ERR(ts->thread)) {
		ret = PTR_ERR(ts->thread);
		ts->thread = NULL;
		goto err_wq;
	}
	ret = request_threaded_irq(ts->irq, x652_fts_irq, NULL, IRQF_TRIGGER_FALLING,
				   X652_FTS_NAME, ts);
	if (ret)
		goto err_thread;
	ts->irq_requested = true;
	ts->gesture_proc = proc_create_data("gesture_function", 0666, NULL,
			&x652_fts_gesture_fops, ts);
	ts->gesture_state_proc = proc_create_data("gesture_state", 0666, NULL,
			&x652_fts_gesture_state_fops, ts);
	if (!ts->gesture_proc || !ts->gesture_state_proc) {
		ret = -ENOMEM;
		goto err_proc;
	}
	dev_info(&spi->dev, "X652 FT8006P: mode %u, %u Hz, IRQ %d, ID 8622\n",
		spi->mode, spi->max_speed_hz, ts->irq);
	queue_delayed_work(ts->wq, &ts->esd_work, 8 * HZ);
	if (ts->firmware_name[0])
		queue_work(ts->wq, &ts->fw_work);
	tpd_load_status = 1;
	return 0;
err_proc:
	if (ts->gesture_proc)
		proc_remove(ts->gesture_proc);
	if (ts->gesture_state_proc)
		proc_remove(ts->gesture_state_proc);
	mutex_lock(&ts->state_lock);
	ts->shutting_down = true;
	mutex_unlock(&ts->state_lock);
	free_irq(ts->irq, ts);
	ts->irq_requested = false;
err_thread:
	kthread_stop(ts->thread);
	cancel_work_sync(&ts->fw_work);
err_wq:
	if (ts->irq)
		irq_dispose_mapping(ts->irq);
	destroy_workqueue(ts->wq);
err_global:
	spi_set_drvdata(spi, NULL);
	x652_fts = NULL;
	return ret;
}

static int x652_fts_remove(struct spi_device *spi)
{
	struct x652_fts *ts = spi_get_drvdata(spi);

	if (!ts)
		return 0;
	if (ts->gesture_proc)
		proc_remove(ts->gesture_proc);
	if (ts->gesture_state_proc)
		proc_remove(ts->gesture_state_proc);
	mutex_lock(&ts->state_lock);
	ts->shutting_down = true;
	WRITE_ONCE(x652_ft8006p_gesture_enabled, 0);
	if (ts->irq_wake)
		irq_set_irq_wake(ts->irq, 0);
	mutex_unlock(&ts->state_lock);
	if (ts->wq) {
		cancel_delayed_work_sync(&ts->esd_work);
		cancel_work_sync(&ts->fw_work);
	}
	if (ts->irq_requested)
		free_irq(ts->irq, ts);
	if (ts->thread)
		kthread_stop(ts->thread);
	irq_dispose_mapping(ts->irq);
	if (ts->wq)
		destroy_workqueue(ts->wq);
	x652_fts_release_all(ts);
	/* tpd->dev remains owned by drivers/input/touchscreen/mediatek/mtk_tpd.c */
	spi_set_drvdata(spi, NULL);
	if (x652_fts == ts)
		x652_fts = NULL;
	tpd_load_status = 0;
	return 0;
}

static const struct of_device_id x652_fts_of_match[] = {
	{ .compatible = "focaltech,fts" },
	{ }
};
MODULE_DEVICE_TABLE(of, x652_fts_of_match);

static struct spi_driver x652_fts_driver = {
	.probe = x652_fts_probe,
	.remove = x652_fts_remove,
	.driver = {
		.name = X652_FTS_NAME,
		.of_match_table = x652_fts_of_match,
	},
};

static int x652_fts_local_init(void)
{
	return spi_register_driver(&x652_fts_driver);
}

static void x652_fts_suspend(struct device *dev)
{
	struct x652_fts *ts = x652_fts;

	if (!ts)
		return;
	cancel_delayed_work_sync(&ts->esd_work);
	mutex_lock(&ts->state_lock);
	if (ts->suspended || ts->shutting_down) {
		mutex_unlock(&ts->state_lock);
		return;
	}
	if (x652_fts_gesture_suspend(ts)) {
		x652_fts_irq_set(ts, true);
		x652_fts_write_reg(ts, 0xa5, 3);
	}
	ts->suspended = true;
	x652_fts_release_all(ts);
	mutex_unlock(&ts->state_lock);
}

static void x652_fts_resume(struct device *dev)
{
	struct x652_fts *ts = x652_fts;

	if (!ts)
		return;
	mutex_lock(&ts->state_lock);
	if (!ts->suspended || ts->shutting_down) {
		mutex_unlock(&ts->state_lock);
		return;
	}
	x652_fts_release_all(ts);
	x652_fts_gesture_resume(ts);
	/* X652 is in-cell: display resume owns reset. */
	x652_fts_wait_valid(ts);
	x652_fts_irq_set(ts, false);
	ts->suspended = false;
	queue_delayed_work(ts->wq, &ts->esd_work, 8 * HZ);
	mutex_unlock(&ts->state_lock);
}

static struct tpd_driver_t x652_fts_tpd_driver = {
	.tpd_device_name = X652_FTS_NAME,
	.tpd_local_init = x652_fts_local_init,
	.suspend = x652_fts_suspend,
	.resume = x652_fts_resume,
	.tpd_have_button = 0,
};

static int __init x652_fts_init(void)
{
	tpd_get_dts_info();
	return tpd_driver_add(&x652_fts_tpd_driver);
}

static void __exit x652_fts_exit(void)
{
	spi_unregister_driver(&x652_fts_driver);
	tpd_driver_remove(&x652_fts_tpd_driver);
}

module_init(x652_fts_init);
module_exit(x652_fts_exit);
MODULE_DESCRIPTION("Reconstructed X652 FT8006P no-flash SPI touchscreen");
MODULE_LICENSE("GPL v2");
