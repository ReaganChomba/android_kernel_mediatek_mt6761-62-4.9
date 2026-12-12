#!/usr/bin/env python3
"""Compile actual UAPI, register validation, slot lookup and metadata dispatch."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
V3 = ROOT/'drivers/misc/mediatek/cmdq/v3'
source = (V3/'cmdq_x652_mdp.c').read_text()
definitions = (V3/'cmdq_def.h').read_text()


def function(name):
    start = source.rfind('\nstatic ', 0, source.index(name+'(')) + 1
    begin = source.index('{', source.index(name+'(', start))
    level = 1
    end = begin + 1
    while level:
        level += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


def structure(name):
    return re.search(r'struct '+name+r' \{.*?\n\};', definitions, re.S).group()


prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <errno.h>
typedef uint16_t u16;
typedef uint32_t u32;
typedef int32_t s32;
typedef uint64_t u64;
typedef uint64_t dma_addr_t;
typedef uint64_t cmdqU32Ptr_t;
#define CMDQ_ISP_META_CNT 8
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define X652_RB_SLOTS 512
#define CMDQ_SYNC_TOKEN_MAX 1024
#define CMDQ_EVENT_MAX 1024
#define CMDQ_CODE_WFE 0x20
'''
prefix += '#include "'+(ROOT/'include/uapi/asm-generic/ioctl.h').as_posix()+'"\n'
prefix += '\n'.join(structure(n) for n in ['cmdqMetaBuf','cmdqSecIspMeta','cmdqSecDataStruct'])
prefix += '\n'+re.sub(r'^#include.*$', '', (V3/'cmdq_x652_mdp.h').read_text(), flags=re.M)
prefix += r'''
struct file { int id; };
struct pkt { int id; };
struct cmdqRecStruct { struct pkt *pkt; u64 arg_value; };
struct x652_rb_slot { u32 count,users; dma_addr_t pa; struct file *owner; };
struct x652_mdp_job { struct cmdqRecStruct *handle; struct file *owner;
    unsigned long slots[512/(sizeof(unsigned long)*8)]; };
static struct x652_rb_slot x652_rb[512];
static u32 gce = 0x10228000;
static int last, calls, locked;
static u64 address, value, mask;
static int test_and_set_bit(unsigned int b,unsigned long *v)
{ unsigned int n=sizeof(unsigned long)*8; unsigned long bit=1UL<<(b%n);
  int old=!!(v[b/n]&bit); v[b/n]|=bit; return old; }
static void mutex_lock(int *m) { (void)m; assert(!locked); locked=1; }
static void mutex_unlock(int *m) { (void)m; assert(locked); locked=0; }
static int x652_mdp_mutex;
static u32 cmdq_dev_get_module_base_PA_GCE(void) { return gce; }
static int cmdq_pkt_write_value_addr(struct pkt *p,u32 a,u32 v,u32 m)
{ assert(p); last=1; calls++; address=a; value=v; mask=m; return 0; }
static int cmdq_op_read_reg_to_mem(struct cmdqRecStruct *h,dma_addr_t pa,u32 i,u32 r)
{ assert(h && !i); last=2; calls++; address=r; value=pa; return 0; }
static int cmdq_op_poll(struct cmdqRecStruct *h,u32 r,u32 v,u32 m)
{ assert(h); last=3; calls++; address=r; value=v; mask=m; return 0; }
static int cmdq_op_wait(struct cmdqRecStruct *h,u16 e)
{ assert(h); last=4; calls++; value=e; return 0; }
static int cmdq_op_wait_no_clear(struct cmdqRecStruct *h,u16 e)
{ assert(h); last=5; calls++; value=e; return 0; }
static int cmdq_op_clear_event(struct cmdqRecStruct *h,u16 e)
{ assert(h); last=6; calls++; value=e; return 0; }
static int cmdq_op_set_event(struct cmdqRecStruct *h,u16 e)
{ assert(h); last=7; calls++; value=e; return 0; }
static int cmdq_core_get_event_value(u16 e) { return e==999 ? -1 : e; }
static int cmdq_pkt_append_command(struct pkt *p,u16 c,u16 b,u16 a,
    int d,int e,int f,int g,int op)
{ assert(p && !d && !e && !f && !g && op==CMDQ_CODE_WFE);
  assert(c==0x8000 && b==0x8001); last=8; calls++; value=a; return 0; }
static int cmdq_op_read_reg(struct cmdqRecStruct *h,u32 a,u64 *out,u32 m)
{ assert(h && out==&h->arg_value && m==~0U); calls++; address=a; *out=123; return 0; }
static int cmdq_op_write_reg(struct cmdqRecStruct *h,u32 a,u64 v,u32 m)
{ assert(h && v==123 && m==~0U); last=9; calls++; address=a; return 0; }
'''
table = re.search(r'static const u32 x652_mdp_bases\[\] = \{.*?\n\};', source, re.S).group()
code = prefix + table + '\n' + '\n'.join(function(n) for n in ['x652_hw_reg','x652_read_id','x652_translate'])
code += r'''
int main(void)
{
    struct file file={1}, other={2}; struct pkt pkt={0};
    struct cmdqRecStruct handle={&pkt,0};
    struct x652_mdp_job job={.handle=&handle,.owner=&file};
    struct op_meta meta={0}; unsigned int i,j; int result;
    const int expected[12]={1,2,3,4,5,6,7,8,0,9,1,0};
    _Static_assert(sizeof(struct op_meta)==16,"metadata ABI");
    _Static_assert(sizeof(struct mdp_submit)==328,"submit ABI");
    _Static_assert(offsetof(struct mdp_submit,job_id)==64,"job ABI");
    _Static_assert(offsetof(struct mdp_submit,secData)==72,"secure ABI");
    _Static_assert(sizeof(struct mdp_wait)==48,"wait ABI");
    _Static_assert(CMDQ_IOCTL_ASYNC_EXEC==0x41487814U,"exec ioctl");
    _Static_assert(CMDQ_IOCTL_ASYNC_WAIT==0x80307815U,"wait ioctl");
    _Static_assert(CMDQ_IOCTL_ALLOC_READBACK_SLOTS==0x40087816U,"alloc ioctl");
    _Static_assert(CMDQ_IOCTL_FREE_READBACK_SLOTS==0x40087817U,"free ioctl");
    _Static_assert(CMDQ_IOCTL_READ_READBACK_SLOTS==0x40187818U,"read ioctl");
    for(i=0;i<15;i++) for(j=0;j<=4096;j++)
        assert(x652_hw_reg(i,j)==x652_mdp_bases[i]+(j&~3U));
    assert(!x652_hw_reg(15,0) && !x652_hw_reg(0,4097));
    gce=x652_mdp_bases[0]; assert(!x652_hw_reg(0,0));
    assert(x652_hw_reg(0,0x93)==gce+0x90); gce=0x10228000;
    x652_rb[2]=(struct x652_rb_slot){4,0,0x30000000,&file};
    assert(x652_read_id(&file,0x20003,&job)==0x3000000c);
    assert(x652_read_id(&file,0x20003,&job)==0x3000000c && x652_rb[2].users==1);
    assert(!x652_read_id(&other,0x20003,&job));
    assert(!x652_read_id(&file,0x20004,&job));
    assert(!x652_read_id(&file,0x2000000,&job));
    for(i=0;i<12;i++) {
        memset(&meta,0,sizeof(meta)); meta.op=i; meta.engine=1;
        meta.offset=0x90; meta.value=0x20003; meta.mask=~0U;
        if(i==CMDQ_MOP_WRITE_FROM_REG) {meta.from_engine=2;meta.from_offset=0x100;}
        last=0; calls=0; result=x652_translate(&job,&meta);
        assert(result==(i==CMDQ_MOP_WRITE_FD ? -EINVAL : 0));
        assert(last==expected[i]);
        assert(calls==(i==CMDQ_MOP_WRITE_FROM_REG ? 2 : expected[i]!=0));
    }
    meta.op=255; assert(x652_translate(&job,&meta)==-EINVAL);
    meta.op=CMDQ_MOP_WRITE;meta.engine=15;assert(x652_translate(&job,&meta)==-EINVAL);
    meta.op=CMDQ_MOP_ACQUIRE;meta.event=1024;assert(x652_translate(&job,&meta)==-EINVAL);
    meta.event=999;assert(x652_translate(&job,&meta)==-EINVAL);
    return 0;
}
'''
code = code.replace('int main(void)', 'static int primitive_tests(void)')
code += r'''
#define __user
#define X652_RB_COUNT 4096
static int fail_in, fail_out, fail_alloc, fail_free, allocations, frees;
static int copy_from_user(void *dst,const void *src,size_t n)
{ if(fail_in)return 1; memcpy(dst,src,n); return 0; }
static int copy_to_user(void *dst,const void *src,size_t n)
{ if(fail_out)return 1; memcpy(dst,src,n); return 0; }
static int cmdqCoreAllocWriteAddress(u32 n,dma_addr_t *pa)
{ assert(n && n<=4096); if(fail_alloc)return -ENOMEM;
  *pa=0x40000000+(++allocations)*0x4000; return 0; }
static int cmdqCoreFreeWriteAddress(dma_addr_t pa)
{ assert(pa); if(fail_free)return -EIO; frees++; return 0; }
'''
# Linux ARM64 uses LP64; Windows host uses LLP64. Keep the copied body's
# pointer-sized argument valid on both hosts without changing kernel source.
code += function('x652_slots').replace('unsigned long arg', 'uintptr_t arg')
code += r'''
int main(void)
{
    struct file file={1},other={2}; struct mdp_readback req={0};
    uintptr_t arg=(uintptr_t)&req; unsigned int i;
    primitive_tests(); memset(x652_rb,0,sizeof(x652_rb));
    assert(x652_slots(&file,CMDQ_IOCTL_ALLOC_READBACK_SLOTS,arg)==-EINVAL);
    req.count=4097;
    assert(x652_slots(&file,CMDQ_IOCTL_ALLOC_READBACK_SLOTS,arg)==-EINVAL);
    req.count=4; fail_in=1;
    assert(x652_slots(&file,CMDQ_IOCTL_ALLOC_READBACK_SLOTS,arg)==-EFAULT);
    fail_in=0; fail_alloc=1;
    assert(x652_slots(&file,CMDQ_IOCTL_ALLOC_READBACK_SLOTS,arg)==-ENOMEM);
    assert(!x652_rb[0].owner); fail_alloc=0; fail_out=1;
    assert(x652_slots(&file,CMDQ_IOCTL_ALLOC_READBACK_SLOTS,arg)==-EFAULT);
    assert(!x652_rb[0].pa && !x652_rb[0].owner && allocations==frees);
    fail_out=0;
    assert(!x652_slots(&file,CMDQ_IOCTL_ALLOC_READBACK_SLOTS,arg));
    assert(req.start_id==0 && x652_rb[0].owner==&file);
    assert(x652_slots(&other,CMDQ_IOCTL_FREE_READBACK_SLOTS,arg)==-EINVAL);
    x652_rb[0].users=1;
    assert(x652_slots(&file,CMDQ_IOCTL_FREE_READBACK_SLOTS,arg)==-EBUSY);
    x652_rb[0].users=0; fail_free=1;
    assert(x652_slots(&file,CMDQ_IOCTL_FREE_READBACK_SLOTS,arg)==-EIO);
    assert(x652_rb[0].owner==&file && x652_rb[0].pa); fail_free=0;
    assert(!x652_slots(&file,CMDQ_IOCTL_FREE_READBACK_SLOTS,arg));
    assert(x652_slots(&file,CMDQ_IOCTL_FREE_READBACK_SLOTS,arg)==-EINVAL);
    for(i=0;i<512;i++) {
        assert(!x652_slots(&file,CMDQ_IOCTL_ALLOC_READBACK_SLOTS,arg));
        assert(req.start_id==(i<<16));
    }
    assert(x652_slots(&file,CMDQ_IOCTL_ALLOC_READBACK_SLOTS,arg)==-ENOMEM);
    for(i=0;i<512;i++) {
        req.start_id=i<<16;
        assert(!x652_slots(&file,CMDQ_IOCTL_FREE_READBACK_SLOTS,arg));
    }
    assert(allocations==frees && !locked);
    return 0;
}
'''
cc = os.environ.get('HOSTCC') or shutil.which('gcc')
with tempfile.TemporaryDirectory(prefix='x652-mdp-') as tmp:
    tmp = Path(tmp)
    file, exe = tmp/'test.c', tmp/('test.exe' if os.name == 'nt' else 'test')
    file.write_text(code)
    subprocess.run([cc, '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(file), '-o', str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
print('PASS: stock ioctl/layout assertions; 61455 register cases; 12 opcode paths; slot ownership/bounds/references; allocation/copy/free failure unwind; 512-slot exhaustion/reuse')
