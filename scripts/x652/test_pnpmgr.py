"""Compile actual pnpmgr callbacks and compare synthetic stock replay vectors.

No device access. Mocks describe algorithm inputs, not native structure ABI.
"""
from pathlib import Path
import ctypes as C
import gzip
import json
import os
import shutil
import subprocess
import tempfile

K=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
source=(K/'kernel/power/x652_pnpmgr.c').read_text()
# Compile the actual structs, queues, callbacks, attribute tables and ioctl.
body=source[source.index('#define PNP_DEPTH'):source.index('static struct cdev pnp_cdev;')]
# Windows LLP64 has a32-bit unsigned long; this host-only signature adapter
# preserves pointer width. Production ARM64 source and ioctl encoding stay put.
body=body.replace('unsigned long arg)', 'uintptr_t arg)')
wrappers=r'''
_Static_assert(sizeof(struct pnp_foreground) == 144, "event size");
_Static_assert(offsetof(struct pnp_foreground, name) == 16, "name offset");
_Static_assert(PNP_TIDS == 0xc0046b1aU, "ioctl value");
static struct kobj_attribute *lookup(const char *name) {
 const struct attribute_group *groups[] = { &pnp_root_group, &pnp_ams_group };
 for (size_t g = 0; g < 2; g++)
  for (struct attribute **p = groups[g]->attrs; *p; p++)
   if (!strcmp((*p)->name, name)) return (struct kobj_attribute *)*p;
 return NULL;
}
TEST_EXPORT void reset(void) {
 process_head = process_tail = foreground_head = foreground_tail = 0;
 memset(process_queue, 0, sizeof(process_queue));
 memset(foreground_queue, 0, sizeof(foreground_queue));
 memset(activity, 0, sizeof(activity)); strcpy(activity, "default");
 memset(usage, 0, sizeof(usage)); strcpy(usage, "-1");
 state = install = mwn = 0; ime = -1;
 copy_in_fail = copy_out_fail = alloc_fail = 0; mock_head = NULL;
}
TEST_EXPORT ssize_t operation(const char *name, int write,
 const char *input, size_t count, char *out) {
 struct kobj_attribute *a = lookup(name);
 notified[0] = 0;
 if (!a) return -ENOENT;
 return write ? a->store(NULL, a, input, count) : a->show(NULL, a, out);
}
TEST_EXPORT const char *notification(void) { return notified; }
static struct task_struct tasks[600];
static struct signal_struct signals[600];
TEST_EXPORT void snapshot_tasks(void) {
 memset(tasks, 0, sizeof(tasks));
 for (int i=0;i<6;i++) {
  tasks[i].uid=10001; tasks[i].pid=100+i; tasks[i].mm_valid=1;
  tasks[i].signal=&signals[i]; signals[i].oom_score_adj=0;
  if(i<5)tasks[i].next=&tasks[i+1];
 }
 tasks[0].uid=10000; signals[1].oom_score_adj=-1;
 tasks[3].flags=PF_KTHREAD; tasks[4].mm_valid=0;
 tasks[5].uid=20000; signals[5].oom_score_adj=900;
 mock_head=&tasks[0];
}
TEST_EXPORT void thread_tasks(int count) {
 memset(tasks, 0, sizeof(tasks));
 tasks[0].pid=1000; mock_head=&tasks[0];
 for(int i=0;i<count;i++) {
  tasks[i+1].pid=2000+i;
  if(i+1<count)tasks[i+1].thread_next=&tasks[i+2];
 }
 tasks[0].threads=count ? &tasks[1] : NULL;
}
TEST_EXPORT long thread_ioctl(unsigned int cmd, void *arg, int in, int out, int alloc) {
 copy_in_fail=in; copy_out_fail=out; alloc_fail=alloc;
 return pnp_fops.unlocked_ioctl(NULL,cmd,(uintptr_t)arg);
}
'''

def check(lib,fixtures):
 count=0
 lib.operation.argtypes=[C.c_char_p,C.c_int,C.c_char_p,C.c_size_t,C.c_void_p]
 lib.operation.restype=C.c_int64;lib.notification.restype=C.c_char_p
 def op(name,value=None):
  out=C.create_string_buffer(4096);text=b'' if value is None else value.encode()
  ret=lib.operation(name.encode(),value is not None,text,len(text),out)
  return ret,out.value.decode(),lib.notification().decode()
 for row in fixtures['rows']:
  ret,out,notify=op(row['attr'],row.get('value') if row['op']=='write' else None)
  assert ret==row['ret'],(count,row,ret)
  if row['op']=='read':assert out==row['output'],(count,row,out)
  assert ([notify] if notify else [])==row['notify'],(count,row,notify)
  count+=1
 # Native snapshot iteration: no sleeping under RCU/task lock, only eligible
 # userspace tasks. These service-mock checks are distinct from binary replay.
 lib.reset();lib.snapshot_tasks();op('adj','snapshot')
 assert op('adj')[1]=='10001,102,0'
 assert op('adj')[1]=='20000,105,900'
 assert op('adj')[1]=='0,0,0'
 lib.thread_ioctl.argtypes=[C.c_uint,C.c_void_p,C.c_int,C.c_int,C.c_int]
 lib.thread_ioctl.restype=C.c_long
 for n in [0,1,5,511,512,599]:
  lib.thread_tasks(n);buf=(C.c_int*512)(*([-99]*512));buf[0]=1000
  assert lib.thread_ioctl(0xc0046b1a,buf,0,0,0)==0
  length=min(n,511)
  assert list(buf)[:length]==list(range(2000,2000+length))
  assert list(buf)[max(length,1):]==[-99]*(512-max(length,1))
 assert lib.thread_ioctl(0x1200,None,0,0,0)==-22
 assert lib.thread_ioctl(0x6b01,None,0,0,0)==0
 assert lib.thread_ioctl(0xc0046b1a,None,1,0,0)==-14
 buf[0]=1000
 assert lib.thread_ioctl(0xc0046b1a,buf,0,1,0)==-14
 assert lib.thread_ioctl(0xc0046b1a,buf,0,0,1)==-12
 return count

def main():
 cc=os.environ.get('HOSTCC') or shutil.which('gcc') or 'C:/w64devkit/bin/gcc.exe'
 fixtures=json.loads(gzip.decompress((HERE/'fixtures/pnpmgr-stock.json.gz').read_bytes()))
 count=0
 with tempfile.TemporaryDirectory(prefix='pnp-check-') as tmp:
  tmp=Path(tmp);cfile=tmp/'pnp.c';dll=tmp/('pnp.dll' if os.name=='nt' else 'pnp.so')
  cfile.write_text('#include "pnpmgr_host.h"\n'+body+'\n'+wrappers)
  subprocess.run([cc,'-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',
   '-shared','-fPIC','-I',str(HERE),'-I',str(K/'include/uapi'),str(cfile),'-o',str(dll)],check=True)
  lib=C.CDLL(str(dll));lib.reset()
  try:
   count=check(lib,fixtures)
  finally:
   if os.name=='nt':
    import _ctypes
    _ctypes.FreeLibrary(lib._handle)
 print(f'{count} actual C / stock-instruction pnpmgr sysfs comparisons passed; '
       'snapshot filters, ioctl bounds/copy/allocation failures passed')

if __name__=='__main__':main()
