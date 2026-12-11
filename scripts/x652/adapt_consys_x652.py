#!/usr/bin/env python3
"""Adapt pinned MT6765 mappings and calibration capability to stock X652.

This closes the reproduced reset-diagnostic NULL access, not radio acceptance.
See Documentation/x652-consys-reset-resource-fix.md for stock binary evidence.
"""
import argparse
from pathlib import Path
import re


MAPPINGS = (
    ('mcu_base', 'MCU_BASE_INDEX'),
    ('ap_rgu_base', 'TOP_RGU_BASE_INDEX'),
    ('topckgen_base', 'INFRACFG_AO_BASE_INDEX'),
    ('spm_base', 'SPM_BASE_INDEX'),
    ('mcu_top_misc_off_base', 'MCU_TOP_MISC_OFF_BASE_INDEX'),
    ('mcu_conn_hif_on_base', 'MCU_CONN_HIF_ON_BASE_INDEX'),
    ('mcu_cfg_on_base', 'MCU_CFG_ON_BASE_INDEX'),
    ('mcu_cirq_base', 'MCU_CIRQ_BASE_INDEX'),
    ('mcu_top_misc_on_base', 'MCU_TOP_MISC_ON_BASE_INDEX'),
    ('mcu_conn_hif_pdma_base', 'MCU_CONN_HIF_PDMA_BASE_INDEX'),
)


def function_span(text, name):
    pattern = r'^static (?:INT32|VOID) ' + re.escape(name) + r'\([^;]*?\)\n\{'
    matches = list(re.finditer(pattern, text, re.M))
    if len(matches) != 1:
        raise ValueError('Expected exactly one definition: ' + name)
    start = matches[0].start()
    depth = 1
    end = matches[0].end()
    while depth:
        if text[end] == '{':
            depth += 1
        elif text[end] == '}':
            depth -= 1
        end += 1
    return start, end


def mapping_implementation():
    entries = '\n'.join('\t\t{ &conn_reg.%s, %s },' % pair for pair in MAPPINGS)
    return '''/* X652 owns DT resources 0..9. Managed actions preserve of_iomap's
 * mapping semantics and clear cached pointers on probe failure or detach.
 */
static void x652_consys_release_reg(void *data)
{
\tSIZE_T *base = data;

\tif (*base) {
\t\tiounmap((void __iomem *)*base);
\t\t*base = 0;
\t}
}

static INT32 consys_read_reg_from_dts(struct platform_device *pdev)
{
\tstruct device_node *node = pdev->dev.of_node;
\tstruct {
\t\tSIZE_T *base;
\t\tunsigned int index;
\t} resources[] = {
''' + entries + '''
\t};
\tunsigned int i;
\tint ret;

\tif (!node)
\t\treturn -ENODEV;

\tfor (i = 0; i < ARRAY_SIZE(resources); i++) {
\t\t*resources[i].base = (SIZE_T)of_iomap(node, resources[i].index);
\t\tif (!*resources[i].base) {
\t\t\tdev_err(&pdev->dev, "X652 CONSYS resource %u unavailable\\n",
\t\t\t\tresources[i].index);
\t\t\treturn -ENXIO;
\t\t}
\t\tret = devm_add_action_or_reset(&pdev->dev,
\t\t\t\tx652_consys_release_reg, resources[i].base);
\t\tif (ret)
\t\t\treturn ret;
\t}
\treturn 0;
}'''


def adapt(source):
    path = source / 'common/common_main/platform/mt6765.c'
    text = path.read_text()
    # Validate the pinned source assumptions before making any change.
    start, end = function_span(text, 'consys_read_reg_from_dts')
    actual = re.findall(r'conn_reg\.(\w+) = \(SIZE_T\) of_iomap\(node, (\w+)\);',
                        text[start:end])
    expected = list(MAPPINGS) + [('infracfg_reg_base', 'INFRACFG_REG_BASE_INDEX')]
    if actual != expected:
        raise ValueError('Unexpected reference resource mapping: ' + repr(actual))
    for fragment in ('static VOID consys_infra_reg_dump(VOID);\n',
                     '\t.consys_ic_infra_reg_dump = consys_infra_reg_dump,\n'):
        if text.count(fragment) != 1:
            raise ValueError('Unexpected reference diagnostic declaration/registration')
        text = text.replace(fragment, '')
    start, end = function_span(text, 'consys_infra_reg_dump')
    text = text[:start] + text[end:]
    start, end = function_span(text, 'consys_read_reg_from_dts')
    text = text[:start] + mapping_implementation() + text[end:]
    if 'INFRACFG_REG_BASE_INDEX' in text or 'consys_infra_reg_dump' in text:
        raise ValueError('Unsupported MT6765 diagnostic resource remains')
    # Stock performs the normal RF calibration script, without the newer
    # firmware backup/restore protocol. The shared framework already returns
    # unsupported for a missing optional callback; retain that native boundary.
    for fragment in (
            'static INT32 consys_calibration_backup_restore_support(VOID);\n',
            '\t.consys_ic_calibration_backup_restore = consys_calibration_backup_restore_support,\n'):
        if text.count(fragment) != 1:
            raise ValueError('Unexpected reference calibration capability declaration/registration')
        text = text.replace(fragment, '')
    start, end = function_span(text, 'consys_calibration_backup_restore_support')
    body = text[start:end].split('{', 1)[1].rsplit('}', 1)[0]
    if re.sub(r'\s+', '', body) != 'return1;':
        raise ValueError('Unexpected reference calibration capability implementation')
    text = text[:start] + text[end:]
    if 'consys_calibration_backup_restore_support' in text:
        raise ValueError('Unsupported X652 calibration capability remains')
    # The reference erases even errors. Stock gWmtDbgLvl/wmtPlatLogLvl both
    # initialize to 2 (INFO). Restore status/error visibility at those levels;
    # packet/debug/trace macros remain disabled.
    headers = {}
    for filename in ('wmt_exp.h', 'wmt_plat.h'):
        header_path = source / 'common/common_main/include' / filename
        header = header_path.read_text()
        if filename == 'wmt_exp.h':
            for label, severity in (('INFO', 'info'), ('WARN', 'warn'), ('ERR', 'err')):
                suffix = '%s(%d):' if label == 'ERR' else '%s:'
                arguments = '__func__, __LINE__, ##arg' if label == 'ERR' else '__func__, ##arg'
                fmt = 'DFT_TAG "[%s]%s" fmt, %s' % (label[0], suffix, arguments)
                old = '#define WMT_%s_FUNC(fmt, arg...) no_printk(%s)' % (label, fmt)
                new = ('#define WMT_%s_FUNC(fmt, arg...) \\\n'
                       '\tdo { if (gWmtDbgLvl >= WMT_LOG_%s) \\\n'
                       '\t\tpr_%s(%s); } while (0)') % (label, label, severity, fmt)
                if header.count(old) != 1:
                    raise ValueError('Unexpected reference WMT logging macro: ' + label)
                header = header.replace(old, new)
        else:
            old = '#define WMT_PLAT_pr_info(fmt, arg...) \\\n((void)0)'
            new = ('#define WMT_PLAT_pr_info(fmt, arg...) \\\n'
                   '\tdo { if (wmtPlatLogLvl >= WMT_PLAT_LOG_INFO) \\\n'
                   '\t\tpr_info(DFT_TAG "[I]%s:" fmt, __func__, ##arg); } while (0)')
            if header.count(old) != 1:
                raise ValueError('Unexpected reference WMT platform logging macro')
            header = header.replace(old, new)
        headers[header_path] = header
    path.write_text(text)
    for header_path, header in headers.items():
        header_path.write_text(header)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path,
                        help='Pinned reference drivers/misc/mediatek/connectivity directory')
    adapt(parser.parse_args().source)
