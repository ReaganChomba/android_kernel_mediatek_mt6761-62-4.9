// SPDX-License-Identifier: GPL-2.0
/* X652 metadata ABI recovered from stock Image-elf. ABI/translation reference:
 * physwizz/a107f-old, 1bdacdb4699e1b1c6a5f3f67eda43c6fe3f511bf,
 * drivers/misc/mediatek/mdp/{mdp_def_ex.h,mdp_ioctl_ex.c}.
 * Uses this tree's native packet, scheduler, DMA-buffer and event providers.
 */
#include <linux/bitmap.h>
#include <linux/fs.h>
#include <linux/mutex.h>
#include <linux/slab.h>
#include <linux/uaccess.h>
#include <linux/vmalloc.h>
#include "cmdq_device.h"
#include "cmdq_record.h"
#include "cmdq_mdp_common.h"
#include "cmdq_mdp_pmqos.h"
#include "cmdq_x652_mdp.h"

#define X652_RB_SLOTS 512
#define X652_RB_COUNT 4096
#define X652_META_COUNT 0x100000
#define X652_INORDER (1ULL << 55)

/* Stock .rodata at 0xffffff8008e9d398, indexed by metadata engine IDs. */
static const u32 x652_mdp_bases[] = {
	0x14000000, 0x14004000, 0x14005000, 0x14006000, 0x14007000,
	0x14008000, 0x14009000, 0x1400a000, 0x1400f000, 0x14001000,
	0x15000000, 0x15004000, 0x15007000, 0x15020000, 0x15022000,
};

struct x652_rb_slot {
	u32 count, users;
	dma_addr_t pa;
	struct file *owner;
};

struct x652_mdp_job {
	struct list_head list;
	u64 id;
	struct cmdqRecStruct *handle;
	struct file *owner;
	DECLARE_BITMAP(slots, X652_RB_SLOTS);
};

static DEFINE_MUTEX(x652_mdp_mutex);
static LIST_HEAD(x652_mdp_jobs);
static struct x652_rb_slot x652_rb[X652_RB_SLOTS];
static u64 x652_job_id = 1;

static u32 x652_hw_reg(u16 engine, u16 offset)
{
	u32 base;

	if (engine >= ARRAY_SIZE(x652_mdp_bases) || offset > 0x1000)
		return 0;
	base = x652_mdp_bases[engine];
	offset &= ~3;
	if (base == cmdq_dev_get_module_base_PA_GCE() && offset != 0x90)
		return 0;
	return base + offset;
}

/* Caller holds x652_mdp_mutex; job retains the slot through hardware wait. */
static dma_addr_t x652_read_id(struct file *owner, u32 id,
			     struct x652_mdp_job *job)
{
	u32 slot = id >> 16, offset = id & 0xffff;

	if (slot >= X652_RB_SLOTS || !x652_rb[slot].pa ||
	    x652_rb[slot].owner != owner || offset >= x652_rb[slot].count)
		return 0;
	if (job && !test_and_set_bit(slot, job->slots))
		x652_rb[slot].users++;
	return x652_rb[slot].pa + offset * sizeof(u32);
}

static void x652_job_free(struct x652_mdp_job *job)
{
	unsigned long slot;

	cmdq_task_destroy(job->handle);
	mutex_lock(&x652_mdp_mutex);
	for_each_set_bit(slot, job->slots, X652_RB_SLOTS)
		x652_rb[slot].users--;
	mutex_unlock(&x652_mdp_mutex);
	kfree(job);
}

static int x652_read_values(struct file *file, struct mdp_read_readback *req)
{
	u32 *ids, *values, i;
	dma_addr_t pa;
	int ret = 0;

	if (!req->count)
		return 0;
	if (req->count > CMDQ_MAX_DUMP_REG_COUNT)
		return -EINVAL;
	ids = memdup_user(CMDQ_U32_PTR(req->ids), req->count * sizeof(*ids));
	if (IS_ERR(ids))
		return PTR_ERR(ids);
	values = kcalloc(req->count, sizeof(*values), GFP_KERNEL);
	if (!values) {
		kfree(ids);
		return -ENOMEM;
	}
	mutex_lock(&x652_mdp_mutex);
	for (i = 0; i < req->count; i++) {
		pa = x652_read_id(file, ids[i], NULL);
		if (!pa) {
			ret = -EINVAL;
			break;
		}
		values[i] = cmdqCoreReadWriteAddress(pa);
	}
	mutex_unlock(&x652_mdp_mutex);
	if (!ret && copy_to_user(CMDQ_U32_PTR(req->ret_values), values,
				req->count * sizeof(*values)))
		ret = -EFAULT;
	kfree(values);
	kfree(ids);
	return ret;
}

static int x652_translate(struct x652_mdp_job *job, struct op_meta *meta)
{
	struct cmdqRecStruct *handle = job->handle;
	u32 reg = x652_hw_reg(meta->engine, meta->offset), from;
	dma_addr_t pa;
	s32 event, ret;

	switch (meta->op) {
	case CMDQ_MOP_WRITE:
	case CMDQ_MOP_WRITE_SEC:
		return reg ? cmdq_pkt_write_value_addr(handle->pkt, reg,
			meta->value, meta->op == CMDQ_MOP_WRITE ? meta->mask : ~0U)
			: -EINVAL;
	case CMDQ_MOP_READ:
		if (!reg)
			return -EINVAL;
		mutex_lock(&x652_mdp_mutex);
		pa = x652_read_id(job->owner, meta->readback_id, job);
		mutex_unlock(&x652_mdp_mutex);
		return pa ? cmdq_op_read_reg_to_mem(handle, pa, 0, reg) : -EINVAL;
	case CMDQ_MOP_POLL:
		return reg ? cmdq_op_poll(handle, reg, meta->value, meta->mask)
			: -EINVAL;
	case CMDQ_MOP_WAIT:
		return cmdq_op_wait(handle, meta->event);
	case CMDQ_MOP_WAIT_NO_CLEAR:
		return cmdq_op_wait_no_clear(handle, meta->event);
	case CMDQ_MOP_CLEAR:
		return cmdq_op_clear_event(handle, meta->event);
	case CMDQ_MOP_SET:
		return cmdq_op_set_event(handle, meta->event);
	case CMDQ_MOP_ACQUIRE:
		if (meta->event >= CMDQ_SYNC_TOKEN_MAX)
			return -EINVAL;
		event = cmdq_core_get_event_value(meta->event);
		if (event < 0 || event >= CMDQ_EVENT_MAX)
			return -EINVAL;
		/* Stock acquire WFE argument 0x80018000. */
		return cmdq_pkt_append_command(handle->pkt, 0x8000, 0x8001,
			event, 0, 0, 0, 0, CMDQ_CODE_WFE);
	case CMDQ_MOP_WRITE_FD:
		/* Stock port table is all zero; CONFIG_MTK_IOMMU_V2=n. */
		return -EINVAL;
	case CMDQ_MOP_WRITE_FROM_REG:
		from = x652_hw_reg(meta->from_engine, meta->from_offset);
		if (!reg || !from)
			return -EINVAL;
		ret = cmdq_op_read_reg(handle, from, &handle->arg_value, ~0U);
		return ret ? ret : cmdq_op_write_reg(handle, reg,
			handle->arg_value, ~0U);
	case CMDQ_MOP_NOP:
		return 0;
	default:
		return -EINVAL;
	}
}

static int x652_read_v1(struct x652_mdp_job *job, struct mdp_submit *req)
{
	struct hw_meta *metas;
	struct cmdqRecStruct *handle = job->handle;
	u32 i, reg;
	int ret = 0;

	if (!req->read_count_v1)
		return 0;
	metas = memdup_user(CMDQ_U32_PTR(req->hw_metas_read_v1),
		req->read_count_v1 * sizeof(*metas));
	if (IS_ERR(metas))
		return PTR_ERR(metas);
	handle->user_reg_count = req->read_count_v1;
	handle->reg_count = req->read_count_v1;
	handle->reg_values = cmdq_core_alloc_hw_buffer(cmdq_dev_get(),
		handle->reg_count * sizeof(u32), &handle->reg_values_pa, GFP_KERNEL);
	if (!handle->reg_values) {
		kfree(metas);
		return -ENOMEM;
	}
	for (i = 0; i < req->read_count_v1; i++) {
		reg = x652_hw_reg(metas[i].engine, metas[i].offset);
		ret = reg ? cmdq_op_read_reg_to_mem(handle,
			handle->reg_values_pa, i, reg) : -EINVAL;
		if (ret)
			break;
	}
	kfree(metas);
	return ret;
}

static int x652_submit(struct file *file, unsigned long arg)
{
	struct mdp_submit req;
	struct x652_mdp_job *job;
	struct cmdqRecStruct *handle;
	struct op_meta *metas;
	u32 i;
	int ret;

	if (copy_from_user(&req, (void __user *)arg, sizeof(req)))
		return -EFAULT;
	if (!req.meta_count || req.meta_count > X652_META_COUNT ||
	    req.read_count_v1 > CMDQ_MAX_DUMP_REG_COUNT ||
	    req.prop_size > CMDQ_MAX_USER_PROP_SIZE)
		return -EINVAL;
	/* Target secure setup is a stub; don't claim secure execution. */
	if (req.secData.is_secure)
		return -EOPNOTSUPP;
	metas = vmalloc(req.meta_count * sizeof(*metas));
	if (!metas)
		return -ENOMEM;
	if (copy_from_user(metas, CMDQ_U32_PTR(req.metas),
			req.meta_count * sizeof(*metas))) {
		vfree(metas);
		return -EFAULT;
	}
	job = kzalloc(sizeof(*job), GFP_KERNEL);
	if (!job) {
		vfree(metas);
		return -ENOMEM;
	}
	job->owner = file;
	ret = cmdq_task_create(CMDQ_SCENARIO_USER_MDP, &job->handle);
	if (ret) {
		kfree(job);
		vfree(metas);
		return ret;
	}
	handle = job->handle;
	handle->engineFlag = req.engine_flag & ~X652_INORDER;
	handle->force_inorder = !!(req.engine_flag & X652_INORDER);
	handle->pkt->priority = req.priority;
	handle->node_private = file->private_data;
	if (req.prop_size && req.prop_addr) {
		/* Native PMQOS may read its full typed property structure. */
		handle->prop_size = max_t(u32, req.prop_size, sizeof(struct mdp_pmqos));
		handle->prop_addr = kzalloc(handle->prop_size, GFP_KERNEL);
		if (!handle->prop_addr) {
			ret = -ENOMEM;
			goto failed;
		}
		if (copy_from_user(handle->prop_addr, CMDQ_U32_PTR(req.prop_addr),
				   req.prop_size)) {
			ret = -EFAULT;
			goto failed;
		}
	}
	for (i = 0; i < req.meta_count; i++) {
		ret = x652_translate(job, &metas[i]);
		if (ret)
			goto failed;
	}
	ret = x652_read_v1(job, &req);
	if (ret)
		goto failed;
	ret = cmdq_pkt_finalize(handle->pkt);
	if (ret)
		goto failed;
	handle->finalized = true;
	ret = cmdq_mdp_flush_async_impl(handle);
	if (ret)
		goto failed;
	vfree(metas);
	mutex_lock(&x652_mdp_mutex);
	if (!x652_job_id)
		x652_job_id++;
	job->id = x652_job_id++;
	req.job_id = job->id;
	/* Publish only after returning a usable ID to userspace. */
	if (copy_to_user((void __user *)arg, &req, sizeof(req))) {
		mutex_unlock(&x652_mdp_mutex);
		cmdq_mdp_wait(handle, NULL);
		x652_job_free(job);
		return -EFAULT;
	}
	list_add_tail(&job->list, &x652_mdp_jobs);
	mutex_unlock(&x652_mdp_mutex);
	return 0;
failed:
	vfree(metas);
	x652_job_free(job);
	return ret;
}

static int x652_wait(struct file *file, unsigned long arg)
{
	struct mdp_wait req;
	struct x652_mdp_job *job, *found = NULL;
	int ret;

	if (copy_from_user(&req, (void __user *)arg, sizeof(req)))
		return -EFAULT;
	mutex_lock(&x652_mdp_mutex);
	list_for_each_entry(job, &x652_mdp_jobs, list) {
		if (job->id == req.job_id && job->owner == file) {
			found = job;
			list_del(&job->list);
			break;
		}
	}
	mutex_unlock(&x652_mdp_mutex);
	if (!found)
		return -EFAULT;
	ret = cmdq_mdp_wait(found->handle, NULL);
	if (!ret && req.read_v1_result.count != found->handle->user_reg_count)
		ret = -ENOMEM;
	if (!ret && req.read_v1_result.count &&
	    copy_to_user(CMDQ_U32_PTR(req.read_v1_result.ret_values),
		found->handle->reg_values, req.read_v1_result.count * sizeof(u32)))
		ret = -EFAULT;
	if (!ret)
		ret = x652_read_values(file, &req.read_result);
	x652_job_free(found);
	return ret;
}

static int x652_slots(struct file *file, unsigned int command, unsigned long arg)
{
	struct mdp_readback req;
	u32 slot;
	int ret;

	if (copy_from_user(&req, (void __user *)arg, sizeof(req)))
		return -EFAULT;
	mutex_lock(&x652_mdp_mutex);
	if (command == CMDQ_IOCTL_ALLOC_READBACK_SLOTS) {
		if (!req.count || req.count > X652_RB_COUNT) {
			ret = -EINVAL;
			goto out;
		}
		for (slot = 0; slot < X652_RB_SLOTS && x652_rb[slot].pa; slot++)
			;
		if (slot == X652_RB_SLOTS) {
			ret = -ENOMEM;
			goto out;
		}
		ret = cmdqCoreAllocWriteAddress(req.count, &x652_rb[slot].pa);
		if (ret)
			goto out;
		x652_rb[slot].count = req.count;
		x652_rb[slot].owner = file;
		req.start_id = slot << 16;
		if (copy_to_user((void __user *)arg, &req, sizeof(req))) {
			cmdqCoreFreeWriteAddress(x652_rb[slot].pa);
			memset(&x652_rb[slot], 0, sizeof(x652_rb[slot]));
			ret = -EFAULT;
		}
	} else {
		slot = req.start_id >> 16;
		ret = -EINVAL;
		if (slot >= X652_RB_SLOTS || x652_rb[slot].owner != file ||
		    !x652_rb[slot].pa)
			goto out;
		if (x652_rb[slot].users) {
			ret = -EBUSY;
			goto out;
		}
		ret = cmdqCoreFreeWriteAddress(x652_rb[slot].pa);
		if (!ret)
			memset(&x652_rb[slot], 0, sizeof(x652_rb[slot]));
	}
out:
	mutex_unlock(&x652_mdp_mutex);
	return ret;
}

long x652_mdp_ioctl(struct file *file, unsigned int command, unsigned long arg)
{
	struct mdp_read_readback req;

	BUILD_BUG_ON(sizeof(struct op_meta) != 16);
	BUILD_BUG_ON(sizeof(struct mdp_submit) != 328);
	BUILD_BUG_ON(offsetof(struct mdp_submit, job_id) != 64);
	BUILD_BUG_ON(sizeof(struct mdp_wait) != 48);
	switch (command) {
	case CMDQ_IOCTL_ASYNC_EXEC:
		return x652_submit(file, arg);
	case CMDQ_IOCTL_ASYNC_WAIT:
		return x652_wait(file, arg);
	case CMDQ_IOCTL_ALLOC_READBACK_SLOTS:
	case CMDQ_IOCTL_FREE_READBACK_SLOTS:
		return x652_slots(file, command, arg);
	case CMDQ_IOCTL_READ_READBACK_SLOTS:
		if (copy_from_user(&req, (void __user *)arg, sizeof(req)))
			return -EFAULT;
		return x652_read_values(file, &req);
	default:
		return -ENOIOCTLCMD;
	}
}

void x652_mdp_release(struct file *file)
{
	struct x652_mdp_job *job, *found;
	u32 slot;

	for (;;) {
		found = NULL;
		mutex_lock(&x652_mdp_mutex);
		list_for_each_entry(job, &x652_mdp_jobs, list) {
			if (job->owner == file) {
				found = job;
				list_del(&job->list);
				break;
			}
		}
		mutex_unlock(&x652_mdp_mutex);
		if (!found)
			break;
		cmdq_mdp_wait(found->handle, NULL);
		x652_job_free(found);
	}
	mutex_lock(&x652_mdp_mutex);
	for (slot = 0; slot < X652_RB_SLOTS; slot++) {
		if (x652_rb[slot].owner != file || !x652_rb[slot].pa)
			continue;
		cmdqCoreFreeWriteAddress(x652_rb[slot].pa);
		memset(&x652_rb[slot], 0, sizeof(x652_rb[slot]));
	}
	mutex_unlock(&x652_mdp_mutex);
}
