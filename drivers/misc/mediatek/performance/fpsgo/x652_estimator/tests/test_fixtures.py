#!/usr/bin/env python3
"""Compile the actual estimator and replay stock-instruction-derived fixtures.

No proprietary module, Unicorn or cross compiler is needed. Provider behavior
is modeled: this is an algorithm regression test, not a runtime acceptance test.
"""
import _ctypes
import ctypes as C
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent
SIZE=0x40000

def put64(mem,off,value):mem[off:off+8]=(value&((1<<64)-1)).to_bytes(8,'little')
def get64(mem,off):return int.from_bytes(mem[off:off+8],'little')

def run(lib,case):
    mem=C.create_string_buffer(SIZE);base=C.addressof(mem);image=bytearray(SIZE)
    image[20:24]=case['render'].to_bytes(4,'little',signed=True)
    for off,value in zip((0x800,0x808,0x820,0x828),case['ticks']):put64(image,off,value)
    put64(image,0x840,0xabcdeffedcba1234)
    image[0x850:0x854]=case['pid'].to_bytes(4,'little',signed=True)
    previous=24
    for index,timer in enumerate(case['timers']):
        off=0x1000+index*0x100
        put64(image,previous,base+off);put64(image,off+8,base+previous)
        for at,value in zip((48,56,64,72),timer[:4]):put64(image,off+at,value)
        image[off+80:off+84]=timer[4].to_bytes(4,'little',signed=True)
        previous=off
    C.memmove(base,bytes(image),SIZE)
    lib.xgf_test_setup(C.c_void_p(base),case['fail_at']);result=lib.xgf_test_run()
    stats=[lib.xgf_test_stat(i) for i in range(4)]
    frees=[lib.xgf_test_freed(i) for i in range(stats[2])]
    nodes=[];pointer=get64(mem.raw,24)
    while pointer:
        off=pointer-base
        assert 0x1000<=off<0x10000 and off not in nodes
        nodes.append(off);pointer=get64(mem.raw,off)
    return dict(result=result,out=get64(mem.raw,0x840),
        render=int.from_bytes(mem.raw[20:24],'little',signed=True),timers=nodes,
        attempts=stats[0],allocated=stats[1],resets=stats[3]),frees

def main():
    assert C.sizeof(C.c_void_p)==8,'LP64/64-bit host required'
    compiler=os.environ.get('HOSTCC') or shutil.which('gcc')
    if not compiler and os.name=='nt':compiler='C:/w64devkit/bin/gcc.exe'
    assert compiler,'Set HOSTCC to a GNU C compiler'
    with tempfile.TemporaryDirectory(prefix='x652-xgf-fixtures-') as name:
        tmp=Path(name)
        native=(HERE.parent.parent/'fbt/include/xgf.h').read_text()
        (tmp/'xgf_native_types.h').write_text(native.replace('#include <linux/rbtree.h>',''))
        dll=tmp/('xgf.dll' if os.name=='nt' else 'xgf.so')
        platform=['-Wl,--export-all-symbols'] if os.name=='nt' else ['-fPIC']
        subprocess.run([compiler,'-std=gnu11','-Wall','-Wextra','-Werror','-shared',
            *platform,'-I'+str(HERE),'-I'+str(tmp),str(HERE/'xgf_host_wrapper.c'),'-o',str(dll)],check=True)
        lib=C.CDLL(str(dll));lib.xgf_test_freed.restype=C.c_uint64
        fixtures=json.loads((HERE/'estimator-fixtures.json').read_text())
        try:
            for index,row in enumerate(fixtures):
                actual,frees=run(lib,row['input'])
                assert actual==row['expected'],(index,actual,row['expected'])
                assert frees==row['source_frees'],(index,frees,row['source_frees'])
        finally:
            if os.name=='nt':_ctypes.FreeLibrary(lib._handle)
            else:_ctypes.dlclose(lib._handle)
    print('PASS: %d stock-derived estimator fixtures, including ownership corrections' % len(fixtures))

if __name__=='__main__':main()
