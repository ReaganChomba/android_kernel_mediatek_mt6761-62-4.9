// SPDX-License-Identifier: GPL-2.0
/* The native XGF hook has no synchronized unregister API. This module is
 * intentionally permanent until reboot: stock's empty exit leaves a dangling
 * callback. Do not add module_exit without fixing ownership in the provider.
 */
#include <linux/module.h>
#include <linux/kernel.h>
#include <linux/errno.h>
#include <linux/atomic.h>
#include <linux/list.h>
#include "xgf.h"

int x652_xgf_est_slptime(struct xgf_proc *proc, unsigned long long *slptime,
	struct xgf_tick *ref, struct xgf_tick *now, pid_t rpid);

static int __init x652_xgf_init(void)
{
	BUILD_BUG_ON(offsetof(struct xgf_proc, parent) != 16);
	BUILD_BUG_ON(offsetof(struct xgf_proc, render) != 20);
	BUILD_BUG_ON(offsetof(struct xgf_proc, timer_head) != 24);
	BUILD_BUG_ON(offsetof(struct xgf_proc, timer_rec) != 32);
	BUILD_BUG_ON(offsetof(struct xgf_proc, deps_rec) != 96);
	BUILD_BUG_ON(offsetof(struct xgf_timer, fire) != 48);
	BUILD_BUG_ON(offsetof(struct xgf_timer, expire) != 64);
	BUILD_BUG_ON(offsetof(struct xgf_timer, expired) != 80);
	BUILD_BUG_ON(sizeof(struct xgf_sect) != 32);
	if (cmpxchg(&xgf_est_slptime_fp, NULL, x652_xgf_est_slptime))
		return -EBUSY;
	pr_info("X652 FPSGO: stock estimator registered, resident until reboot\n");
	return 0;
}
module_init(x652_xgf_init);
MODULE_LICENSE("GPL v2");
MODULE_DESCRIPTION("X652 reconstructed XGF estimator (permanent until reboot)");
