#!/usr/bin/env python3
"""Compile actual reference calibration flow and exercise X652's absent capability.

Provider mocks test control flow, not hardware/struct ABI. RF command/event bytes
are checked against the relocation-backed stock fixture documented in
Documentation/x652-stock-calibration.md.
"""
import argparse
import importlib.util
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('adapter', HERE/'adapt_consys_x652.py')
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)

C_TEST = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef void VOID;
typedef int INT32;
typedef uint8_t UINT8;
typedef uint16_t UINT16;
typedef uint32_t UINT32;
typedef UINT8 *PUINT8;
#define CFG_CALIBRATION_BACKUP_RESTORE 1
#define WMT_INFO_FUNC(...) ((void)0)
#define WMT_ERR_FUNC(...) ((void)0)
#define osal_array_size(a) (sizeof(a)/sizeof((a)[0]))
@INIT_MACRO@
@INIT_STRUCT@
@RF_CMD@
@RF_EVT@
@RF_TABLE@

/* Behavioral stand-in only: no target ops layout/offset is asserted here. */
static struct mock_ops {
    INT32 (*consys_ic_calibration_backup_restore)(VOID);
} ops;
static struct mock_ops *wmt_consys_ic_ops = &ops;
@SUPPORT_FUNCTION@

static PUINT8 gBTCalResult, gWiFiCalResult;
static UINT16 gBTCalResultSize;
static UINT32 gWiFiCalSize, gWiFiCalAddrOffset;
static int assert_flow, rf_result, rf_calls, restore_calls, backup_calls, freed;
static int mtk_wcn_stp_assert_flow_get(void) { return assert_flow; }
static int mtk_wcn_soc_calibration_restore(void) { restore_calls++; return 0; }
static int mtk_wcn_soc_calibration_backup(void) { backup_calls++; return 0; }
static void osal_free(void *p) { assert(p); freed++; }
static int reference_support(void) { return 1; }
static int wmt_core_init_script(struct init_script *table, unsigned int count)
{
    const UINT8 cmd[] = { 1, 0x14, 1, 0, 1 };
    const UINT8 evt[] = { 2, 0x14, 2, 0, 0, 1 };
    assert(table == calibration_table && count == 1);
    assert(table[0].cmdSz == sizeof(cmd) && table[0].evtSz == sizeof(evt));
    assert(memcmp(table[0].cmd, cmd, sizeof(cmd)) == 0);
    assert(memcmp(table[0].evt, evt, sizeof(evt)) == 0);
    rf_calls++;
    return rf_result;
}
@CALIBRATION_FUNCTION@
int main(void)
{
    UINT8 bt[4], wifi[4];
    int flow, stale, fail, cases = 0;
    for (flow = 0; flow < 2; flow++) {
        for (stale = 0; stale < 2; stale++) {
            for (fail = 0; fail < 2; fail++) {
                ops.consys_ic_calibration_backup_restore = NULL;
                assert_flow = flow;
                rf_result = fail ? -5 : 0;
                rf_calls = restore_calls = backup_calls = freed = 0;
                gBTCalResult = stale ? bt : NULL;
                gWiFiCalResult = stale ? wifi : NULL;
                gBTCalResultSize = gWiFiCalSize = stale ? 4 : 0;
                gWiFiCalAddrOffset = stale ? 256 : 0;
                assert(mtk_consys_is_calibration_backup_restore_support() == 0);
                assert(mtk_wcn_soc_do_calibration() == (fail ? -1 : 0));
                assert(rf_calls == 1 && backup_calls == 0 && restore_calls == 0);
                if (fail) {
                    assert(gBTCalResult == NULL && gWiFiCalResult == NULL);
                    assert(gBTCalResultSize == 0 && gWiFiCalSize == 0 && gWiFiCalAddrOffset == 0);
                    assert(freed == (stale ? 2 : 0));
                } else {
                    assert(freed == 0);
                }
                cases++;
            }
        }
    }
    /* Positive controls show the undesired reference capability really selects
     * the backup/restore branches. Merely preserving RF success is insufficient.
     */
    ops.consys_ic_calibration_backup_restore = reference_support;
    rf_result = assert_flow = 0;
    rf_calls = backup_calls = restore_calls = 0;
    assert(mtk_wcn_soc_do_calibration() == 0);
    assert(rf_calls == 1 && backup_calls == 1 && restore_calls == 0);
    cases++;
    assert_flow = 1;
    rf_calls = backup_calls = restore_calls = 0;
    assert(mtk_wcn_soc_do_calibration() == 0);
    assert(rf_calls == 0 && backup_calls == 0 && restore_calls == 1);
    cases++;
    printf("PASS: %d compiled calibration scenarios; stock RF bytes retained\n", cases);
    return 0;
}
'''


def extract_definition(text, name):
    match = re.search(r'^(?:static )?INT32 '+re.escape(name)+r'\([^;]*?\)\n\{', text, re.M)
    if match is None:
        raise ValueError('Missing definition: '+name)
    depth, end = 1, match.end()
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[match.start():end]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--cc', default='gcc')
    args = parser.parse_args()
    base = args.source/'common/common_main'
    core = (base/'core/wmt_ic_soc.c').read_text()
    header = (base/'core/include/wmt_core.h').read_text()
    hardware = (base/'platform/mtk_wcn_consys_hw.c').read_text()
    require = lambda pattern, text: re.search(pattern, text, re.M | re.S).group()
    replacements = {
        '@INIT_MACRO@': re.search(r'^#define INIT_CMD[^\n]+', header, re.M).group(),
        '@INIT_STRUCT@': require(r'struct init_script \{.*?\n\};', header),
        '@RF_CMD@': require(r'static UINT8 WMT_CORE_START_RF_CALIBRATION_CMD\[\] = \{.*?\};', core),
        '@RF_EVT@': require(r'static UINT8 WMT_CORE_START_RF_CALIBRATION_EVT\[\] = \{.*?\};', core),
        '@RF_TABLE@': require(r'static struct init_script calibration_table\[\] = \{.*?\n\};', core),
        '@SUPPORT_FUNCTION@': extract_definition(hardware, 'mtk_consys_is_calibration_backup_restore_support'),
        '@CALIBRATION_FUNCTION@': extract_definition(core, 'mtk_wcn_soc_do_calibration'),
    }
    code = C_TEST
    for key, value in replacements.items():
        code = code.replace(key, value)
    with tempfile.TemporaryDirectory(prefix='x652-calibration-') as directory:
        tmp = Path(directory)
        source, output = tmp/'test.c', tmp/'test.exe'
        source.write_text(code)
        # The kernel also suppresses pointer-sign for legacy string literals in
        # struct init_script. Do not alter its recovered declaration for tests.
        subprocess.run([args.cc, '-std=gnu89', '-Wall', '-Wextra', '-Werror',
                        '-Wno-pointer-sign', str(source), '-o', str(output)], check=True)
        subprocess.run([str(output)], check=True)


if __name__ == '__main__':
    main()
