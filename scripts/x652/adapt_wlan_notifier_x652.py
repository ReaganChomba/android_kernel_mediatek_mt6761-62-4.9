#!/usr/bin/env python3
"""Gate reference WLAN notifiers on its existing adapter-ready lifecycle.

Pstore: FB_POWERDOWN -> inlined kalPerMonDisable -> NULL adapter+0xd6058.
The wiphy/GLUE_INFO exists before a successful probe. Display notification must
not touch its adapter until wlanProbe publishes u4ReadyFlag after timer init.
"""
import argparse
from pathlib import Path

def adapt(root):
    path=root/'wlan/core/gen4m/os/linux/gl_kal.c'
    text=path.read_text()
    start=text.index('static int wlan_fb_notifier_callback(struct notifier_block',text.index('inline int32_t kalPerMonDisable'))
    end=text.index('\nint32_t kalNotifierReg(',start)
    fragment=text[start:end]
    old='if ((event != FB_EVENT_BLANK) || !prGlueInfo)'
    new='if ((event != FB_EVENT_BLANK) || !prGlueInfo || !evdata || !evdata->data)'
    assert fragment.count(old)==1
    fragment=fragment.replace(old,new)
    old='\tif (kalIsHalted()) {\n'
    new='''	/* GLUE_INFO outlives its adapter across failed probe and WLAN off. */
	if (kalIsHalted() || !prGlueInfo->u4ReadyFlag ||
	    !prGlueInfo->prAdapter) {
'''
    assert fragment.count(old)==1
    fragment=fragment.replace(old,new)
    old='\tif (kalIsHalted() || !prGlueInfo)\n'
    new='''	if (kalIsHalted() || !prGlueInfo || !prGlueInfo->u4ReadyFlag ||
	    !prGlueInfo->prAdapter)
'''
    assert fragment.count(old)==1
    fragment=fragment.replace(old,new)
    path.write_text(text[:start]+fragment+text[end:])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    adapt(p.parse_args().source)
