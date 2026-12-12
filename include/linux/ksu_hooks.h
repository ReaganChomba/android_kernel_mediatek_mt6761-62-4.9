/* SPDX-License-Identifier: GPL-2.0 */
#ifndef _LINUX_X652_KSU_HOOKS_H
#define _LINUX_X652_KSU_HOOKS_H
#include <linux/types.h>
struct file;
struct filename;
struct inode;
struct linux_binprm;
#ifdef CONFIG_KSU_MANUAL_HOOK
extern bool ksu_execveat_hook;
extern bool ksu_vfs_read_hook;
extern bool ksu_input_hook;
int ksu_handle_execveat(int *fd, struct filename **filename, void *argv, void *envp, int *flags);
int ksu_handle_execveat_sucompat(int *fd, struct filename **filename, void *argv, void *envp, int *flags);
int ksu_handle_faccessat(int *dfd, const char __user **filename, int *mode, int *flags);
int ksu_handle_stat(int *dfd, const char __user **filename, int *flags);
int ksu_handle_vfs_read(struct file **file, char __user **buf, size_t *count, loff_t **pos);
int ksu_handle_input_handle_event(unsigned int *type, unsigned int *code, int *value);
int ksu_handle_devpts(struct inode *inode);
bool ksu_allow_ksud_nosuid(const struct linux_binprm *bprm,
			 u32 old_sid, u32 new_sid);
#endif
#endif
