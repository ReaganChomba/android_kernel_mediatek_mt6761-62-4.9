/* Host-only service mocks. These are NOT Linux ABI declarations and are never
 * included by Kbuild. Native object compilation checks the real Linux types. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <errno.h>
#include <asm-generic/ioctl.h>
typedef uint32_t u32;
typedef intptr_t ssize_t;
#define PAGE_SIZE 4096
#define __user
#define THIS_MODULE NULL
#define GFP_KERNEL 0
#define DEFINE_MUTEX(name) int name
#define DEFINE_SPINLOCK(name) int name
#define mutex_lock(lock) ((void)(lock))
#define mutex_unlock(lock) ((void)(lock))
#define spin_lock_irqsave(lock, flags) do { (void)(lock); (flags) = 0; } while (0)
#define spin_unlock_irqrestore(lock, flags) do { (void)(lock); (void)(flags); } while (0)
#define pr_warn_ratelimited(...) ((void)0)
#define PF_KTHREAD 0x00200000
#define rcu_read_lock() ((void)0)
#define rcu_read_unlock() ((void)0)

struct kobject { int unused; };
struct attribute { const char *name; };
struct kobj_attribute {
	struct attribute attr;
	ssize_t (*show)(struct kobject *, struct kobj_attribute *, char *);
	ssize_t (*store)(struct kobject *, struct kobj_attribute *, const char *, size_t);
};
struct attribute_group { struct attribute **attrs; };
#define __ATTR(n, mode, rd, wr) { .attr = { .name = #n }, .show = rd, .store = wr }
struct file { int unused; };
struct file_operations {
	void *owner;
	long (*unlocked_ioctl)(struct file *, unsigned int, uintptr_t);
};

/* Named fields model native algorithm inputs, not stock numeric offsets. */
struct signal_struct { int oom_score_adj; };
struct task_struct {
	unsigned int flags;
	int pid, uid, mm_valid;
	struct signal_struct *signal;
	struct task_struct *next, *threads, *thread_next;
};
static struct task_struct *mock_head;
#define for_each_process(p) for ((p) = mock_head; (p); (p) = (p)->next)
#define for_each_thread(p, t) for ((t) = (p)->threads; (t); (t) = (t)->thread_next)
#define task_pid_nr(p) ((p)->pid)
#define task_uid(p) ((p)->uid)
#define __kuid_val(v) (v)
static struct task_struct *find_lock_task_mm(struct task_struct *p)
{
	return p->mm_valid ? p : NULL;
}
#define task_unlock(p) ((void)(p))

static char notified[64];
static void sysfs_notify(struct kobject *kobj, const char *sub, const char *name)
{
	(void)kobj; (void)sub;
	snprintf(notified, sizeof(notified), "%s", name);
}
static int scnprintf(char *buf, size_t size, const char *fmt, ...)
{
	va_list ap;
	int ret;
	va_start(ap, fmt);
	ret = vsnprintf(buf, size, fmt, ap);
	va_end(ap);
	return ret >= (int)size ? (int)size - 1 : ret;
}
static int copy_in_fail, copy_out_fail, alloc_fail;
static size_t copy_from_user(void *out, const void *in, size_t n)
{
	if (copy_in_fail || !in)
		return n;
	memcpy(out, in, n);
	return 0;
}
static size_t copy_to_user(void *out, const void *in, size_t n)
{
	if (copy_out_fail)
		return n;
	if (n)
		memcpy(out, in, n);
	return 0;
}
static void *kcalloc(size_t n, size_t size, int flags)
{
	(void)flags;
	return alloc_fail ? NULL : calloc(n, size);
}
#define kfree(ptr) free(ptr)

#ifdef _WIN32
#define TEST_EXPORT __declspec(dllexport)
#else
#define TEST_EXPORT __attribute__((visibility("default")))
#endif
