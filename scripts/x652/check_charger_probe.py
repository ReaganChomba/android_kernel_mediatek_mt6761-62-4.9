#!/usr/bin/env python3
"""Check the actual charger probe's pre-publication TCPC ownership.

Extract and compile the native block with minimal host fixtures. This verifies
pointer ownership and notifier registration, not native structure layout or
hardware behavior. --source permits checking an immutable earlier revision.
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile


def function(text, signature):
    begin = text.index(signature)
    end = text.index('{', begin) + 1
    depth = 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[begin:end]


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path,
                        default=root/'drivers/power/supply/mediatek/charger/mtk_charger.c')
    parser.add_argument('--output-dir', type=Path, default=root/'out/x652-probe-check')
    parser.add_argument('--cc', default='gcc')
    args = parser.parse_args()
    source = args.source.read_text()
    probe = function(source, 'static int mtk_charger_probe(')
    publication = probe.index('/* Publish only after successful initialization')
    before = probe[:publication]
    if re.search(r'\bpinfo\s*->', before):
        raise SystemExit('FAIL: probe dereferences global pinfo before X652 publication')
    assert before.index('ret = mtk_charger_parse_dt(') < before.index('if (ret) {')
    assert before.index('mutex_init(&info->charger_pd_lock)') < before.index('tcpc_dev_get_by_name(')
    begin = probe.index('\n\tinfo->tcpc = tcpc_dev_get_by_name(')
    end = probe.index('\n\tif (mtk_pe_init(', begin)
    block = probe[begin:end]
    harness = r'''
#include <assert.h>
#include <stddef.h>
#include <string.h>
struct tcpc_device { int unused; };
struct notifier_block {
 int (*notifier_call)(struct notifier_block *, unsigned long, void *);
};
struct charger_manager { struct tcpc_device *tcpc; struct notifier_block pd_nb; };
static struct charger_manager *pinfo, *expected;
static struct tcpc_device controller;
static int available, requested_result, lookups, registrations, diagnostics;
#define TCP_NOTIFY_TYPE_USB 4
#define chr_err(...) do { diagnostics++; } while (0)
static struct tcpc_device *tcpc_dev_get_by_name(const char *name) {
 assert(strcmp(name,"type_c_port0")==0); lookups++;
 return available ? &controller : NULL;
}
static int pd_tcp_notifier_call(struct notifier_block *nb,unsigned long event,void *data) {
 (void)event;(void)data;assert(nb==&expected->pd_nb);return 0;
}
static int register_tcp_dev_notifier(struct tcpc_device *device,
                                    struct notifier_block *nb,int mask) {
 assert(device==&controller);assert(nb==&expected->pd_nb);
 assert(nb->notifier_call==pd_tcp_notifier_call);assert(mask==TCP_NOTIFY_TYPE_USB);
 registrations++;return requested_result;
}
static int exercise(struct charger_manager *info) {
 int ret=7;
''' + block + r'''
 return ret;
}
int main(void) {
 struct charger_manager local;
 int mode, result;
 for(mode=0;mode<2;mode++) {
  for(result=0;result>=-5;result-=5) {
   memset(&local,0,sizeof(local));pinfo=NULL;expected=&local;
   available=mode;requested_result=result;lookups=registrations=diagnostics=0;
   assert(exercise(&local)==(mode?result:7));
   assert(pinfo==NULL);assert(lookups==1);
   assert(registrations==mode);assert(diagnostics==!mode);
   if(mode)assert(local.pd_nb.notifier_call(&local.pd_nb,0,NULL)==0);
  }
 }
 return 0;
}
'''
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='fixture-', dir=args.output_dir) as directory:
        file = Path(directory)/'probe.c'
        executable = Path(directory)/'probe.exe'
        file.write_text(harness)
        subprocess.run([args.cc,'-std=gnu89','-Wall','-Wextra','-Werror',
                        str(file),'-o',str(executable)], check=True)
        subprocess.run([str(executable)], check=True)
    print('PASS: no pre-publication global dereference; absent/present TCPC and registration failure use local manager')


if __name__ == '__main__':
    main()
