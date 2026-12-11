#!/usr/bin/env python3
"""Compile generated reset initialization/trigger with WMT/work mocks."""
import argparse
import importlib.util
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('wlan_init',HERE/'adapt_wlan_init_x652.py')
a=importlib.util.module_from_spec(spec); spec.loader.exec_module(a)


def function(text,name):
    m=re.search(r'^(?:static )?(?:void|u_int8_t) '+name+r'\([^;]*?\)\n\{',text,re.M)
    assert m,name
    depth=1; end=m.end()
    while depth:
        if text[end]=='{': depth+=1
        if text[end]=='}': depth-=1
        end+=1
    return text[m.start():end]


C=r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#define CFG_CHIP_RESET_SUPPORT 1
#define CFG_WMT_RESET_API_SUPPORT 1
#define CFG_SUPPORT_CONNINFRA 0
#define CFG_ANDORID_CONNINFRA_COREDUMP_SUPPORT 0
#define TRUE 1
#define FALSE 0
#define WMTDRV_TYPE_WIFI 3
#define RST_BT_TRIGGER 4
#define MTK_CHIP_REV 0x6765
#define DEG_HIF_DEFAULT_DUMP 1
#define RST_FLAG_DO_CORE_DUMP 1
#define BITS(a,b) (((uint32_t)~0U << (a)) & ((uint32_t)~0U >> (31-(b))))
#define DBGLOG(mod,cls,fmt,...) printf(fmt,##__VA_ARGS__)
#define smp_store_release(p,v) (*(p)=(v))
#define smp_load_acquire(p) (*(p))
typedef uint8_t u_int8_t;
struct GLUE_INFO;
struct ADAPTER {
    struct { uint16_t u2FwOwnVersion, u2FwPeerVersion; } rVerInfo;
    uint32_t u4HifDbgFlag;
    struct GLUE_INFO *prGlueInfo;
};
struct GLUE_INFO { struct ADAPTER *prAdapter; } glue;
struct work_struct { void (*fn)(struct work_struct *); };
struct RESET_STRUCT {
    struct work_struct rst_trigger_work, rst_work;
    struct GLUE_INFO *prGlueInfo;
    uint32_t rst_trigger_flag;
};
static struct RESET_STRUCT wifi_rst;
static bool g_fgX652ResetReady;
static u_int8_t fgIsResetting;
static int eResetReason;
static int queues, dumps, registrations, unregisters;
static struct ADAPTER adapter;
#define INIT_WORK(p,f) ((p)->fn=(f))
static void mtk_wifi_trigger_reset(struct work_struct *work) { (void)work; }
static void mtk_wifi_reset(struct work_struct *work) { (void)work; }
static void glResetCallback(void) {}
static int mtk_wcn_wmt_msgcb_reg(int type,void (*fn)(void))
{ assert(type==WMTDRV_TYPE_WIFI && fn==glResetCallback); registrations++; return 0; }
static int mtk_wcn_wmt_msgcb_unreg(int type)
{ assert(type==WMTDRV_TYPE_WIFI); unregisters++; return 0; }
static u_int8_t kalIsResetting(void) { return fgIsResetting; }
static void dump_stack(void) { dumps++; }
static int glIsWmtCodeDump(void) { return 0; }
static uint8_t wlanGetEcoVersion(struct ADAPTER *p) { assert(p==&adapter); return 1; }
static void halPrintHifDbgInfo(struct ADAPTER *p) { assert(p==&adapter); }
static void schedule_work(struct work_struct *p)
{ assert(p==&wifi_rst.rst_trigger_work && p->fn==mtk_wifi_trigger_reset); queues++; }
@FUNCTIONS@
int main(void)
{
    static const uint8_t file[]="test";
    assert(!glResetTrigger(&adapter,1,file,1) && queues==0 && dumps==0);
    assert(!glResetTrigger(NULL,1,file,2) && queues==0 && dumps==0);
    glue.prAdapter=&adapter; adapter.prGlueInfo=&glue;
    glResetInit(&glue);
    assert(registrations==1 && g_fgX652ResetReady && wifi_rst.prGlueInfo==&glue);
    assert(wifi_rst.rst_work.fn==mtk_wifi_reset);
    assert(glResetTrigger(NULL,1,file,3) && queues==1 && dumps==1);
    assert(glResetTrigger(&adapter,1,file,4) && queues==1 && dumps==2);
    glResetUninit();
    assert(unregisters==1 && !g_fgX652ResetReady);
    assert(!glResetTrigger(NULL,1,file,5) && queues==1 && dumps==2);
    puts("PASS: early/null, initialized, duplicate and post-uninit reset states");
    return 0;
}
'''


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--cc',default='gcc')
    args=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='x652-wlan-init-') as tmp:
        tmp=Path(tmp); target=tmp/'source'
        for rel in ('wlan/core/gen4m/os/linux/gl_rst.c',
                    'wlan/core/gen4m/os/linux/hif/axi/axi.c',
                    'wlan/core/gen4m/os/linux/include/gl_kal.h',
                    'wlan/core/gen4m/include/debug.h'):
            dest=target/rel; dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(args.source/rel,dest)
        a.adapt(target)
        src=(target/'wlan/core/gen4m/os/linux/gl_rst.c').read_text()
        code=C.replace('@FUNCTIONS@','\n'.join(function(src,n) for n in
             ('glResetInit','glResetUninit','glResetTrigger')))
        (tmp/'test.c').write_text(code)
        subprocess.run([args.cc,'-std=gnu89','-Wall','-Wextra','-Werror',
                        str(tmp/'test.c'),'-o',str(tmp/'test.exe')],check=True)
        subprocess.run([str(tmp/'test.exe')],check=True)
        rst=(target/'wlan/core/gen4m/os/linux/gl_rst.c').read_text()
        assert rst.index('glResetInit(') < rst.index('smp_store_release(')
        axi=(target/'wlan/core/gen4m/os/linux/hif/axi/axi.c').read_text()
        assert 'ret = mtk_wcn_wmt_wlan_reg(&rWmtCb);' in axi
        assert 'mtk_wcn_wmt_wlan_unreg();\n\t\tgoto exit;' in axi
        debug=(target/'wlan/core/gen4m/include/debug.h').read_text()
        assert 'aucDebugModule[DBG_##_Mod##_IDX] & DBG_CLASS_##_Clz' in debug
        block=debug[debug.index('#define DBGLOG('):debug.index('#define DISP_STRING')]
        logtest=r'''
#include <assert.h>
#include <stdio.h>
#define DBG_DISABLE_ALL_LOG 1
#define DBG_INIT_IDX 0
#define DBG_CLASS_ERROR 1
#define DBG_CLASS_WARN 2
#define DBG_CLASS_TRACE 16
#define DBG_CLASS_INFO 32
static unsigned char aucDebugModule[1]={0x2f};
static int plain,limited;
#define kalPrint(...) (++plain)
#define kalPrintLimited(...) (++limited)
@MACROS@
int main(void) {
    DBGLOG(INIT,ERROR,"error %d",1);
    DBGLOG(INIT,INFO,"info");
    DBGLOG(INIT,TRACE,"trace stays off");
    DBGLOG_LIMITED(INIT,WARN,"limited");
    DBGLOG_MEM8(INIT,INFO,NULL,100);
    assert(plain==2 && limited==1);
    aucDebugModule[0]=0;
    DBGLOG(INIT,ERROR,"masked");
    DBGLOG_LIMITED(INIT,WARN,"masked");
    assert(plain==2 && limited==1);
    puts("PASS: text logging/class mask/rate-limit routing with raw logging disabled");
    return 0;
}
'''.replace('@MACROS@',block)
        (tmp/'logtest.c').write_text(logtest)
        subprocess.run([args.cc,'-std=gnu89','-Wall','-Wextra','-Werror',
                        str(tmp/'logtest.c'),'-o',str(tmp/'logtest.exe')],check=True)
        subprocess.run([str(tmp/'logtest.exe')],check=True)
        try: a.adapt(target)
        except ValueError: print('PASS: repeated init/log adaptation rejected')
        else: raise AssertionError('Accepted duplicate adaptation')


if __name__=='__main__': main()
