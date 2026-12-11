/* SPDX-License-Identifier: GPL-2.0 */
/* X652 sleep estimator reconstructed from stock fpsgo.ko .text+0..0x46c.
 * Uses the selected native XGF types. No vendor source implementation imported.
 */
#ifndef X652_XGF_HOST_TEST
#include <linux/errno.h>
#include <linux/list.h>
#include <linux/time.h>
#include "xgf.h"
#else
#include "xgf_test_types.h"
#endif

/* .text+0x90: expired timer spans above64ms are discarded. */
#define X652_XGF_MAX_TIMER_NS 64000000ULL

static bool x652_xgf_overlap(const struct xgf_intvl *a,
			     const struct xgf_intvl *b)
{
	return a->start->ts < a->end->ts &&
	       b->start->ts < b->end->ts &&
	       a->end->ts > b->start->ts && a->start->ts < b->end->ts;
}

int x652_xgf_est_slptime(struct xgf_proc *proc, unsigned long long *slptime,
		       struct xgf_tick *ref, struct xgf_tick *now, pid_t rpid)
{
	struct xgf_timer *timer;
	struct xgf_sect *sect, *iter;
	struct hlist_node *timer_next, *section_next;
	struct hlist_head sections;
	unsigned long long total = 0, duration, runtime, sched_sleep, cutoff;

	xgf_lockprove("xgf_est_slptime");
	if (proc->render && proc->render != rpid) {
		xgf_trace("%s: %d's renderThrd=%d => %d\n", "xgf_est_slptime",
			  proc->parent, proc->render, rpid);
		xgf_reset_render(proc);
		proc->render = rpid;
		return -EAGAIN;
	}
	if (now->ts < ref->ts || now->runtime < ref->runtime)
		return -EINVAL;

	INIT_HLIST_HEAD(&sections);
	xgf_lockprove("__do_est_slptime");
	hlist_for_each_entry_safe(timer, timer_next, &proc->timer_head, hlist) {
		if (!timer->expired)
			continue;
		if (timer->expire.ts - timer->fire.ts > X652_XGF_MAX_TIMER_NS) {
			hlist_del(&timer->hlist);
			xgf_kfree(timer);
			continue;
		}
		sect = xgf_kzalloc(sizeof(*sect));
		if (!sect)
			goto allocation_failure;
		sect->un.start = &timer->fire;
		sect->un.end = &timer->expire;
		/* Stock merges only an overlapping prefix of the existing list.
		 * Preserve this order-dependent rule; do not replace it with sorting.
		 */
		hlist_for_each_entry_safe(iter, section_next, &sections, hlist) {
			if (!x652_xgf_overlap(&sect->un, &iter->un))
				break;
			if (sect->un.start->ts > iter->un.start->ts)
				sect->un.start = iter->un.start;
			if (sect->un.end->ts < iter->un.end->ts)
				sect->un.end = iter->un.end;
			hlist_del(&iter->hlist);
			xgf_kfree(iter);
		}
		hlist_add_head(&sect->hlist, &sections);
	}

	hlist_for_each_entry_safe(sect, section_next, &sections, hlist) {
		if (ref->ts < now->ts && sect->un.start->ts < sect->un.end->ts &&
		    sect->un.end->ts > ref->ts && sect->un.start->ts < now->ts) {
			if (sect->un.start->ts < ref->ts)
				sect->un.start = ref;
			if (sect->un.end->ts > now->ts)
				sect->un.end = now;
			if (sect->un.start->ts < sect->un.end->ts) {
				duration = sect->un.end->ts - sect->un.start->ts;
				runtime = sect->un.end->runtime > sect->un.start->runtime ?
					sect->un.end->runtime - sect->un.start->runtime : 0;
				xgf_trace("%llu ==> %llu runtime=%llu",
					  sect->un.start->ts, sect->un.end->ts, runtime);
				if (duration > runtime)
					total += duration - runtime;
			}
		}
		hlist_del(&sect->hlist);
		xgf_kfree(sect);
	}

	/* Keep the stock unsigned arithmetic, including scheduler inconsistency
	 * and the pre-one-second cutoff wrap, rather than inventing clamping.
	 */
	sched_sleep = now->ts - ref->ts - (now->runtime - ref->runtime);
	if (total > sched_sleep)
		total = sched_sleep;
	xgf_trace("%llu->%llu (sch %llu->%llu), sch_slp=%llu slp=%llu",
		  ref->ts, now->ts, ref->runtime, now->runtime, sched_sleep, total);
	if (ref->ts < NSEC_PER_SEC)
		xgf_trace("bnd.start->ts:%llu < NSEC_PER_SEC", ref->ts);
	cutoff = ref->ts - NSEC_PER_SEC;
	hlist_for_each_entry_safe(timer, timer_next, &proc->timer_head, hlist) {
		if ((timer->expired && timer->expire.ts < now->ts) ||
		    timer->fire.ts < cutoff) {
			hlist_del(&timer->hlist);
			xgf_kfree(timer);
		}
	}
	*slptime = total;
	return 0;

allocation_failure:
	/* Deliberate resource-lifetime correction: stock returns0/output0 here
	 * but leaks previously created temporary sections. Timers are retained.
	 */
	hlist_for_each_entry_safe(sect, section_next, &sections, hlist) {
		hlist_del(&sect->hlist);
		xgf_kfree(sect);
	}
	*slptime = 0;
	return 0;
}
