#!/usr/bin/env python3
"""Compile actual adapted ownership across repeat, fail and retry sequences."""
import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('address_adapter',
    HERE/'adapt_wlan_address_notifier_x652.py')
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', type=Path, required=True)
source = parser.parse_args().source
cc = os.environ.get('HOSTCC') or shutil.which('gcc')
with tempfile.TemporaryDirectory(prefix='x652-ipnotify-') as tmp:
    root = Path(tmp)
    path = root/a.REL
    path.parent.mkdir(parents=True)
    path.write_text((source/a.REL).read_text())
    a.adapt(root)
    text = path.read_text()
    a.adapt(root)
    assert path.read_text() == text
    begin = text.index(a.MARKER)
    end = text.index('\n#if CFG_ENABLE_EARLY_SUSPEND', begin)
    code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#define CFG_ENABLE_NET_DEV_NOTIFY 1
#define DEFINE_MUTEX(name) int name
#define DBGLOG(a,b,...) do { if (0) printf(__VA_ARGS__); } while(0)
static int held, linked, register_calls, unregister_calls, failure;
static int inetaddr_notifier;
static void mutex_lock(int *lock) { (void)lock; assert(!held); held=1; }
static void mutex_unlock(int *lock) { (void)lock; assert(held); held=0; }
static int register_inetaddr_notifier(int *nb)
{ assert(held && nb==&inetaddr_notifier && !linked); register_calls++;
  if(failure) return -5; linked=1; return 0; }
static int unregister_inetaddr_notifier(int *nb)
{ assert(held && nb==&inetaddr_notifier && linked); unregister_calls++;
  if(failure) return -5; linked=0; return 0; }
'''+text[begin:end]+r'''
int main(void)
{
    int i;
    wlanUnregisterInetAddrNotifier();
    assert(!unregister_calls && !linked);
    for(i=0;i<25;i++) {
        wlanRegisterInetAddrNotifier(); wlanRegisterInetAddrNotifier();
        assert(linked && x652_address_notifier_registered);
        wlanUnregisterInetAddrNotifier(); wlanUnregisterInetAddrNotifier();
        assert(!linked && !x652_address_notifier_registered);
    }
    assert(register_calls==25 && unregister_calls==25);
    failure=1; wlanRegisterInetAddrNotifier();
    assert(!linked && !x652_address_notifier_registered);
    failure=0; wlanRegisterInetAddrNotifier(); assert(linked);
    failure=1; wlanUnregisterInetAddrNotifier(); assert(linked);
    wlanRegisterInetAddrNotifier(); /* retained ownership prevents duplicate */
    failure=0; wlanUnregisterInetAddrNotifier(); assert(!linked);
    return 0;
}
'''
    file = root/'test.c'
    exe = root/('test.exe' if os.name == 'nt' else 'test')
    file.write_text(code)
    subprocess.run([cc, '-Wall', '-Wextra', '-Werror', '-Wno-misleading-indentation',
                    str(file), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print('PASS: 25 repeated address-notifier cycles; registration/unregister failure retry; idempotent')
