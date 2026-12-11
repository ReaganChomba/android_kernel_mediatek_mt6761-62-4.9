#!/usr/bin/env python3
"""Compile actual adapted WLAN callbacks and inject lifecycle/lock states."""
import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('notifier_adapter',HERE/'adapt_wlan_notifier_x652.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
C=r'''
#include <assert.h>
#include <stdint.h>
#define FALSE 0
#define TRUE 1
#define FB_EVENT_BLANK 9
#define FB_BLANK_UNBLANK 0
#define FB_BLANK_POWERDOWN 4
#define PM_SUSPEND_PREPARE 1
#define PM_HIBERNATION_PREPARE 2
#define PM_POST_SUSPEND 3
#define PM_POST_HIBERNATION 4
#define NOTIFY_STOP 0x8001
#define NOTIFY_DONE 0
struct notifier_block {int unused;};
struct fb_event {void *data;};
struct GLUE_INFO {void *prAdapter;unsigned int u4ReadyFlag;int fgIsInSuspendMode;};
static void *wlan_notifier_priv_data;
static int wlan_fb_power_down,wlan_perf_monitor_force_enable;
static int locked,halted,unlock_count,enable_count,disable_count,suspend_count;
static int kalHaltTryLock(void){return locked;}
static int kalIsHalted(void){return halted;}
static void kalHaltUnlock(void){unlock_count++;}
static void kalPerMonEnable(struct GLUE_INFO *g){assert(g&&g->prAdapter&&g->u4ReadyFlag);enable_count++;}
static void kalPerMonDisable(struct GLUE_INFO *g){assert(g&&g->prAdapter&&g->u4ReadyFlag);disable_count++;}
static void wlanSetSuspendMode(struct GLUE_INFO *g,int v){assert(g&&g->prAdapter&&g->u4ReadyFlag);(void)v;suspend_count++;}
static void p2pSetSuspendMode(struct GLUE_INFO *g,int v){assert(g&&g->prAdapter&&g->u4ReadyFlag);(void)v;suspend_count++;}
'''
MAIN=r'''
int main(void){
    int have,ready,adapter,lock,halt,event,count=0;
    for(have=0;have<2;have++)for(ready=0;ready<2;ready++)for(adapter=0;adapter<2;adapter++)
    for(lock=0;lock<2;lock++)for(halt=0;halt<2;halt++)for(event=0;event<3;event++){
        struct GLUE_INFO g={adapter?(void *)1:0,(unsigned)ready,0};
        int blank=event==0?FB_BLANK_UNBLANK:event==1?FB_BLANK_POWERDOWN:7;
        struct fb_event fb={&blank};
        int active=have&&ready&&adapter&&!lock&&!halt;
        wlan_notifier_priv_data=have?&g:0;locked=lock;halted=halt;
        enable_count=disable_count=unlock_count=suspend_count=0;wlan_perf_monitor_force_enable=0;
        wlan_fb_notifier_callback(0,FB_EVENT_BLANK,&fb);
        assert(enable_count==(active&&event==0));assert(disable_count==(active&&event==1));
        assert(unlock_count==(have&&!lock));
        wlan_pm_notifier_callback(0,PM_SUSPEND_PREPARE,0);
        assert(suspend_count==(active?2:0));
        wlan_pm_notifier_callback(0,PM_POST_SUSPEND,0);
        assert(suspend_count==(active?4:0));
        assert(!g.fgIsInSuspendMode);count++;
    }
    {struct GLUE_INFO g={(void *)1,1,0};int blank=FB_BLANK_POWERDOWN;struct fb_event fb={&blank};
    wlan_notifier_priv_data=&g;locked=halted=0;unlock_count=enable_count=disable_count=0;
    wlan_fb_notifier_callback(0,FB_EVENT_BLANK,0);
    fb.data=0;wlan_fb_notifier_callback(0,FB_EVENT_BLANK,&fb);
    assert(unlock_count==0);fb.data=&blank;wlan_perf_monitor_force_enable=1;
    wlan_fb_notifier_callback(0,FB_EVENT_BLANK,&fb);
    assert(disable_count==0&&unlock_count==1&&wlan_fb_power_down==1);}
    assert(count==96);return 0;
}
'''
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True)
    source=p.parse_args().source
    cc=os.environ.get('HOSTCC') or shutil.which('gcc')
    if not cc and os.name=='nt':cc='C:/w64devkit/bin/gcc.exe'
    with tempfile.TemporaryDirectory(prefix='x652-wlan-notifier-') as directory:
        root=Path(directory);file=root/'wlan/core/gen4m/os/linux/gl_kal.c'
        file.parent.mkdir(parents=True);shutil.copyfile(source/'wlan/core/gen4m/os/linux/gl_kal.c',file)
        a.adapt(root);text=file.read_text()
        start=text.index('static int wlan_fb_notifier_callback(',text.index('inline int32_t kalPerMonDisable'))
        end=text.index('\nint32_t kalNotifierReg(',start)
        test=root/'test.c';exe=root/('test.exe' if os.name=='nt' else 'test')
        test.write_text(C+text[start:end]+MAIN)
        subprocess.run([cc,'-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',str(test),'-o',str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
    print('PASS: 96 compiled FB/PM lifecycle cases, malformed payloads and forced monitor handling')
if __name__=='__main__':main()
