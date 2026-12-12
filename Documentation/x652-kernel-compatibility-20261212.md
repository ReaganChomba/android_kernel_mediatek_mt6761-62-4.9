# X652 kernel compatibility fixes, 2026-12-12

Source and targeted compilation are validated; hardware acceptance is pending.
No modules, settings or partitions were changed on the running phone. Camera,
flashlight and speaker bring-up remains outside this pass.

## Implemented boundaries

* CMDQ: CONFIG_MTK_X652_MDP_META selects cmdq/v3/cmdq_x652_mdp.c. The
  vendor mms@1.5-service repeatedly requests commands 20-24, while the previous
  native dispatcher only implements the legacy ABI. Added native/compat ioctl
  dispatch, 328-byte submit, 48-byte wait, 16-byte metadata and readback slots.
  This is metadata translation, not an alias of the legacy raw-packet ioctl.
  The native CMDQ packet builder, scheduler, register/DMA providers and task
  destruction retain ownership. Added the stock force-inorder scheduling gate
  using an explicit native bool, not a guessed stock structure overlay.
* Readback: 512 slots, at most 4096 u32 each, stock slot<<16|offset IDs.
  File ownership is checked and submitted jobs retain slot references through
  wait. Free of active slots returns EBUSY. Submit-copy failure waits/destroys;
  file close drains its jobs before freeing slots. Native V1 register reads
  and native property allocation/destruction are retained. Properties are
  zero-padded to the native PMQOS structure size before its typed callbacks
  can read them; the stock PMQOS data/time prefix matches the native fields.
* KernelSU: check_nnp_nosuid permits only root init's execution of the actual
  root-owned, non-group/world-writable regular /data/adb/ksud inode path into
  the resolved su domain. NNP is never exempted. All ordinary SELinux
  transition/entrypoint checks and the original bounded fallback remain.
  This addresses the observed security_bounded_transition denial on nosuid
  /data; it does not prove module startup or change the filesystem mount flags.
* CONSYS thermal: keep the existing native mtktswmt owner. The optional OF
  sensor registration now requires #thermal-sensor-cells. Native thermal trips
  and policy are preserved. Details: x652-connectivity-power.md.
* WLAN: the pinned reference's IPv4 notifier wrapper now owns one registration
  across repeated probe/remove calls, tracks success, and retries failures.
  Native notifier_chain_register has no duplicate guard and can form a cyclic
  chain if the same block is registered twice. The disabled #if 0 IPv6 typo
  cannot cause the observed runtime problem. This fix prevents a concrete
  lifecycle hazard; the historical RTNL watchdog cause remains unproven.

## Stock evidence and IDA reconciliation

Input Image-elf SHA-256:
8b6ad1bdb8c574db9f285afb3d6db68e696df2ff9350630a3b8b9efc42bcf6c5.
Addresses are rebased IDA addresses, not live KASLR addresses.

| Symbol | Address | Finding / decision |
|---|---|---|
| cmdq_ioctl | 0xffffff80087a8a70 | Commands 20-24 are distinct metadata/readback operations. |
| mdp_ioctl_async_exec | 0xffffff80087c473c | Submit layout/count bounds; native packet and scheduler adaptation. |
| mdp_ioctl_async_wait | 0xffffff80087c5400 | 48-byte request; exact V1 count; wait/read/destroy lifecycle. |
| mdp_ioctl_alloc_readback_slots | 0xffffff80087c5cd0 | 512-slot and 4096-u32 limits. |
| cmdq_mdp_handle_create | 0xffffff80087a9e78 | Scenario 12, USER_MDP. |
| cmdq_mdp_handle_flush | 0xffffff80087a9f40 | Set finalized, finalize packet and flush native scheduler. |
| cmdq_mdp_handle_sec_setup | 0xffffff80087a9f1c | Return-zero stub; secure path not implemented by this stock build. |
| cmdq_mdp_update_sec_addr_index | 0xffffff80087a9f24 | Return-zero stub; WRITE_SEC performs direct full-mask write without relocation. |
| cmdq_op_write_reg_ex | 0xffffff80087a202c | Literal packet write with supplied address/value/mask. |
| cmdq_mdp_get_hw_reg | 0xffffff80087af5d8 | 15 engines, offset <=0x1000, round down to 4; GCE only offset 0x90. |
| cmdq_mdp_get_hw_port | 0xffffff80087af6b0 | Stock port table all zero; WRITE_FD invalid with IOMMU_V2 disabled. |
| cmdq_mdp_consume_handle | 0xffffff80087aa7a4 | Preserve force-inorder flag bit55 through native scheduler. |
| cmdq_mdp_begin_task_virtual | 0xffffff80087ac71c | PMQOS data prefix: u32[4], u64 deadline seconds/useconds at16/24. |
| cmdq_mdp_isp_begin_task_virtual | 0xffffff80087ad0a8 | Inspected native/stock PMQOS ownership. |
| perfmgr_perfserv_freq_proc_write | 0xffffff8008930078 | Signed min,max pairs agree with native; no parser rewrite. |
| update_userlimit_cpu_freq | 0xffffff800892f7d0 | Stock limit merger exists; no bypass of PERF or thermal constraints. |

Real .rodata engine bases are at0xffffff8008e9d398; the zero port table is at
0xffffff8008e9d3d4. Selected findings were added as IDB comments to ioctl,
wait, register lookup and secure-update functions. ELF tables and disassembly
are saved under workspace lag_kernel_fixes_20261212; no phone access needed
for this binary evidence. Stock target declarations were checked against the
actual cmdq_def.h, cmdq_record.h, cmdq_helper_ext.h and cmdq_mdp_pmqos.h.

## Provenance

Primary behavior is stock X652 Image-elf and existing reconstructions.
The GPL metadata declarations/translation reference is physwizz/a107f-old,
commit1bdacdb4699e1b1c6a5f3f67eda43c6fe3f511bf, paths
 drivers/misc/mediatek/mdp/mdp_def_ex.h and mdp_ioctl_ex.c.
Immutable source: https://github.com/physwizz/a107f-old/tree/1bdacdb4699e1b1c6a5f3f67eda43c6fe3f511bf/drivers/misc/mediatek/mdp
The public structures retain their license. Translation was rewritten around
this tree's actual native callbacks and target binary tables. Donor ION/IOMMU
code was not imported: stock IOMMU_V2 is disabled and all hardware ports are0.
The levered-dev/k9-kernel-mediatek reference at7c201b47b772b2b571c81065292191b0ec932b4d
also lacks these metadata commands; it cannot supply this boundary directly.

The thermal and notifier adapters modify the already-selected immutable
connectivity reference danya2271/kuroneko_r_mt6765 at
9c94c431cb4bc0b184ab525bc1619c4b35b9782e, respectively common/common_main/platform/
mtk_wcn_consys_hw.c and wlan/core/gen4m/os/linux/platform.c beneath
 drivers/misc/mediatek/connectivity/. No replacement of stock hardware tables,
firmware, WMT operation layouts or vendor startup scripts was made.

## Validation

* Existing pinned Android Clang6/GNU4.9 toolchains through WSL: defconfig,
  olddefconfig, prepare/modules_prepare all returned0.
* ARM64 object compilation returned0, with no warnings in the targeted log:
  cmdq_x652_mdp.o, cmdq_driver.o, cmdq_mdp_common.o, security/selinux/hooks.o,
  drivers/kernelsu/selinux/selinux.o.
* test_mdp_meta_x652.py compiles real UAPI/function bodies: ioctl/layout
  assertions, 61455 register offset cases,12 opcode paths, slot owner/bounds/
  refcounts, allocation/copy/free failures and512-slot exhaustion/reuse.
* test_ksud_nosuid.py:17 compiled positive/negative guard cases and retention
  of native NNP/fallback. CONSYS thermal:5 cases. WLAN IPv4:25 cycles plus
  failed registration/unregistration retries and adapter idempotence.
* Host slot test initially exposed Windows LLP64 vs ARM64 LP64 in its harness.
  It now uses uintptr_t only in the copied host signature; no kernel ABI was
  changed to accommodate the host. Production ARM64 compilation passed.
* Resolved config retains all enabled/value assignments from the current
  defconfig, including FT8006P=y, MTK_X652_MDP_META=y, KSU_MANUAL_HOOK=y and
  LOG_BUF_SHIFT=22.39 pre-existing disabled comments disappear from Kconfig
  output because their symbols are unavailable; no enabled selection is lost.
* Existing191 PMIC comparisons,30 WMT/CONSYS comparisons,23 resource lifecycle
  scenarios and48 MET scenarios remain passing in the preceding power pass.
* CI now checks the linked x652_mdp_ioctl/release and daemon-guard symbols,
  runs both new host suites, then compiles the thermal/notifier module changes.
* Full linked kernel/reference-module CI and hardware tests are separate gates.
  Build/run status is recorded in the workspace checkpoint and GitHub Actions.

## Remaining boundaries and runtime plan

Secure-submit requests deliberately return EOPNOTSUPP rather than claiming
secure execution through a stock no-op setup. WRITE_FD remains invalid, as in
this target's zero-port table. The first boot must establish which request
variants the vendor service actually uses and whether PMQOS timing is correct.
No claim is made that graphics firmware/user DDK compatibility is complete.

The PERF client still requests low CPU caps; its exact writer/profile lifecycle
is unresolved. The parser matches stock, so ignoring caps is unjustified.
SLUB_DEBUG and PAGE_OWNER are compiled out in the resolved config; their
command-line strings alone do not establish instrumentation overhead.

After a controlled deployment with known-good boot/vendor backups:
1. Preserve full early logs; confirm radios, charger, native thermal zone and
   no new watchdog/Oops. Avoid hot-unloading WMT/WLAN on the active handset.
2. Confirm mms CMDQ20-24 calls succeed, readback values complete, close/error
   cleanup works and unsupported-ioctl floods cease. Check HWC/SF/PVR logs.
3. Confirm init starts ksud post-fs-data/service, pending module image mounts,
   and SUSFS read-only queries succeed without bounded-transition denials.
4. Exercise repeated Wi-Fi enable/disable, network address changes and resume
   while observing RTNL/network-policy latency; old stalls remain acceptance
   failures even if the new notifier ownership tests pass.
5. Compare fresh UI frame/ANR samples and PERF limit releases at idle/load;
   then unplug/screen off to assess deep idle without USB/storage blockers.

Do not mark lag, root-module startup, suspend or network stability resolved
until those hardware checks pass. This pass does not flash or reboot anything.

## Final CI result

Build48949694969 succeeded for source
f81dbe2401db16a7b7bd0a6b0f317498008c5e5c on2026-12-12.
https://github.com/ReaganChomba/android_kernel_mediatek_mt6761-62-4.9/actions/runs/48949694969

The full linked kernel, configured in-tree modules, base/overlay device-tree
validation, new host guards and six external connectivity reference-module ABI
manifests passed. Runtime acceptance remains false in those manifests.
Artifact: x652-kernel-48949694969-1 (125461902 compressed bytes), containing
images, symbols, staged stripped modules, separate debug files and diagnostics.
CI confirms four in-tree modules and six connectivity reference modules;
rebuilding does not authorize installing or hot-reloading them on the live phone.

Warnings are retained in the workspace compiler-diagnostics.json:1046 compiler
warning occurrences,52 unique diagnostic lines after timestamp removal, mostly
legacy headers/drivers. None names the changed CMDQ, SELinux or WLAN source
paths. No compile/link error occurred. A text search also matched the echoed
workflow source 'except Exception as error:'; that is not a compiler failure.
This pass does not claim the entire old kernel is warning-free.

Additional ABI closure: all nine group masks read from the real stock table
at0xffffff8008e9e9f8 exactly match compiled mt6765/cmdq_engine.h constants.
Stock cmdqMdpClockOn(0xffffff80087c2efc) enables the same active engine IDs
3,4,5,6,7,8,10,11. Metadata engine IDs and engine_flag bit IDs remain distinct.
IDA now has x652_mdp_op_meta/readback/wait types, verified wait/register/port
prototypes, and the typed48-byte local wait request. Group/clock findings were
also annotated. Decompiled typed wait and PMQOS/clock/group evidence is saved
in lag_kernel_fixes_20261212/ida-*.txt.

Explicit defensive deviation for invalid input: an oversized readback result
request (>2048 values) returns EINVAL instead of stock's silent no-op. The valid
range and zero-count no-op are unchanged. File-owner and active-slot lifetime
checks also reject unsafe operations instead of reproducing dangling buffers.

Source implementation is now build-validated, not hardware-validated. PERF cap
ownership, historical RTNL stalls, graphics timing, deep idle and actual root
module activation remain on the controlled-boot validation list above.
