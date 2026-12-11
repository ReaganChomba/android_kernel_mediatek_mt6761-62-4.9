#!/usr/bin/env python3
"""Exercise the generated C mapping callback with native-provider mocks.

This checks failure ownership, not hardware. Supply the pristine pinned source.
"""
import argparse
import importlib.util
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('adapter', HERE / 'adapt_consys_x652.py')
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)

C_TEST = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uintptr_t SIZE_T;
typedef int INT32;
#define __iomem
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define dev_err(...) ((void)0)
struct device_node { int present; } node;
struct device { struct device_node *of_node; };
struct platform_device { struct device dev; } pdev;
@STRUCT@
@ENUM@
static struct CONSYS_BASE_ADDRESS conn_reg;
static int fail_map, fail_action, map_count, action_count, free_count;
static unsigned int calls[16];
static void (*actions[16])(void *);
static void *action_data[16];
static void *of_iomap(struct device_node *n, unsigned int index)
{
    assert(n == &node);
    assert(map_count < 10);
    calls[map_count++] = index;
    return (int)index == fail_map ? NULL : (void *)(uintptr_t)(0x10000 + index * 0x1000);
}
static void iounmap(void *p)
{
    assert(p != NULL);
    free_count++;
}
static int devm_add_action_or_reset(struct device *dev, void (*fn)(void *), void *p)
{
    assert(dev == &pdev.dev);
    if (action_count == fail_action) {
        fn(p);
        return -ENOMEM;
    }
    actions[action_count] = fn;
    action_data[action_count++] = p;
    return 0;
}
@IMPLEMENTATION@
static void release_all(void)
{
    while (action_count) {
        --action_count;
        actions[action_count](action_data[action_count]);
    }
}
static void setup(void)
{
    memset(&conn_reg, 0, sizeof(conn_reg));
    fail_map = fail_action = -1;
    map_count = action_count = free_count = 0;
    pdev.dev.of_node = &node;
}
static void check_zero(void)
{
    const struct CONSYS_BASE_ADDRESS zero = { 0 };
    assert(memcmp(&zero, &conn_reg, sizeof(zero)) == 0);
}
int main(void)
{
    const unsigned int expected[] = { 0, 1, 2, 3, 5, 4, 6, 7, 8, 9 };
    unsigned int i;
    int cases = 0;

    setup();
    pdev.dev.of_node = NULL;
    assert(consys_read_reg_from_dts(&pdev) == -ENODEV);
    assert(map_count == 0 && action_count == 0);
    check_zero();
    cases++;

    setup();
    assert(consys_read_reg_from_dts(&pdev) == 0);
    assert(map_count == 10 && action_count == 10);
    assert(memcmp(calls, expected, sizeof(expected)) == 0);
    assert(conn_reg.mcu_base == 0x10000);
    assert(conn_reg.mcu_top_misc_off_base == 0x15000);
    assert(conn_reg.mcu_conn_hif_on_base == 0x14000);
    assert(conn_reg.mcu_conn_hif_pdma_base == 0x19000);
    assert(conn_reg.infracfg_reg_base == 0);
    release_all(); /* Driver core: later probe failure, or device detach. */
    assert(free_count == 10);
    check_zero();
    cases++;
    map_count = 0;
    assert(consys_read_reg_from_dts(&pdev) == 0); /* Reprobe after cleanup. */
    assert(action_count == 10);
    release_all();
    assert(free_count == 20);
    check_zero();
    cases++;

    for (i = 0; i < 10; i++) {
        setup();
        fail_map = expected[i];
        assert(consys_read_reg_from_dts(&pdev) == -ENXIO);
        assert(map_count == (int)i + 1 && action_count == (int)i);
        release_all();
        assert(free_count == (int)i);
        check_zero();
        cases++;

        setup();
        fail_action = i;
        assert(consys_read_reg_from_dts(&pdev) == -ENOMEM);
        assert(map_count == (int)i + 1 && action_count == (int)i);
        assert(free_count == 1); /* _or_reset immediately frees current mapping. */
        release_all();
        assert(free_count == (int)i + 1);
        check_zero();
        cases++;
    }
    printf("PASS: %d compiled-C resource lifecycle scenarios\n", cases);
    return 0;
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--cc', default='gcc')
    args = parser.parse_args()
    platform = Path('common/common_main/platform')
    with tempfile.TemporaryDirectory(prefix='x652-conssys-') as tmp:
        tmp = Path(tmp)
        target = tmp / 'source'
        (target / platform).mkdir(parents=True)
        shutil.copyfile(args.source / platform / 'mt6765.c', target / platform / 'mt6765.c')
        includes = Path('common/common_main/include')
        (target / includes).mkdir(parents=True)
        for name in ('wmt_exp.h', 'wmt_plat.h'):
            shutil.copyfile(args.source / includes / name, target / includes / name)
        header = (args.source / platform / 'include/mtk_wcn_consys_hw.h').read_text()
        adapter.adapt(target)
        source = (target / platform / 'mt6765.c').read_text()
        assert 'consys_infra_reg_dump' not in source
        assert 'INFRACFG_REG_BASE_INDEX' not in source
        assert 'consys_calibration_backup_restore_support' not in source
        assert '.consys_ic_calibration_backup_restore =' not in source
        assert source.count(adapter.mapping_implementation()) == 1
        for name in ('wmt_exp.h', 'wmt_plat.h'):
            assert 'pr_info(' in (target / includes / name).read_text()
        structure = re.search(r'struct CONSYS_BASE_ADDRESS \{.*?\n\};', header, re.S).group()
        enumeration = re.search(r'enum CONSYS_BASE_ADDRESS_INDEX \{.*?\n\};', header, re.S).group()
        code = C_TEST.replace('@STRUCT@', structure).replace('@ENUM@', enumeration)
        code = code.replace('@IMPLEMENTATION@', adapter.mapping_implementation())
        cfile = tmp / 'test.c'
        cfile.write_text(code)
        executable = tmp / 'test.exe'
        subprocess.run([args.cc, '-std=gnu89', '-Wall', '-Wextra', '-Werror',
                        str(cfile), '-o', str(executable)], check=True)
        subprocess.run([str(executable)], check=True)
        try:
            adapter.adapt(target)
        except ValueError:
            print('PASS: repeated/mutated source rejected')
        else:
            raise AssertionError('Adapter accepted an already-modified source')


if __name__ == '__main__':
    main()
