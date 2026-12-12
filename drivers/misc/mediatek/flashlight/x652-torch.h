/* SPDX-License-Identifier: GPL-2.0 */
/* Included by flashlight-core.c: native fl_mutex/list own all backend access.
 * Stock sysfs_strobe_store 0xffffff80088ed7b4, torch init 0xffffff80092684d8.
 * This is the OEM continuous torch interface, not the timed factory strobe.
 */
static struct class *x652_torch_class;
static struct device *x652_torch_device;
static int x652_torch_level;
static bool x652_torch_owned;
static char *x652_torch_event = "TORCH=OFF";
#ifdef CONFIG_MTK_FLASHLIGHT_PT
static int x652_torch_saved_strict;
#endif

static int x652_torch_ioctl(struct flashlight_dev *fdev, unsigned int cmd, int value)
{
	struct flashlight_dev_arg arg = { fdev->dev_id.channel, value };
	int ret;

	ret = fdev->ops->flashlight_ioctl(cmd, (unsigned long)&arg);
	if (!ret && (cmd == 20 || cmd == 21))
		fdev->level = value;
	return ret;
}

static int x652_torch_set(struct device *dev, int level)
{
	/* Rear inline signed-short policy at 0xffffff80097f1f00. Front is -1. */
	static const short policy[] = { 2, 6, 8, 0, 1, 0, 7, 1, 31, 1, 31 };
	struct flashlight_dev *fdev;
	char *event = x652_torch_event, *env[] = { event, NULL };
	int ret = 0, duty;

	if (level == 7 || level == 8) {
		env[0] = level == 7 ? "RFCTL=RECOVER" : "RFCTL=REDUCE";
		return kobject_uevent_env(&dev->kobj, KOBJ_CHANGE, env);
	}
	/* Stock 700..899 only change separate unused front/screen settings.
	 * Those unreconstructed backends are not exposed by this rear device. */
	if (level >= 700 && level <= 899)
		return -EOPNOTSUPP;
	mutex_lock(&fl_mutex);
	fdev = flashlight_find_dev_by_index(0, 0);
	if (!fdev || !fdev->ops) {
		ret = -ENODEV;
		goto out;
	}
	if (level && !x652_torch_owned) {
#ifdef CONFIG_MTK_FLASHLIGHT_PT
		x652_torch_saved_strict = pt_strict;
		pt_strict = 0;
#endif
		ret = fdev->ops->flashlight_set_driver(1);
		if (ret)
			goto restore_strict;
		x652_torch_owned = true;
		x652_torch_ioctl(fdev, FLASH_IOC_SET_SCENARIO, 3);
		x652_torch_ioctl(fdev, FLASH_IOC_SET_TIME_OUT_TIME_MS, 0);
	}
	switch (level) {
	case 0:
		goto off;
	case 1:
		fl_set_level(fdev, policy[0]); event = "TORCH=LOW1"; break;
	case 2:
		fl_set_level(fdev, policy[1]); event = "TORCH=LOW2"; break;
	case 9:
		x652_torch_ioctl(fdev, FLASH_IOC_SET_TIME_OUT_TIME_MS, 350);
		fl_set_level(fdev, policy[2]);
		ret = fl_enable(fdev, 1);
		x652_torch_ioctl(fdev, FLASH_IOC_SET_TIME_OUT_TIME_MS, 0);
		event = "TORCH=FLASH";
		goto notify;
	case 10:
		fl_set_level(fdev, policy[3]); event = "TORCH=FACEID"; break;
	case 11:
		x652_torch_ioctl(fdev, FLASH_IOC_SET_SCENARIO, 5);
		fl_set_level(fdev, policy[4]); event = "TORCH=ALLON"; break;
	case 100:
		fl_set_level(fdev, policy[5]); event = "TORCH=PHCALL"; break;
	default:
		if (level >= 101 && level <= 120) {
			duty = policy[9] + (policy[10] - policy[9]) * (level - 101) / 19;
			x652_torch_ioctl(fdev, 20, duty);
			event = "TORCH=VDCALL";
		} else if (level >= 150 && level <= 299) {
			x652_torch_ioctl(fdev, 20, level - 150);
		} else if (level >= 300 && level <= 599) {
			x652_torch_ioctl(fdev, 21, level - 300);
			fl_enable(fdev, 1);
			mdelay(200);
			ret = fl_enable(fdev, 0);
			goto notify;
		} else if (level >= 600 && level <= 649) {
			fl_set_level(fdev, level - 600);
			ret = fl_enable(fdev, 1);
			if (level - 600 > policy[6]) {
				mdelay(200);
				ret = fl_enable(fdev, 0);
			}
			goto notify;
		} else {
			goto off;
		}
	}
	ret = fl_enable(fdev, 1);
	goto notify;
off:
	event = "TORCH=OFF";
	if (x652_torch_owned) {
		ret = fl_enable(fdev, 0);
		x652_torch_ioctl(fdev, FLASH_IOC_SET_SCENARIO, level ? 0 : 2);
		fdev->ops->flashlight_set_driver(0);
		x652_torch_owned = false;
	} else
		goto notify;
restore_strict:
#ifdef CONFIG_MTK_FLASHLIGHT_PT
	pt_strict = x652_torch_saved_strict;
#endif
notify:
	x652_torch_level = level;
	x652_torch_event = event;
	env[0] = event;
	kobject_uevent_env(&dev->kobj, KOBJ_CHANGE, env);
out:
	mutex_unlock(&fl_mutex);
	return ret;
}

static ssize_t torch_level_show(struct device *dev,
		struct device_attribute *attr, char *buf)
{
	return scnprintf(buf, PAGE_SIZE, "%d\n", READ_ONCE(x652_torch_level));
}

static ssize_t torch_level_store(struct device *dev,
		struct device_attribute *attr, const char *buf, size_t count)
{
	int level, ret;

	ret = kstrtoint(buf, 10, &level);
	if (ret)
		return ret;
	ret = x652_torch_set(dev, level);
	return ret ? ret : count;
}
static DEVICE_ATTR_RW(torch_level);

static int x652_torch_init(void)
{
	int ret;

	x652_torch_class = class_create(THIS_MODULE, "torch");
	if (IS_ERR(x652_torch_class))
		return PTR_ERR(x652_torch_class);
	x652_torch_device = device_create(x652_torch_class, NULL, 0, NULL, "torch");
	if (IS_ERR(x652_torch_device)) {
		ret = PTR_ERR(x652_torch_device);
		goto destroy_class;
	}
	ret = device_create_file(x652_torch_device, &dev_attr_torch_level);
	if (!ret)
		return 0;
	device_unregister(x652_torch_device);
destroy_class:
	class_destroy(x652_torch_class);
	return ret;
}

static void x652_torch_exit(void)
{
	device_remove_file(x652_torch_device, &dev_attr_torch_level);
	x652_torch_set(x652_torch_device, 0);
	device_unregister(x652_torch_device);
	class_destroy(x652_torch_class);
}
