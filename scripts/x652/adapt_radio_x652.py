#!/usr/bin/env python3
"""Apply bounded stock X652 radio ABI corrections to the pinned reference."""
import argparse
from pathlib import Path

def adapt(root):
    path=root/'gps/gps_emi.c'
    text=path.read_text()
    marker='INT32 gps_emi_mpu_set_region_protection(INT32 region)'
    start=text.index(marker)
    body=text.index('{',start);end=body+1;depth=1
    while depth:
        if text[end]=='{':depth+=1
        if text[end]=='}':depth-=1
        end+=1
    replacement='''{
	/* Stock gps_drv.ko .text+0x1704 is mov w0,wzr; ret.
	 * EMI protection belongs to the existing platform owner. In particular
	 * do not overwrite WLAN's locked region29 with a reference GPS window.
	 * Keep EMI mapping and the IOCTL_EMI_MEMORY_INIT protocol unchanged.
	 */
	(void)region;
	return 0;
}'''
    if text[body:end]==replacement:return
    assert 'emi_mpu_set_protection(&region_info);' in text[body:end]
    path.write_text(text[:body]+replacement+text[end:])
    path=root/'bt/mt66xx/legacy/stp_chrdev_bt.c'
    text=path.read_text()
    old='\tcase COMBO_IOCTL_FW_ASSERT:'
    new='\tcase 0x4001b000: /* stock legacy one-byte assert encoding */\n'+old
    assert text.count(old)==1
    if new not in text:text=text.replace(old,new)
    path.write_text(text)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    adapt(parser.parse_args().source)
