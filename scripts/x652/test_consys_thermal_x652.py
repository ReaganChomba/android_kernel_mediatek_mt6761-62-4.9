#!/usr/bin/env python3
"""Compile adapted registration and check native/OF ownership and failures."""
import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('thermal_adapter',
    HERE / 'adapt_consys_thermal_x652.py')
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)

HARNESS = r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define INT32 int
struct device { void *of_node; };
struct platform_device { struct device dev; };
struct thermal_zone_device { int unused; };
static int declared, registration_calls, error;
static int tz_wmt_thermal_ops;
static struct thermal_zone_device zone;
static void *of_find_property(void *node, const char *name, void *length)
{
    assert(!strcmp(name, "#thermal-sensor-cells") && !length);
    return node && declared ? &declared : NULL;
}
static struct thermal_zone_device *devm_thermal_zone_of_sensor_register(
    struct device *dev, int index, void *data, void *ops)
{
    assert(dev && dev->of_node && !index && !data && ops == &tz_wmt_thermal_ops);
    registration_calls++;
    return error ? (void *)(intptr_t)error : &zone;
}
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define WMT_PLAT_pr_info(...) do { if (0) printf(__VA_ARGS__); } while (0)
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    source = parser.parse_args().source
    cc = os.environ.get('HOSTCC') or shutil.which('gcc')
    if not cc and os.name == 'nt':
        cc = 'C:/w64devkit/bin/gcc.exe'
    with tempfile.TemporaryDirectory(prefix='x652-thermal-') as directory:
        root = Path(directory)
        out = root / a.RELATIVE
        out.parent.mkdir(parents=True)
        original = (source / a.RELATIVE).read_text()
        out.write_text(original)
        a.adapt(root)
        adapted = out.read_text()
        start = adapted.index('static INT32 wmt_thermal_register(')
        end = adapted.index('\n}', start) + 2
        assert adapted.replace(a.NEW, a.OLD, 1) == original
        function = adapted[start:end]
        test = root / 'test.c'
        executable = root / ('test.exe' if os.name == 'nt' else 'test')
        test.write_text(HARNESS + function + r'''
int main(void)
{
    struct platform_device dev = { { NULL } };
    assert(wmt_thermal_register(&dev) == 0 && registration_calls == 0);
    dev.dev.of_node = &dev;
    assert(wmt_thermal_register(&dev) == 0 && registration_calls == 0);
    declared = 1;
    assert(wmt_thermal_register(&dev) == 0 && registration_calls == 1);
    error = -19;
    assert(wmt_thermal_register(&dev) == -1 && registration_calls == 2);
    error = -517;
    assert(wmt_thermal_register(&dev) == -1 && registration_calls == 3);
    return 0;
}
''')
        subprocess.run([cc, '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                        str(test), '-o', str(executable)], check=True)
        subprocess.run([str(executable)], check=True)
        a.adapt(root)
        assert out.read_text() == adapted
    print('PASS: 5 compiled thermal ownership/error cases; unrelated source unchanged; idempotent')


if __name__ == '__main__':
    main()
