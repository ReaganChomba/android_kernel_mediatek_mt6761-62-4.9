#!/usr/bin/env python3
"""Exercise the actual adapted GPS MPU function and check transport retention."""
import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('radio_adapter',HERE/'adapt_radio_x652.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True);source=p.parse_args().source
    cc=os.environ.get('HOSTCC') or shutil.which('gcc')
    if not cc and os.name=='nt':cc='C:/w64devkit/bin/gcc.exe'
    with tempfile.TemporaryDirectory(prefix='x652-radio-') as directory:
        root=Path(directory)
        for relative in ('gps/gps_emi.c','bt/mt66xx/legacy/stp_chrdev_bt.c'):
            out=root/relative;out.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source/relative,out)
        a.adapt(root)
        gps=(root/'gps/gps_emi.c').read_text();bt=(root/'bt/mt66xx/legacy/stp_chrdev_bt.c').read_text()
        begin=gps.index('INT32 gps_emi_mpu_set_region_protection(INT32 region)')
        end=gps.index('\n}',begin)+2
        function=gps[begin:end]
        assert 'emi_mpu_set_protection(' not in function
        assert 'mtk_wcn_consys_gps_emi_init' in gps and 'ioremap_nocache(' in gps
        assert '#define EMI_MPU_PROTECTION_IS_READY  1' in gps
        assert '\tcase 0x4001b000:' in bt and '\tcase COMBO_IOCTL_FW_ASSERT:' in bt
        original=(source/'gps/gps_emi.c').read_text()
        assert gps[end:]==original[original.index('\n}',original.index('INT32 gps_emi_mpu_set_region_protection(INT32 region)'))+2:]
        file=root/'test.c';exe=root/('test.exe' if os.name=='nt' else 'test')
        file.write_text('#include <assert.h>\n#define INT32 int\n'+function+
            '\nint main(void){int i;for(i=-1;i<=32;i++)assert(gps_emi_mpu_set_region_protection(i)==0);return 0;}\n')
        subprocess.run([cc,'-std=gnu11','-Wall','-Wextra','-Werror',str(file),'-o',str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
        once=(gps,bt);a.adapt(root)
        assert once==((root/'gps/gps_emi.c').read_text(),(root/'bt/mt66xx/legacy/stp_chrdev_bt.c').read_text())
    print('PASS: 34 compiled GPS MPU calls; mapping unchanged; stock BT alias; idempotent adaptation')

if __name__=='__main__':main()
