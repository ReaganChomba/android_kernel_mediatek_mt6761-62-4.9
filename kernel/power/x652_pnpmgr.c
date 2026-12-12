// SPDX-License-Identifier: GPL-2.0
/* X652 stock pnpmgr event bridge. No frequency/thermal policy lives here.
 * Source and deliberate safety adaptations: Documentation/x652-power.md.
 */
#include <linux/cdev.h>
#include <linux/cred.h>
#include <linux/device.h>
#include <linux/fs.h>
#include <linux/init.h>
#include <linux/kobject.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/oom.h>
#include <linux/rcupdate.h>
#include <linux/sched.h>
#include <linux/slab.h>
#include <linux/spinlock.h>
#include <linux/string.h>
#include <linux/uaccess.h>

#define PNP_DEPTH 512
#define PNP_TIDS _IOWR('k', 26, int)

struct pnp_process {
	int uid, pid;
};

/* The stock adj and foreground views consume the SAME queue. The score in
 * an adj snapshot is at8; the foreground writer's score is at12. Keep both. */
struct pnp_foreground {
	int uid, pid, adj, foreground_adj;
	char name[128];
};

static struct pnp_process process_queue[PNP_DEPTH];
static struct pnp_foreground foreground_queue[PNP_DEPTH];
static u32 process_head, process_tail, foreground_head, foreground_tail;
static DEFINE_SPINLOCK(queue_lock);
static DEFINE_MUTEX(value_lock);
static char activity[128] = "default";
static char usage[256] = "-1";
static int state, install, mwn, ime = -1;

static bool pnp_push_process(const struct pnp_process *entry)
{
	unsigned long flags;
	bool room;

	spin_lock_irqsave(&queue_lock, flags);
	room = process_head - process_tail < PNP_DEPTH;
	if (room)
		process_queue[process_head++ & (PNP_DEPTH - 1)] = *entry;
	spin_unlock_irqrestore(&queue_lock, flags);
	return room;
}

static struct pnp_process pnp_pop_process(void)
{
	struct pnp_process entry = { 0 };
	unsigned long flags;

	spin_lock_irqsave(&queue_lock, flags);
	if (process_head != process_tail)
		entry = process_queue[process_tail++ & (PNP_DEPTH - 1)];
	spin_unlock_irqrestore(&queue_lock, flags);
	return entry;
}

static bool pnp_push_foreground(const struct pnp_foreground *entry)
{
	unsigned long flags;
	bool room;

	spin_lock_irqsave(&queue_lock, flags);
	room = foreground_head - foreground_tail < PNP_DEPTH;
	if (room)
		foreground_queue[foreground_head++ & (PNP_DEPTH - 1)] = *entry;
	spin_unlock_irqrestore(&queue_lock, flags);
	return room;
}

static struct pnp_foreground pnp_pop_foreground(void)
{
	struct pnp_foreground entry = { .name = "default" };
	unsigned long flags;

	spin_lock_irqsave(&queue_lock, flags);
	if (foreground_head != foreground_tail)
		entry = foreground_queue[foreground_tail++ & (PNP_DEPTH - 1)];
	spin_unlock_irqrestore(&queue_lock, flags);
	return entry;
}

static int *pnp_scalar(struct kobj_attribute *attr)
{
	if (!strcmp(attr->attr.name, "state"))
		return &state;
	if (!strcmp(attr->attr.name, "install"))
		return &install;
	if (!strcmp(attr->attr.name, "mwn"))
		return &mwn;
	return &ime;
}

static ssize_t pnp_scalar_show(struct kobject *kobj,
		struct kobj_attribute *attr, char *buf)
{
	int value;

	mutex_lock(&value_lock);
	value = *pnp_scalar(attr);
	mutex_unlock(&value_lock);
	return scnprintf(buf, PAGE_SIZE, "%d", value);
}

static ssize_t pnp_scalar_store(struct kobject *kobj,
		struct kobj_attribute *attr, const char *buf, size_t count)
{
	int value = -1;

	sscanf(buf, "%d", &value);
	mutex_lock(&value_lock);
	*pnp_scalar(attr) = value;
	mutex_unlock(&value_lock);
	sysfs_notify(kobj, NULL, attr->attr.name);
	return count;
}

static ssize_t pnp_activity_show(struct kobject *kobj,
		struct kobj_attribute *attr, char *buf)
{
	ssize_t result;

	mutex_lock(&value_lock);
	result = scnprintf(buf, 128, "%s",
		strlen(activity) >= 3 ? activity : "default");
	mutex_unlock(&value_lock);
	return result;
}

static ssize_t pnp_activity_store(struct kobject *kobj,
		struct kobj_attribute *attr, const char *buf, size_t count)
{
	mutex_lock(&value_lock);
	memset(activity, 0, sizeof(activity));
	strncpy(activity, buf, sizeof(activity) - 1);
	mutex_unlock(&value_lock);
	if (strlen(buf) >= 4)
		sysfs_notify(kobj, NULL, "activity");
	return count;
}

static ssize_t pnp_process_show(struct kobject *kobj,
		struct kobj_attribute *attr, char *buf)
{
	return scnprintf(buf, 128, "%d,%d", -1, -1);
}

static ssize_t pnp_process_store(struct kobject *kobj,
		struct kobj_attribute *attr, const char *buf, size_t count)
{
	struct pnp_process entry;

	if (sscanf(buf, "%d,%d", &entry.uid, &entry.pid) == 2 &&
	    entry.uid > 0 && entry.pid > 0) {
		if (!pnp_push_process(&entry))
			pr_warn_ratelimited("pnpmgr: process queue full\n");
		sysfs_notify(kobj, NULL, "process");
	}
	return count;
}

static ssize_t pnp_process_list_show(struct kobject *kobj,
		struct kobj_attribute *attr, char *buf)
{
	struct pnp_process entry = pnp_pop_process();

	return scnprintf(buf, 128, "%d,%d", entry.uid, entry.pid);
}

static ssize_t pnp_list_store(struct kobject *kobj,
		struct kobj_attribute *attr, const char *buf, size_t count)
{
	return count;
}

static ssize_t pnp_foreground_show(struct kobject *kobj,
		struct kobj_attribute *attr, char *buf)
{
	return scnprintf(buf, 128, "%d,%d,%d,%s", -1, -1, -1, "default");
}

static ssize_t pnp_foreground_store(struct kobject *kobj,
		struct kobj_attribute *attr, const char *buf, size_t count)
{
	struct pnp_foreground entry = { 0 };

	/* Stock used unbounded %s into this 128-byte field. Bound the parser. */
	if (sscanf(buf, "%d,%d,%d,%127s", &entry.uid, &entry.pid,
		   &entry.foreground_adj, entry.name) == 4 &&
	    entry.uid > 0 && entry.pid > 0) {
		if (!pnp_push_foreground(&entry))
			pr_warn_ratelimited("pnpmgr: foreground queue full\n");
		sysfs_notify(kobj, NULL, "foreground");
	}
	return count;
}

static ssize_t pnp_foreground_list_show(struct kobject *kobj,
		struct kobj_attribute *attr, char *buf)
{
	struct pnp_foreground entry = pnp_pop_foreground();

	return scnprintf(buf, 128, "%d,%d,%d,%s", entry.uid, entry.pid,
		entry.foreground_adj, entry.name);
}

static ssize_t pnp_adj_show(struct kobject *kobj,
		struct kobj_attribute *attr, char *buf)
{
	struct pnp_foreground entry = pnp_pop_foreground();

	return scnprintf(buf, 128, "%d,%d,%d", entry.uid, entry.pid, entry.adj);
}

static ssize_t pnp_adj_store(struct kobject *kobj,
		struct kobj_attribute *attr, const char *buf, size_t count)
{
	struct task_struct *process, *task;

	if (!strncmp(buf, "notify", 6)) {
		sysfs_notify(kobj, NULL, "adj");
		return count;
	}
	rcu_read_lock();
	for_each_process(process) {
		struct pnp_foreground entry = { 0 };

		if (process->flags & PF_KTHREAD)
			continue;
		task = find_lock_task_mm(process);
		if (!task)
			continue;
		entry.adj = task->signal->oom_score_adj;
		entry.uid = __kuid_val(task_uid(task));
		entry.pid = task_pid_nr(task);
		if (entry.adj >= 0 && entry.uid > 10000)
			pnp_push_foreground(&entry);
		task_unlock(task);
	}
	rcu_read_unlock();
	/* Stock queues the snapshot silently; a separate "notify" write signals. */
	return count;
}

static ssize_t pnp_usage_show(struct kobject *kobj,
		struct kobj_attribute *attr, char *buf)
{
	ssize_t result;

	mutex_lock(&value_lock);
	result = scnprintf(buf, sizeof(usage), "%s", usage);
	mutex_unlock(&value_lock);
	return result;
}

static ssize_t pnp_usage_store(struct kobject *kobj,
		struct kobj_attribute *attr, const char *buf, size_t count)
{
	mutex_lock(&value_lock);
	memset(usage, 0, sizeof(usage));
	strncpy(usage, buf, sizeof(usage) - 1);
	mutex_unlock(&value_lock);
	sysfs_notify(kobj, NULL, "usage");
	return count;
}

#define PNP_ATTR(name, show, store) \
	static struct kobj_attribute pnp_##name##_attr = __ATTR(name, 0644, show, store)
PNP_ATTR(state, pnp_scalar_show, pnp_scalar_store);
PNP_ATTR(install, pnp_scalar_show, pnp_scalar_store);
PNP_ATTR(mwn, pnp_scalar_show, pnp_scalar_store);
PNP_ATTR(ime, pnp_scalar_show, pnp_scalar_store);
PNP_ATTR(activity, pnp_activity_show, pnp_activity_store);
PNP_ATTR(process, pnp_process_show, pnp_process_store);
PNP_ATTR(process_list, pnp_process_list_show, pnp_list_store);
PNP_ATTR(adj, pnp_adj_show, pnp_adj_store);
PNP_ATTR(foreground, pnp_foreground_show, pnp_foreground_store);
PNP_ATTR(foreground_list, pnp_foreground_list_show, pnp_list_store);
PNP_ATTR(usage, pnp_usage_show, pnp_usage_store);

static struct attribute *pnp_root_attrs[] = {
	&pnp_state_attr.attr, &pnp_install_attr.attr, &pnp_mwn_attr.attr, NULL
};
static const struct attribute_group pnp_root_group = { .attrs = pnp_root_attrs };
static struct attribute *pnp_ams_attrs[] = {
	&pnp_activity_attr.attr, &pnp_process_attr.attr, &pnp_process_list_attr.attr,
	&pnp_adj_attr.attr, &pnp_foreground_attr.attr, &pnp_foreground_list_attr.attr,
	&pnp_usage_attr.attr, &pnp_ime_attr.attr, NULL
};
static const struct attribute_group pnp_ams_group = { .attrs = pnp_ams_attrs };

static long pnp_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct task_struct *process, *thread;
	void __user *user = (void __user *)arg;
	int pid, count = 0, *tids;
	long result = 0;

	if (_IOC_TYPE(cmd) != 'k')
		return -EINVAL;
	if (cmd != PNP_TIDS)
		return 0;
	if (copy_from_user(&pid, user, sizeof(pid)))
		return -EFAULT;
	tids = kcalloc(PNP_DEPTH, sizeof(*tids), GFP_KERNEL);
	if (!tids)
		return -ENOMEM;
	rcu_read_lock();
	for_each_process(process) {
		if ((process->flags & PF_KTHREAD) || task_pid_nr(process) != pid)
			continue;
		for_each_thread(process, thread) {
			tids[count++] = task_pid_nr(thread);
			if (count == PNP_DEPTH - 1)
				break;
		}
		break;
	}
	rcu_read_unlock();
	/* Stock copies only count entries, not the zeroed private sentinel, and
	 * returns zero rather than a thread count. The encoded ioctl size is4. */
	if (copy_to_user(user, tids, count * sizeof(*tids)))
		result = -EFAULT;
	kfree(tids);
	return result;
}

static const struct file_operations pnp_fops = {
	.owner = THIS_MODULE,
	.unlocked_ioctl = pnp_ioctl,
};

static struct cdev pnp_cdev;

static int __init x652_pnpmgr_init(void)
{
	struct kobject *root, *ams;
	struct class *class;
	struct device *device;
	dev_t number;
	int ret;

	BUILD_BUG_ON(sizeof(struct pnp_process) != 8);
	BUILD_BUG_ON(sizeof(struct pnp_foreground) != 144);
	BUILD_BUG_ON(offsetof(struct pnp_foreground, foreground_adj) != 12);
	BUILD_BUG_ON(offsetof(struct pnp_foreground, name) != 16);
	BUILD_BUG_ON(PNP_TIDS != 0xc0046b1aU);
	if (!power_kobj)
		return -ENODEV;
	ret = alloc_chrdev_region(&number, 0, 1, "pnpmgr");
	if (ret)
		return ret;
	cdev_init(&pnp_cdev, &pnp_fops);
	pnp_cdev.owner = THIS_MODULE;
	ret = cdev_add(&pnp_cdev, number, 1);
	if (ret)
		goto fail_number;
	class = class_create(THIS_MODULE, "pnpmgr");
	if (IS_ERR(class)) {
		ret = PTR_ERR(class);
		goto fail_cdev;
	}
	device = device_create(class, NULL, number, NULL, "pnpmgr");
	if (IS_ERR(device)) {
		ret = PTR_ERR(device);
		goto fail_class;
	}
	root = kobject_create_and_add("pnpmgr", power_kobj);
	if (!root) {
		ret = -ENOMEM;
		goto fail_device;
	}
	ams = kobject_create_and_add("ams", root);
	if (!ams) {
		ret = -ENOMEM;
		goto fail_root;
	}
	ret = sysfs_create_group(root, &pnp_root_group);
	if (ret)
		goto fail_ams;
	ret = sysfs_create_group(ams, &pnp_ams_group);
	if (ret)
		goto fail_group;
	pr_info("X652 pnpmgr event bridge registered\n");
	return 0;
fail_group:
	sysfs_remove_group(root, &pnp_root_group);
fail_ams:
	kobject_put(ams);
fail_root:
	kobject_put(root);
fail_device:
	device_destroy(class, number);
fail_class:
	class_destroy(class);
fail_cdev:
	cdev_del(&pnp_cdev);
fail_number:
	unregister_chrdev_region(number, 1);
	return ret;
}
late_initcall(x652_pnpmgr_init);
