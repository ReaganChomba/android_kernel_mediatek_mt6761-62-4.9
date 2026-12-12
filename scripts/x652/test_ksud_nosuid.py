#!/usr/bin/env python3
"""Compile the real trusted-daemon guard and exercise its denial boundaries."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
source = (ROOT / 'drivers/kernelsu/selinux/selinux.c').read_text()
start = source.index('bool ksu_allow_ksud_nosuid(')
end = source.index('\n}', start) + 2
function = source[start:end]
HARNESS = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <sys/stat.h>
typedef uint32_t u32;
#define LSM_UNSAFE_NO_NEW_PRIVS 4
#define GLOBAL_ROOT_UID 0
#define uid_eq(a,b) ((a)==(b))
#define KSUD_PATH "/data/adb/ksud"
#define KERNEL_SU_DOMAIN "u:r:su:s0"
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
struct inode { unsigned int i_mode, i_uid; };
struct file { struct inode inode; const char *f_path; };
struct linux_binprm { struct file *file; unsigned int unsafe; };
struct task { const char *comm; };
static struct task init_task = { "init" };
static struct task *current = &init_task;
static unsigned int uid, euid;
static bool resolution_error;
static unsigned int current_uid(void) { return uid; }
static unsigned int current_euid(void) { return euid; }
static struct inode *file_inode(struct file *file) { return &file->inode; }
static char *d_path(const char **path, char *buf, unsigned long len)
{ (void)buf; (void)len; return (char *)*path; }
static int security_secctx_to_secid(const char *name, unsigned long len, u32 *sid)
{
    assert(strlen(name)==len);
    *sid = !strcmp(name, "u:r:init:s0") ? 61 : 62;
    return resolution_error ? -1 : 0;
}
'''
MAIN = r'''
int main(void)
{
    struct file file = { {S_IFREG|0755, 0}, KSUD_PATH };
    struct linux_binprm b = { &file, 0 };
    assert(ksu_allow_ksud_nosuid(&b,61,62));
    assert(!ksu_allow_ksud_nosuid(NULL,61,62));
    b.file=NULL; assert(!ksu_allow_ksud_nosuid(&b,61,62)); b.file=&file;
    b.unsafe=LSM_UNSAFE_NO_NEW_PRIVS;
    assert(!ksu_allow_ksud_nosuid(&b,61,62)); b.unsafe=0;
    uid=2000; assert(!ksu_allow_ksud_nosuid(&b,61,62)); uid=0;
    euid=2000; assert(!ksu_allow_ksud_nosuid(&b,61,62)); euid=0;
    current->comm="sh"; assert(!ksu_allow_ksud_nosuid(&b,61,62));
    current->comm="init";
    file.inode.i_uid=2000; assert(!ksu_allow_ksud_nosuid(&b,61,62));
    file.inode.i_uid=0;
    file.inode.i_mode=S_IFDIR|0755; assert(!ksu_allow_ksud_nosuid(&b,61,62));
    file.inode.i_mode=S_IFREG|0775; assert(!ksu_allow_ksud_nosuid(&b,61,62));
    file.inode.i_mode=S_IFREG|0757; assert(!ksu_allow_ksud_nosuid(&b,61,62));
    file.inode.i_mode=S_IFREG|0755;
    file.f_path="/data/local/tmp/ksud";
    assert(!ksu_allow_ksud_nosuid(&b,61,62));
    file.f_path="/data/adb/ksud (deleted)";
    assert(!ksu_allow_ksud_nosuid(&b,61,62));
    file.f_path=(void *)(intptr_t)-22;
    assert(!ksu_allow_ksud_nosuid(&b,61,62)); file.f_path=KSUD_PATH;
    assert(!ksu_allow_ksud_nosuid(&b,60,62));
    assert(!ksu_allow_ksud_nosuid(&b,61,63));
    resolution_error=true; assert(!ksu_allow_ksud_nosuid(&b,61,62));
    return 0;
}
'''
cc = os.environ.get('HOSTCC') or shutil.which('gcc')
with tempfile.TemporaryDirectory(prefix='x652-nosuid-') as tmp:
    tmp = Path(tmp)
    path, exe = tmp/'test.c', tmp/('test.exe' if os.name == 'nt' else 'test')
    path.write_text(HARNESS + function + MAIN)
    subprocess.run([cc, '-Wall', '-Wextra', '-Werror', str(path), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
hook = (ROOT/'security/selinux/hooks.c').read_text()
body = hook[hook.index('static int check_nnp_nosuid('):hook.index('static int selinux_bprm_set_creds(')]
assert 'nosuid && !nnp &&' in body
assert body.index('ksu_allow_ksud_nosuid(') < body.index('security_bounded_transition(')
assert 'if (nnp)' in body and 'return -EPERM;' in body and 'return -EACCES;' in body
print('PASS: 17 compiled daemon-guard cases; NNP and native fallback retained')
