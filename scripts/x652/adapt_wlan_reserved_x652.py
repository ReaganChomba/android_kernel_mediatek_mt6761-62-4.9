#!/usr/bin/env python3
"""Consume X652's native no-map Wi-Fi reservation in the pinned AXI driver.

No addresses or DT properties are invented. See x652-wlan-reserved-memory.md.
"""
import argparse
from pathlib import Path
import re


def span(text, name):
    matches = list(re.finditer(r'^static (?:int|bool|void) ' + re.escape(name) +
                              r'\([^;]*?\)\n\{', text, re.M))
    if len(matches) != 1:
        raise ValueError('Expected one definition: ' + name)
    start, end = matches[0].span()
    depth = 1
    while depth:
        if text[end] == '{':
            depth += 1
        elif text[end] == '}':
            depth -= 1
        end += 1
    return start, end


def replace_function(text, name, new):
    start, end = span(text, name)
    return text[:start] + new.strip() + text[end:]


POOL_DECLARATIONS = '''/* Native provider: connectivity_build_in_adapter.c, not CMA. */
extern phys_addr_t gWifiRsvMemPhyBase;
extern unsigned long long gWifiRsvMemSize;
static bool g_fgX652PoolFailed;'''

ALLOCATOR = r'''
static bool axiAllocRsvMem(uint32_t u4Size, struct HIF_MEM *prMem)
{
	uint32_t aligned;

	prMem->pa = 0;
	prMem->va = NULL;
	if (!u4Size || u4Size > (uint32_t)~0U - 7 ||
	    !grMem.pucRsvMemVirBase)
		goto fail;
	aligned = (u4Size + 7) & ~7U;
	if (grMem.u4Offset > grMem.u4RsvMemSize ||
	    aligned > grMem.u4RsvMemSize - grMem.u4Offset)
		goto fail;
	prMem->pa = grMem.pucRsvMemBase + grMem.u4Offset;
	prMem->va = (uint8_t *)grMem.pucRsvMemVirBase + grMem.u4Offset;
	grMem.u4Offset += aligned;
	return true;
fail:
	g_fgX652PoolFailed = true;
	return false;
}
'''

RELEASE_POOL = r'''
/* Devres owns one mapping; manual remove and failed probe are idempotent. */
static void x652_axi_release_pool(void *data)
{
	(void)data;
	if (grMem.pucRsvMemVirBase)
		iounmap((void __iomem *)grMem.pucRsvMemVirBase);
	memset(&grMem, 0, sizeof(grMem));
	g_fgX652PoolFailed = false;
}
'''

MAP_POOL = r'''
	struct mt66xx_chip_info *prChipInfo;
	uint32_t u4Idx;
	int ret;

	prChipInfo = prDriverData->chip_info;
	if (grMem.pucRsvMemVirBase)
		return -EBUSY;
	/* No cached alias: the native reservation is no-map. Normal-NC matches
	 * arm64 dma_alloc_coherent on this non-coherent AXI device and supports
	 * the reference driver's ordinary, possibly unaligned packet copies.
	 */
	grMem.pucRsvMemVirBase = (void __force *)
		ioremap_wc(gWifiRsvMemPhyBase, gWifiRsvMemSize);
	if (!grMem.pucRsvMemVirBase)
		return -ENOMEM;
	grMem.pucRsvMemBase = gWifiRsvMemPhyBase;
	grMem.u4RsvMemSize = gWifiRsvMemSize;
	grMem.u4Offset = 0;
	g_fgX652PoolFailed = false;
	ret = devm_add_action_or_reset(&pdev->dev, x652_axi_release_pool, NULL);
	if (ret)
		return ret;
	DBGLOG(INIT, INFO, "X652 native Wi-Fi pool %pa size 0x%llx (Normal-NC)\n",
	       &grMem.pucRsvMemBase, grMem.u4RsvMemSize);

	/* Same region29 policy as the stock module; existing platform helper. */
	kalSetDrvEmiMpuProtection(grMem.pucRsvMemBase, 0, grMem.u4RsvMemSize);

'''

INIT_POOL = r'''
static int _init_resv_mem(struct platform_device *pdev)
{
	(void)pdev;
	/* Offset and the platform MPU helper size are 32-bit. Do not truncate. */
	if (!gWifiRsvMemPhyBase || !gWifiRsvMemSize ||
	    gWifiRsvMemSize > (uint32_t)~0U ||
	    (gWifiRsvMemPhyBase & (PAGE_SIZE - 1)) ||
	    (gWifiRsvMemSize & (PAGE_SIZE - 1)) ||
	    gWifiRsvMemPhyBase > (phys_addr_t)~0ULL - (gWifiRsvMemSize - 1))
		return -EINVAL;
	return 0;
}
'''

CSR = r'''
/* devm_ioremap_resource owns both the register claim and the mapping. */
static void x652_axi_clear_csr(void *data)
{
	(void)data;
	CSRBaseAddress = NULL;
	g_u8CsrOffset = 0;
	g_u4CsrSize = 0;
}

static bool axiCsrIoremap(struct platform_device *pdev)
{
	struct resource *res;
	void __iomem *base;
	int ret;

	if (CSRBaseAddress)
		return false;
	res = platform_get_resource(pdev, IORESOURCE_MEM, 0);
	if (!res || !resource_size(res) || resource_size(res) > (uint32_t)~0U)
		return false;
	base = devm_ioremap_resource(&pdev->dev, res);
	if (IS_ERR(base))
		return false;
	CSRBaseAddress = (void __force *)base;
	g_u8CsrOffset = res->start;
	g_u4CsrSize = resource_size(res);
	ret = devm_add_action_or_reset(&pdev->dev, x652_axi_clear_csr, NULL);
	return ret == 0;
}
'''


def adapt(text):
    if 'x652_axi_release_pool' in text:
        raise ValueError('Already adapted')
    old = '''unsigned long long gWifiRsvMemSize;

struct wifi_rsrv_mem {
	phys_addr_t phy_base;
	void *vir_base;
	unsigned long long size;
};

/* Assume reserved memory size < BIT(32) */
static struct wifi_rsrv_mem wifi_rsrv_mems[32];'''
    if text.count(old) != 1:
        raise ValueError('Unexpected pool declarations')
    text = text.replace(old, POOL_DECLARATIONS)
    text = replace_function(text, 'axiAllocRsvMem', RELEASE_POOL + ALLOCATOR)
    start, end = span(text, 'axiAllocHifMem')
    original = text[start:end]
    loops = original[original.index('\tfor (u4Idx = 0; u4Idx < NUM_OF_TX_RING;'):]
    if loops.count('\treturn 0;') != 1:
        raise ValueError('Unexpected allocator result')
    loops = loops.replace('\treturn 0;', '\treturn g_fgX652PoolFailed ? -ENOMEM : 0;')
    header = original[:original.index('{') + 1]
    text = text[:start] + header + '\n' + MAP_POOL + loops + text[end:]
    text = replace_function(text, 'axiFreeHifMem', '''static void axiFreeHifMem(struct platform_device *pdev)
{
	(void)pdev;
	x652_axi_release_pool(NULL);
}''')
    text = replace_function(text, '_init_resv_mem', INIT_POOL)
    start, end = span(text, 'axiDmaSetup')
    dma = text[start:end]
    begin = dma.index('\tret = of_reserved_mem_device_init(')
    finish = dma.index('\n#else', begin)
    dma = dma[:begin] + dma[finish:]
    marker = '\tdma_mask = DMA_BIT_MASK(prChipInfo->bus_info->u4DmaMask);'
    if dma.count(marker) != 1:
        raise ValueError('Unexpected DMA mask')
    dma = dma.replace(marker, marker + '''
#if AXI_CFG_PREALLOC_MEMORY_BUFFER
	if (gWifiRsvMemPhyBase + gWifiRsvMemSize - 1 > dma_mask)
		return -ERANGE;
#endif''')
    text = text[:start] + dma + text[end:]
    text = replace_function(text, 'axiCsrIoremap', CSR)
    text = replace_function(text, 'axiCsrIounmap', '''static void axiCsrIounmap(struct platform_device *pdev)
{
	(void)pdev;
	/* Native devres releases resources after remove returns. */
	x652_axi_clear_csr(NULL);
}''')
    old = '\tif (!axiCsrIoremap(pdev))\n\t\tgoto exit;'
    if text.count(old) != 1:
        raise ValueError('Unexpected probe mapping')
    text = text.replace(old, '''	if (!axiCsrIoremap(pdev)) {
		ret = -ENXIO;
		goto exit;
	}''')
    old = 'exit:\n\tDBGLOG(INIT, INFO, "mtk_axi_probe() done, ret: %d\\n", ret);'
    if text.count(old) != 1:
        raise ValueError('Unexpected probe exit')
    text = text.replace(old, '''exit:
	if (ret) {
		platform_set_drvdata(pdev, NULL);
		prChipInfo->pdev = NULL;
		g_prPlatDev = NULL;
	}
	DBGLOG(INIT, INFO, "mtk_axi_probe() done, ret: %d\\n", ret);''')
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    args = parser.parse_args()
    path = args.source/'wlan/core/gen4m/os/linux/hif/axi/axi.c'
    path.write_text(adapt(path.read_text()))


if __name__ == '__main__':
    main()
