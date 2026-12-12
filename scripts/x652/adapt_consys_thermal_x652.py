#!/usr/bin/env python3
"""Retain native X652 WMT thermal ownership without a duplicate DT sensor.

Native mtk_ts_wmt.c registers mtktswmt through the CMB temperature callback.
The recovered board describes no CONSYS DT thermal provider. Preserve the
reference OF registration, including errors, only for an explicit DT provider.
"""
import argparse
from pathlib import Path

RELATIVE = 'common/common_main/platform/mtk_wcn_consys_hw.c'
OLD = '\t/* register thermal zone */\n'
NEW = '''\t/* X652 uses native mtktswmt unless DT declares an OF provider. */
\tif (!of_find_property(pdev->dev.of_node, "#thermal-sensor-cells", NULL))
\t\treturn 0;

\t/* register thermal zone */
'''


def adapt(root):
    path = root / RELATIVE
    text = path.read_text()
    start = text.index('static INT32 wmt_thermal_register(')
    end = text.index('\n}', start) + 2
    fragment = text[start:end]
    if NEW in fragment:
        assert fragment.count(NEW) == 1
        return
    assert fragment.count(OLD) == 1, 'WMT thermal registration source changed'
    fragment = fragment.replace(OLD, NEW)
    path.write_text(text[:start] + fragment + text[end:])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    adapt(parser.parse_args().source)
