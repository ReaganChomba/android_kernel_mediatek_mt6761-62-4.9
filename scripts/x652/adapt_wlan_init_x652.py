#!/usr/bin/env python3
"""Bound late-WMT registration failures and restore WLAN diagnostics.

These are explicit compatibility/safety changes, not recovered stock source.
"""
import argparse
from pathlib import Path


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Unexpected source fragment: ' + old[:90])
    return text.replace(old, new)


def adapt(root):
    wlan = root/'wlan/core/gen4m'
    path = wlan/'os/linux/gl_rst.c'
    text = path.read_text()
    text = replace(text, 'static struct RESET_STRUCT wifi_rst;',
                   '''static struct RESET_STRUCT wifi_rst;
/* WMT may synchronously probe while glRegisterBus is still initializing. */
static bool g_fgX652ResetReady;''')
    # Append readiness only at the actual end of glResetInit, after all work
    # initialization and context publication. Keep stock's bus/reset order.
    begin = text.index('void glResetInit(struct GLUE_INFO *prGlueInfo)\n{')
    end = text.index('\n}\n', begin)
    text = text[:end] + '\n\tsmp_store_release(&g_fgX652ResetReady, true);' + text[end:]
    text = replace(text, 'void glResetUninit(void)\n{',
                   'void glResetUninit(void)\n{\n\tsmp_store_release(&g_fgX652ResetReady, false);')
    text = replace(text, '\tdump_stack();\n\tif (kalIsResetting())', '''	/* Do not queue an uninitialized work item on initial probe failure. */
	if (!smp_load_acquire(&g_fgX652ResetReady)) {
		DBGLOG(INIT, ERROR, "Reset requested before reset initialization; probe must fail\\n");
		return FALSE;
	}
	dump_stack();
	if (kalIsResetting())''')
    path.write_text(text)

    path = wlan/'os/linux/hif/axi/axi.c'
    text = path.read_text()
    text = replace(text, '\tmtk_wcn_wmt_wlan_reg(&rWmtCb);', '''	ret = mtk_wcn_wmt_wlan_reg(&rWmtCb);
	if (ret) {
		/* WMT installs callbacks before its optional immediate probe. */
		mtk_wcn_wmt_wlan_unreg();
		goto exit;
	}''')
    path.write_text(text)

    path = wlan/'os/linux/include/gl_kal.h'
    text = path.read_text()
    text = replace(text, '#define kalPrint(_Fmt...)               no_printk(WLAN_TAG _Fmt)',
                   '#define kalPrint(_Fmt...)               printk(KERN_INFO WLAN_TAG _Fmt)')
    text = replace(text, '#define kalPrintLimited(_Fmt...)        no_printk(WLAN_TAG _Fmt)',
                   '#define kalPrintLimited(_Fmt...)        printk_ratelimited(KERN_INFO WLAN_TAG _Fmt)')
    path.write_text(text)
    path = wlan/'include/debug.h'
    text = path.read_text()
    start=text.index('#if DBG_DISABLE_ALL_LOG\n#define DBGLOG(')
    end=text.index('#define DISP_STRING',start)
    macros=['/* X652 text diagnostics; raw memory/firmware dumps stay disabled. */']
    for name, printer in (('DBGLOG', 'kalPrint'), ('DBGLOG_LIMITED', 'kalPrintLimited')):
        new = '#define ' + name + '''(_Mod, _Clz, _Fmt, ...) do { \\
\tif (aucDebugModule[DBG_##_Mod##_IDX] & DBG_CLASS_##_Clz) \\
\t\t''' + printer + '''("%s [" #_Mod " " #_Clz "] " _Fmt, \\
\t\t\t __func__, ##__VA_ARGS__); \\
} while (0)'''
        macros.append(new)
    macros.extend(('#define DBGFWLOG(_Mod, _Clz, _Fmt, ...) ((void)0)',
                   '#define TOOL_PRINTLOG(_Mod, _Clz, _Fmt, ...) ((void)0)',
                   '#define DBGLOG_MEM8(_Mod, _Clz, _Adr, _Len) ((void)0)',
                   '#define DBGLOG_MEM32(_Mod, _Clz, _Adr, _Len) ((void)0)'))
    text=text[:start]+'\n'.join(macros)+'\n'+text[end:]
    path.write_text(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    args = parser.parse_args()
    adapt(args.source)


if __name__ == '__main__':
    main()
