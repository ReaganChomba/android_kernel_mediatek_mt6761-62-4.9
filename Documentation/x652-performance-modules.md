# X652 FPSGO, MET and radio closure

This change adds the reconstructed FPSGO estimator and a stock-contract-adapted
legacy MET framework. It does not establish hardware acceptance. No stock
proprietary module, firmware, Android library or provisioning data is imported.

## FPSGO

`drivers/misc/mediatek/performance/fpsgo/x652_estimator/` builds `fpsgo.ko` with
`CONFIG_MTK_X652_FPSGO_ESTIMATOR=m`. The estimator is independently reconstructed
from the X652 stock `fpsgo.ko` (`xgf_est_slptime`, .text+0..0x46c). Native `xgf.h`
supplies all structures and prototypes. Compile-time guards check the target
parent/render/timer/dependency offsets and temporary section size.

It preserves stock's 64ms timer limit, order-dependent overlapping-prefix merge,
clipping, unsigned scheduler arithmetic, timer recycling and error statuses.
On allocation failure it additionally frees still-owned temporary sections:
stock returns success/output zero but leaks them. This ownership correction is
the only observed algorithm deviation in 550 original-instruction comparisons;
33 fixtures exercise the corrected leak. Providers and diagnostics are modeled,
so those comparisons do not prove live scheduler integration.

The callback is acquired with cmpxchg only if unowned. **The module intentionally
has no exit and remains resident until reboot.** Native XGF has no synchronized
unregister API; copying stock's empty exit would leave executable pointers into
freed module text. Do not force-unload or require a fictitious cleanup entrypoint.

Portable regression (compiles actual C against native XGF declarations):

```
python3 drivers/misc/mediatek/performance/fpsgo/x652_estimator/tests/test_fixtures.py
```

## MET

`drivers/misc/mediatek/met_drv/x652/` builds `met.ko` with
`CONFIG_MTK_X652_MET=m`. The native built-in `met_api.c` is preserved. The
template is the GPL legacy MET 4.9 source from:

* repository: realme-kernel-opensource/realmeC12_realmeC15_AndroidR-kernel-source
* commit: 4593bbe2b5f4b4db9aed89b491e19d6a795973f5
* path: modules/met_drv/4.9/{common,mt6765}

`reference-provenance.json` records original file hashes and Git blob IDs.
The workspace `module_reconstruction_20261211/met-template-adaptations.patch`
records the exact template diff. AArch64 PMU operands use 64-bit registers,
with 32-bit counter return truncation preserved. Stock's two consecutive PMOVSCLR
reads are retained, as verified through its armv8_pmu callback relocations.
The newer met_drv_v2 reference was rejected: met_register_api/met_export_api
does not match this kernel's native 19-slot met_ext_api. The legacy table agrees
with native field order, prototypes and the stock module's imported CRC.

Retained platform features: CPU PMU V8_0, SEDA3 EMI, GPU, VCORE and PTPOD.
Newer DSU and walltime devices have no stock object evidence and are disabled.
Native SSPM reserves MET memory as ID6, using its real provider declarations.
Stock met.ko confirms channel0, WAIT0, slot count0 (configured mailbox width),
one reply word and four-word packets BUFFER_INFO=0x06180000,
START=0x06040001, STOP=0x06040002. The receive channel is TST1.

Documented lifecycle corrections: early sysfs/kobject failure cleanup, native
provider reference cleanup after failed init, syscore registration after resource
creation, no ERR_PTR kthread retained, checked receive registration and bounds
checks before reading firmware ring ranges. End indices equal to buffer size
remain permitted. The module is permanent until reboot because native callback
wrappers have no synchronized unregister barrier. Existing table ownership is
checked before initialization. Profiling remains stopped at insertion.

```
python3 scripts/x652/test_met_contract.py
```

This checks every native table field and compiles actual SSPM start/stop paths
against 24 pairs of stock-derived packet scenarios. It does not validate every
MET metric or SSPM firmware execution. Complete stock instruction equivalence,
initialization failure injection, live insertion and profiling acceptance remain
separate checks. A successful reference build is not full MET reconstruction.

## Narrow radio corrections

`adapt_radio_x652.py` adapts the already pinned connectivity reference:
`danya2271/kuroneko_r_mt6765`, commit
`9c94c431cb4bc0b184ab525bc1619c4b35b9782e`.

* GPS: stock gps_emi_mpu_set_region_protection at .text+0x1704 is exactly
  `mov w0,wzr; ret`. Preserve that platform-owned protection policy. Do not
  let the newer reference replace locked WLAN region29 with a GPS window.
  Mapping, firmware/init ioctls and reserved memory selection remain enabled.
* BT: accept stock legacy assertion ioctl0x4001b000 beside0x4004b000. This
  command is not exercised during ordinary testing: it deliberately asserts
  firmware. Adapter enable, discovery and audio are distinct runtime checks.

```
python3 scripts/x652/test_radio_x652.py --source /path/to/pinned/connectivity
```

The test compiles 34 MPU calls, checks mapping retention and adapter idempotence.

## Evidence and validation boundaries

Workspace `module_reconstruction_20261211/rea_evidence/` retains bounded REA
disassembly and stock hashes for FPSGO, MET and radios. `ida_native_final.json`
records typed native xgf_qudeq_enter, sspm_ipi_send_sync and GPU PMU wrappers.
Stock kernel addresses respectively0xffffff800893e060,0xffffff800872e92c,
0xffffff80086421d4. No module replaced the stock kernel IDB.

Local pinned Clang6/GCC4.9 targeted builds of both modules passed. That local
modules_prepare output did not contain a complete native Module.symvers: it is
not a loadable deployment artifact. Native header warnings and a local wrapper
linker-erratum probe warning remain recorded. Full GitHub build and native CRC
validation of its artifacts are required before insertion.

Previous191PMIC and30WMT/CONSYS offline comparisons were rerun and passed.
No force loading, CRC rewriting, vendor file restoration or automatic reboot is
part of this change. Runtime results must be reported with module hashes and
boot ID; the user's manual reboot after ReSUSFS invalidated the earlier session
baseline without changing the kernel image hash.
