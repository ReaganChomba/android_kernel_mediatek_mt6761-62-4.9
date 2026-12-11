#!/usr/bin/env python3
"""Compile actual generated allocator/cleanup with native API failure mocks.

This does not simulate DMA or certify hardware. Source constants and structures
come from the pinned reference; MPU packing uses the selected native header.
"""
import argparse
import importlib.util
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('wlan_adapter', HERE/'adapt_wlan_reserved_x652.py')
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)

C = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define __iomem
#define __force
#define AXI_CFG_PREALLOC_MEMORY_BUFFER 1
#define CFG_SUPPORT_CONNAC2X 0
#define CFG_SUPPORT_CONNAC2X_2x2 0
#define PAGE_SIZE 4096
#define DMA_BIT_MASK(n) ((UINT64_C(1) << (n)) - 1)
#define DBGLOG(...) ((void)0)
#define EMI_MPU_DOMAIN_NUM 16
typedef uint64_t phys_addr_t;
typedef uint64_t u64;
typedef uint32_t u32;
typedef int bool;
#define true 1
#define false 0
@CONSTANTS@
@STRUCTURES@
@MPU_HEADER@
struct device { int unused; };
struct platform_device { struct device dev; } pdev;
struct BUS_INFO { uint32_t u4DmaMask; } bus = {36};
struct mt66xx_chip_info { struct BUS_INFO *bus_info; uint32_t txd_append_size; } chip = {&bus, 32};
struct mt66xx_hif_driver_data { struct mt66xx_chip_info *chip_info; } driver = {&chip};
struct HIF_PREALLOC_MEM grMem;
phys_addr_t gWifiRsvMemPhyBase;
unsigned long long gWifiRsvMemSize;
static bool g_fgX652PoolFailed;
static unsigned char memory[0x300000];
static int map_fail, action_fail, maps, unmaps, mpu_calls;
static void (*action)(void *);
static void *action_data;
static void *ioremap_wc(phys_addr_t base, uint64_t size)
{
    assert(base == gWifiRsvMemPhyBase && size == gWifiRsvMemSize);
    maps++;
    return map_fail ? NULL : memory;
}
static void iounmap(void *ptr) { assert(ptr == memory); unmaps++; }
static int devm_add_action_or_reset(struct device *dev, void (*fn)(void *), void *data)
{
    assert(dev == &pdev.dev);
    if (action_fail) { fn(data); return -ENOMEM; }
    assert(!action);
    action = fn; action_data = data;
    return 0;
}
static int dma_set_mask_and_coherent(struct device *dev, u64 mask)
{
    assert(dev == &pdev.dev && mask == DMA_BIT_MASK(bus.u4DmaMask)); return 0;
}
static void kalSetDrvEmiMpuProtection(phys_addr_t base, uint32_t offset, uint32_t size)
{
    unsigned int apc[2];
    assert(base == gWifiRsvMemPhyBase && !offset && size == gWifiRsvMemSize);
    SET_ACCESS_PERMISSION(apc, LOCK, FORBIDDEN, FORBIDDEN,
        FORBIDDEN, FORBIDDEN, FORBIDDEN, FORBIDDEN, FORBIDDEN, FORBIDDEN,
        FORBIDDEN, FORBIDDEN, FORBIDDEN, FORBIDDEN, FORBIDDEN, NO_PROTECTION,
        FORBIDDEN, NO_PROTECTION);
    /* Stock A64 .text+0x168..0x194 stores these exact words after region29. */
    assert(apc[0] == 0x80b6da28 && apc[1] == 0x00b6db6d);
    mpu_calls++;
}
static int _init_resv_mem(struct platform_device *pdev);
@FUNCTIONS@
static void cleanup(void)
{
    if (action) { action(action_data); action = NULL; }
}
static void reset(void)
{
    cleanup(); memset(&grMem, 0, sizeof(grMem));
    map_fail = action_fail = maps = unmaps = mpu_calls = 0;
    g_fgX652PoolFailed = false;
    gWifiRsvMemPhyBase = 0xbf000000;
    gWifiRsvMemSize = sizeof(memory);
}
int main(void)
{
    struct HIF_MEM item;
    int cases = 0;
    uint32_t used;
    reset();
    assert(axiDmaSetup(&pdev, &driver) == 0);
    assert(axiAllocHifMem(&pdev, &driver) == 0);
    assert(maps == 1 && mpu_calls == 1);
    assert(grMem.rRxDataBuf[1].pa - grMem.rRxDataBuf[0].pa == 2352);
    assert(grMem.rMsduBuf[1].pa - grMem.rMsduBuf[0].pa == 1600);
    used = grMem.u4Offset;
    assert(used < sizeof(memory));
    printf("CONNAC pool budget: %u / %u bytes\n", used, (unsigned)sizeof(memory));
    cases++;
    assert(axiAllocHifMem(&pdev, &driver) == -EBUSY); cases++;
    axiFreeHifMem(&pdev); cleanup(); assert(unmaps == 1 && !grMem.pucRsvMemVirBase); cases++;
    reset(); gWifiRsvMemPhyBase = 0; assert(_init_resv_mem(&pdev) == -EINVAL); cases++;
    reset(); gWifiRsvMemSize = 0; assert(_init_resv_mem(&pdev) == -EINVAL); cases++;
    reset(); gWifiRsvMemSize = UINT64_C(0x100000000); assert(_init_resv_mem(&pdev) == -EINVAL); cases++;
    reset(); gWifiRsvMemPhyBase++; assert(_init_resv_mem(&pdev) == -EINVAL); cases++;
    reset(); gWifiRsvMemSize++; assert(_init_resv_mem(&pdev) == -EINVAL); cases++;
    reset(); gWifiRsvMemPhyBase = UINT64_MAX - 4095; gWifiRsvMemSize = 8192;
    assert(_init_resv_mem(&pdev) == -EINVAL); cases++;
    reset(); gWifiRsvMemPhyBase = UINT64_C(1) << 36;
    assert(axiDmaSetup(&pdev, &driver) == -ERANGE); cases++;
    reset(); map_fail = 1; assert(axiAllocHifMem(&pdev, &driver) == -ENOMEM);
    assert(!action && !mpu_calls && !unmaps); cases++;
    reset(); action_fail = 1; assert(axiAllocHifMem(&pdev, &driver) == -ENOMEM);
    assert(unmaps == 1 && !grMem.pucRsvMemVirBase && !mpu_calls); cases++;
    reset(); gWifiRsvMemSize = 4096; assert(axiAllocHifMem(&pdev, &driver) == -ENOMEM);
    assert(grMem.u4Offset <= 4096); cleanup(); assert(unmaps == 1); cases++;
    reset(); grMem.pucRsvMemVirBase = memory; grMem.pucRsvMemBase = gWifiRsvMemPhyBase;
    grMem.u4RsvMemSize = 16;
    assert(axiAllocRsvMem(1, &item) && grMem.u4Offset == 8 && item.va == memory); cases++;
    assert(axiAllocRsvMem(8, &item) && grMem.u4Offset == 16); cases++;
    assert(!axiAllocRsvMem(1, &item) && grMem.u4Offset == 16 && !item.va && !item.pa); cases++;
    assert(!axiAllocRsvMem(UINT32_MAX, &item)); cases++;
    assert(!axiAllocRsvMem(0, &item)); cases++;
    grMem.u4Offset = 24; assert(!axiAllocRsvMem(8, &item)); cases++;
    grMem.pucRsvMemVirBase = NULL; assert(!axiAllocRsvMem(8, &item)); cases++;
    printf("PASS: %d compiled-C allocation/ownership/failure scenarios\n", cases);
    return 0;
}
'''


def macro(text, name):
    match = re.search(r'^#define\s+' + name + r'\b[^\n]*', text, re.M)
    if not match:
        raise ValueError('Missing source macro: ' + name)
    end = match.end()
    while text[:end].endswith('\\'):
        end = text.index('\n', end + 1)
    return text[match.start():end]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--cc', default='gcc')
    args = parser.parse_args()
    wlan = args.source/'wlan/core/gen4m'
    original = (wlan/'os/linux/hif/axi/axi.c').read_text()
    source = adapter.adapt(original)
    assert 'of_reserved_mem_device_init' not in source
    assert 'KAL_DMA_ALLOC_COHERENT' not in source[slice(*adapter.span(source, 'axiAllocHifMem'))]
    assert 'wifi_rsrv_mems' not in source
    assert 'unsigned long long gWifiRsvMemSize;' not in source.replace(adapter.POOL_DECLARATIONS, '')
    pdma = (wlan/'os/linux/hif/common/include/hif_pdma.h').read_text()
    # Retain the original CONNAC preprocessor branches and sizes.
    constants = pdma[pdma.index('#define NUM_OF_WFDMA1_TX_RING'):pdma.index('#define HIF_NUM_OF_QM_RX_PKT_NUM')]
    # The selected token count branch is kept verbatim rather than duplicated.
    token_start = pdma.rfind('#ifdef', 0, pdma.index('#define HIF_TX_MSDU_TOKEN_NUM'))
    token_def = pdma[token_start:pdma.index('#endif', token_start) + len('#endif')]
    constants += '\n' + token_def
    hif = (wlan/'os/linux/hif/axi/include/hif.h').read_text()
    constants += '\n' + '\n'.join(macro(hif, n) for n in ('AXI_TX_CMD_BUFF_SIZE',))
    constants += '\n' + macro((wlan/'include/config.h').read_text(), 'CFG_RX_MAX_PKT_SIZE')
    constants += '\n' + macro((wlan/'include/nic/nic_tx.h').read_text(), 'NIC_TX_MAX_SIZE_PER_FRAME')
    # CONNAC uses 32-byte long TX descriptors; assert selected source expression.
    nic = (wlan/'include/nic/nic_tx.h').read_text()
    assert 'NIC_TX_DESC_LONG_FORMAT_LENGTH' in macro(nic, 'NIC_TX_DESC_AND_PADDING_LENGTH')
    constants += '\n#define DWORD_TO_BYTE(n) ((n) * 4)\n'
    constants += '\n' + '\n'.join(macro(nic, n) for n in (
        'NIC_TX_DESC_LONG_FORMAT_LENGTH_DW', 'NIC_TX_DESC_LONG_FORMAT_LENGTH',
        'NIC_TX_DESC_PADDING_LENGTH_DW', 'NIC_TX_DESC_PADDING_LENGTH',
        'NIC_TX_DESC_AND_PADDING_LENGTH'))
    constants += '\n' + macro(hif, 'AXI_TX_MAX_SIZE_PER_FRAME') + '\n'
    structures = '\n'.join(re.search(r'struct ' + name + r' \{.*?\n\};', hif, re.S).group()
                           for name in ('HIF_MEM', 'HIF_PREALLOC_MEM'))
    functions = '\n'.join(source[slice(*adapter.span(source, n))] for n in
                          ('_init_resv_mem', 'axiDmaSetup', 'x652_axi_release_pool',
                           'axiAllocRsvMem', 'axiAllocHifMem', 'axiFreeHifMem'))
    mpu = (HERE.parents[1]/'drivers/misc/mediatek/emi/submodule/mpu_v1.h').read_text()
    code = C.replace('@CONSTANTS@', constants).replace('@STRUCTURES@', structures)
    code = code.replace('@FUNCTIONS@', functions).replace('@MPU_HEADER@', mpu)
    with tempfile.TemporaryDirectory(prefix='x652-wifi-pool-') as tmp:
        tmp = Path(tmp)
        (tmp/'test.c').write_text(code)
        subprocess.run([args.cc, '-std=gnu89', '-Wall', '-Wextra', '-Werror',
                        str(tmp/'test.c'), '-o', str(tmp/'test.exe')], check=True)
        subprocess.run([str(tmp/'test.exe')], check=True)
    try:
        adapter.adapt(source)
    except ValueError:
        print('PASS: repeated adaptation rejected')
    else:
        raise AssertionError('Already-adapted source accepted')


if __name__ == '__main__':
    main()
