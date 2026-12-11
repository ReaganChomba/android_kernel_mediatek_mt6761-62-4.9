#!/usr/bin/env python3
"""Compile actual SSPM start/stop paths against stock-derived packet fixtures."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/'drivers/misc/mediatek/met_drv/x652/common'

def function(text,name):
    start=text.index('void '+name+'(void)\n{')
    cursor=text.index('{',start)+1;depth=1
    while depth:
        if text[cursor]=='{':depth+=1
        if text[cursor]=='}':depth-=1
        cursor+=1
    return text[start:cursor]

C=r'''
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
typedef uintptr_t dma_addr_t;
static dma_addr_t ondiemet_sspm_log_phy_addr;
static void *ondiemet_sspm_log_virt_addr;
static uint32_t ondiemet_sspm_log_size;
static int sspm_log_mode, sspm_run_mode, met_sspm_log_discard;
static int sspm_buf_available;
static uint32_t ondiemet_module[1];
#define ONDIEMET_SSPM 0
#define IPI_ID_MET 0
#define IPI_OPT_WAIT 0
#define FUNC_BIT_SHIFT 18
#define MET_MAIN_ID 0x06000000
#define MET_BUFFER_INFO (6 << FUNC_BIT_SHIFT)
#define MET_OP (1 << FUNC_BIT_SHIFT)
#define MET_OP_START 1
#define MET_OP_STOP 2
static const char *platform;
static unsigned int packets[2][4], packets_count, clears;
static const char *met_get_platform_name(void) {return platform;}
static int kstrtouint(const char *s,unsigned int base,unsigned int *out)
{char *end;unsigned long value=strtoul(s,&end,base);if(!*s||*end)return -22;*out=value;return 0;}
static void memset_io(void *p,int value,unsigned int size)
{assert(p==ondiemet_sspm_log_virt_addr&&value==0&&size==ondiemet_sspm_log_size);clears++;}
static int sspm_ipi_send_sync(int id,int options,void *buffer,int slots,void *reply,int reply_slots)
{assert(id==0&&options==0&&slots==0&&reply&&reply_slots==1&&packets_count<2);
memcpy(packets[packets_count++],buffer,16);return 0;}
'''
MAIN=r'''
int main(void)
{
    int have,mode,which;
    const char *names[]={"MT6765","MTxxxx",NULL};
    for(have=0;have<2;have++)for(mode=0;mode<4;mode++)for(which=0;which<3;which++){
        ondiemet_sspm_log_virt_addr=have?(void *)(uintptr_t)0x12340000:NULL;
        ondiemet_sspm_log_phy_addr=0x4e000000;ondiemet_sspm_log_size=0x400000;
        ondiemet_module[0]=0x81;sspm_log_mode=mode;sspm_run_mode=mode&1;
        platform=names[which];packets_count=clears=0;met_sspm_log_discard=45;
        sspm_start();
        assert(met_sspm_log_discard==-1&&packets_count==(have?2U:0U)&&clears==(unsigned)have);
        if(have){
            assert(packets[0][0]==0x06180000&&packets[0][1]==0x4e000000);
            assert(packets[0][2]==(which==0?6765U:0U)&&packets[0][3]==0);
            assert(packets[1][0]==0x06040001&&packets[1][1]==0x81);
            assert(packets[1][2]==(unsigned)mode&&packets[1][3]==(unsigned)(mode&1));
        }
        packets_count=0;sspm_buf_available=have;sspm_stop();
        assert(packets_count==(unsigned)have);
        if(have)assert(packets[0][0]==0x06040002&&packets[0][1]==0&&packets[0][2]==0&&packets[0][3]==0);
    }
    return 0;
}
'''

def main():
    text=(SOURCE/'sspm/ondiemet_sspm.c').read_text()
    # Compare all19 native interface fields, including order and prototypes.
    native=(ROOT/'drivers/misc/mediatek/met_drv/met_api.c').read_text()
    def table(s):return re.sub(r'\s+','',re.search(r'struct met_api_tbl\s*\{.*?\};',s,re.S)[0])
    assert table(native)==table((SOURCE/'met_api_tbl.h').read_text())
    header=(SOURCE/'sspm/ondiemet_sspm.h').read_text()
    assert re.search(r'#define MET_MAIN_ID\s+0x06000000',header)
    assert '#define IPI_ID_MET IPI_ID_PLATFORM' in header
    cc=os.environ.get('HOSTCC') or shutil.which('gcc')
    if not cc and os.name=='nt':cc='C:/w64devkit/bin/gcc.exe'
    with tempfile.TemporaryDirectory(prefix='x652-met-') as tmp:
        path=Path(tmp)/'test.c';exe=Path(tmp)/('test.exe' if os.name=='nt' else 'test')
        path.write_text(C+function(text,'sspm_start')+function(text,'sspm_stop')+MAIN)
        subprocess.run([cc,'-std=gnu11','-Wall','-Wextra','-Werror',
            '-Wno-unused-but-set-variable',str(path),'-o',str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
    print('PASS: 19 native MET slots and 48 compiled SSPM start/stop scenarios; no firmware executed')

if __name__=='__main__':main()
