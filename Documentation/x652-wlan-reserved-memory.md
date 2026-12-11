# X652 AXI Wi-Fi reserved-memory compatibility

This is a compatibility adaptation of the pinned reference, not a claim of
source-equivalent stock WLAN or working Wi-Fi. No new kernel image, reservation,
DT property, firmware, module ABI bypass or address is introduced.

## Evidence and ownership

Reference: danya2271/kuroneko_r_mt6765 at
`9c94c431cb4bc0b184ab525bc1619c4b35b9782e`,
`drivers/misc/mediatek/connectivity/wlan/core/gen4m/os/linux/hif/axi/axi.c`
and its AXI/PDMA headers. The original requires `memory-region`, calls
`of_reserved_mem_device_init`, and allocates coherent CMA chunks assuming
contiguity. It defines its own `gWifiRsvMemSize`.

X652's actual `/proc/device-tree/wifi@18000000` has compatible `mediatek,wifi`,
a 1 MiB CSR resource, and no `memory-region`, `dma-coherent`, `iommus` or
`dma-ranges`. Live evidence is in the workspace directory
`connectivity_calibration_20261211/wlan-dt-consumer-evidence/`.
The base DTS already defines a 3 MiB `mediatek,wifi-reserve-memory` reservation
with `no-map`. The native `connectivity_build_in_adapter.c` early reservation
callback exports `phys_addr_t gWifiRsvMemPhyBase` and
`unsigned long long gWifiRsvMemSize`. The running kernel allocated that pool at
`0xbf000000`; that observed address is not embedded in implementation code.

Original stock module SHA256:
`66474b41fceb2c8d234e66d4219c670a91a34afbeb254daf59aca04651caf9fe`.
REA evidence in workspace `connectivity_calibration_20261211/rea_evidence/`:

* `stock_wlan_reserved_provider_fragment`, `.text+0xb0c00..0xb0df0`, evidence
  `ev_2a3f3ccfdf42aa441f0b2990f65b67f0b005fee9458341fe758a94b569e358d5`:
  reads those native exported base/size values and initializes its pool.
* `stock_wlan_reserved_mapping_fragment`, `.text+0xb1050..0xb1270`, evidence
  `ev_eced830b1004af353a7ce3590c1cf7d73268d05f3df6009e1fce11816d8f62c1`:
  eight-byte alignment; RX data 2352 bytes, TX data 1564 + chip append size.
* `kalSetDrvEmiMpuProtection`, `.text+0x144..0x1cc`, evidence
  `ev_3348ee040b1a2a405d06cf0c7fbcf3098c0bf19fc4ab28a3aef91d28e7f63283`:
  region 29, inclusive end, APC words `0x80b6da28`, `0x00b6db6d`.
  The selected native `emi/submodule/mpu_v1.h` structure and permission macro
  produce these exact words from the existing MT6765 platform helper.

## Adaptation and deliberate cache-policy difference

Use the existing exported pool rather than adding a fictitious CMA binding or
allocating unrelated DMA memory. One `ioremap_wc` mapping uses ARM64 Normal-NC.
This matches selected `arch/arm64/mm/dma-mapping.c::__get_dma_pgprot` for
coherent allocations on a non-coherent device; `asm/io.h` defines `ioremap_wc`
as `PROT_NORMAL_NC`. Unlike Device mappings, Normal memory permits the ordinary
unaligned packet copies already used by this reference implementation.

Stock maps individual rings/command/event buffers with `__ioremap` and packet
data with `ioremap_cache`. We do not copy its cached mappings into a driver
without its complete cache-maintenance implementation. The single Normal-NC
mapping preserves the reference coherent-buffer programming model, avoids
cacheable aliases in this `no-map` pool, and may reduce throughput. This is an
explicit compatibility choice requiring real DMA/traffic validation.

Preserve all reference CONNAC ring sizes and allocation order. Check zero size,
alignment overflow, pool bounds, physical overflow, DMA mask and map failures.
An exact final fit is valid. Failed suballocation latches an error, so probe
fails before publishing WMT callbacks. The actual selected constants consume
2,552,064 of 3,145,728 bytes, including the 32-byte CONNAC TX append.

CSR mapping now uses the bound platform resource and native
`devm_ioremap_resource`, checking ownership instead of ignoring a failed claim
or using an OF node after dropping its reference. Native devres releases the
CSR claim/mapping and the single pool mapping after failed probe or detach.
Cleanup actions clear cached global pointers and are idempotent with remove.
Failed CSR mapping returns an error instead of falsely returning probe success.

## Validation and limits

`test_wlan_reserved_x652.py` compiles actual generated allocator, DMA setup and
cleanup functions with source structures/constants and native MPU macros.
Twenty scenarios cover normal budget, alignment, exact fit, overflow, missing
provider, DMA bounds, mapping/action failure, insufficient pool and repeated
cleanup. These tests do not emulate hardware DMA or full kernel devres.
The existing 23 resource and 10 calibration scenarios remain required in CI.
The full kernel/module build and old-running-kernel CRC/initializer gates must
pass before a live WLAN-only trial. Successful insertion alone is insufficient.

Never unload/reload WMT for this test: the live 2026-12-11 hot-unload experiment
left IRQ232 registered and caused a later panic while printing a freed IRQ name.
Only the previously inert WLAN module may be normally removed with Wi-Fi off;
keep the validated WMT and adapter loaded. Active WLAN teardown, suspend,
traffic, firmware/userspace agreement and Bluetooth remain separate checks.
The user-disabled Bluetooth application must be identified and re-enabled when
Bluetooth testing starts; it is intentionally unchanged during Wi-Fi work.
