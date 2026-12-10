# X652 CONSYS reset diagnostic and resource correction

The 2026-12-10 controlled insertion trial reproduced a kernel panic in WMT.
This change corrects the demonstrated target/resource mismatch in the pinned
reference build. It does not establish working Wi-Fi or resolve the earlier
firmware assertion. Archives remain NOT-FOR-DEPLOYMENT.

## Evidence

Stock vendor `wmt_drv.ko` SHA256:
`2387c0a067ddab0e065385598cd39a3bebd164d78f424681cbeca6bace208996`.
REA's existing Android GNU objdump adapter was used after the MCP's Windows
objdump reported unsupported AArch64 architecture. The adapter observes actual
ELF instructions/relocations with bounded commands; no target code executes.
No IDA database or REA deep-provider session was replaced.

| Stock procedure | Evidence and finding |
| --- | --- |
| Local callback `.text+0x43ec..0x45a8` | REA ev_109c24995c72b9d3e222635035f52d23f2df2ef56f0662811bdf9f6e1a3a6015: of_iomap indexes 0,1,2,3,5,4,6,7,8,9; cached slots 0,1,2,3,5,4,6,7,9,10. The local function lacks its own symbol; its boundary/callback role come from the earlier relocation-backed reconstruction. |
| `mtk_wcn_consys_hw_rst`, `.text+0x9784`, 0xfc bytes | REA ev_dc5164f40a088aeb02e71eb848cc6832a0b63f26df0722f74614ee999c91da13: patch flag, PDMA force, off/on, PDMA release. No infra-register dump call. |
| Local reset callback `.text+0x3418..0x3584` | REA ev_4938c91b89f0a37695403f128e14ede33d4ea8b94b116bc3e1aac203259dc0a3: existing target RGU/reset evidence retained; that callback is not rewritten by this patch. |

The exact tested reference WMT ELF, SHA256
`e3167add3f7db2493a52741ca0f53528aa735ed56089b18edfaeea3646688feb`,
faulted at `consys_infra_reg_dump+0x14/0x2c`. Its instruction is
`ldr wzr, [x9, #0x2c]`; x9 is zero in retained pstore. The previous instruction
loads the register-object field at 0x68, `infracfg_reg_base` in the reference
declaration. Reference `of_iomap` asks for index12 for that field. The live
X652 CONSYS node has ten address/size tuples (indexes0..9). Successful module
insertion did not detect this mismatch.

The firmware queue assertion at uptime1173.523529 preceded WLAN insertion
(baseline1177.28); it is not proven to originate from WLAN. The deliberately
separated manual insertions also differ from the stock sequential loader.

## Source changes and boundaries

`scripts/x652/adapt_consys_x652.py` operates on the pinned MT6765 file only:

- Preserve the ten stock mapping indexes, order and field destinations.
- Remove the unsupported index12 mapping and MT6765 infra-dump declaration,
  registration and body. The framework's optional callback remains NULL for
  this SoC. Other SoCs and the shared ops declaration are unchanged.
- Return `-ENODEV` for no node and `-ENXIO` for a failed required mapping.
  The original stock callback returned zero despite failed mappings; this is
  an intentional integration error-handling improvement.
- Retain native `of_iomap` mapping semantics. Register `iounmap` actions with
  native `devm_add_action_or_reset`, clearing cached fields on release. Driver
  core releases prior mappings on failure later in probe, on deferred probing,
  or detach; failed action registration releases the current mapping itself.

These APIs were checked in the selected 4.9 source's `include/linux/device.h`,
`drivers/base/devres.c` and `drivers/of/address.c`. devm_add_action is GPL-only;
the reference module declares GPL. Real import CRC/provider/license checks run
after linking, including the added devm_add_action import.

The adapter also restores WMT error/warning/info and platform info macros in
`common/common_main/include/{wmt_exp.h,wmt_plat.h}`. The reference erases them
with no_printk/no-op macros, hiding initialization failures. Stock ELF initial
data has gWmtDbgLvl=2 at .data+0x208c and wmtPlatLogLvl=2 at .data+0x33c;
reference defaults use the same INFO level2. Messages now use native pr_err,
pr_warn and pr_info with those existing runtime thresholds. Debug, trace and
packet verbosity are not enabled. This is diagnostic restoration, not a change
to firmware, retries, calibration or transport.

No invented physical bank, DT entry, ops cast or external ABI bypass is added.
Private reference tables keep their existing layout, compiled with matching
declarations inside the same module. This does not prove all their callbacks
match stock. No calibration, firmware or vendor loader changes are made.

Provenance: danya2271/kuroneko_r_mt6765,
`9c94c431cb4bc0b184ab525bc1619c4b35b9782e`,
`drivers/misc/mediatek/connectivity/common/common_main/platform/{mt6765.c,include/mtk_wcn_consys_hw.h,include/mt6765.h}`.
The adapter rejects unexpected mapping sequences or changed declarations;
upstream source is fetched by exact revision and the generated patch is archived.

## Validation and follow-up

`scripts/x652/test_consys_resource_adapter.py --source <connectivity-directory>`
compiles the generated mapping callback as GNU89 C with warnings as errors.
It checks successful mapping/cleanup/reprobe, no node, every individual mapping
failure and every managed-action registration failure: 23 lifecycle scenarios.
It also rejects applying the adapter twice. These are mocked provider tests,
not hardware acceptance. The reference build runs them before source adaptation.

Existing original-AArch64/C power and resource comparisons remain independent
regressions; their historical evidence is preserved. CI must compile all six
dependent modules and run the real kernel ABI gates and debug-stripping checks.

Before deployment, reconcile firmware/protocol behavior and the earlier queue
assertion. Recheck the exact candidate's built-in/kernel imports, boot image,
DT and stock loader sequence. Controlled tests must retain panic capture and
stop on any reset/assertion. This patch alone does not approve automatic vendor
loading or establish Wi-Fi association, Bluetooth, GPS or FM functionality.
