# X652 connectivity module rebuild and first Android boot

The stock-template image using source b63bd9e08 boots Android 9 and reaches
sys.boot_completed=1; KernelSU 0.9.5 grants the authorized ADB shell root.
The display works by user observation. This is an initial Android boot, not
complete driver acceptance. The original failed kitchen package and successful
package used the same kernel source behavior but different ramdisk/header/AVB
packaging. Those changes were tested together; no individual field is proved
the sole bootloop cause. A zero ramdisk is valid in some system-as-root flows.

## Why the radios are down

The live boot has no loaded vendor modules. WMT ready is `no`, /dev/wmtdetect
and radio nodes are absent, and WMT launcher/loader services wait/retry. The
stock modules all require module_layout CRC cfb5afd8; the new kernel exports
9c6ca887. module_layout is checked independently of ordinary undefined imports.
The prior quick ordinary-import comparison omitted that mandatory record.

Further native-import mismatches exist: WMT93, WLAN109, Wi-Fi adaptor10, BT14,
GPS17 and FM17. FPSGO's ordinary imports match but its module_layout does not.
All live module hashes agree with the retained stock originals. Native4.9
ignores the release prefix when module CRCs exist, so the trailing-plus release
difference alone must not be presented as the rejection reason.

Early module-loader diagnostics had scrolled out before collection. The retained
kernel window was42–354s, with no panic/Oops signature but many XGF warnings.
The static ABI incompatibilities and live absence/readiness are established;
an exact retained insmod error from this boot is not claimed.

The vendor init filenames/order already match the target. Keep those scripts,
firmware, calibration paths, HALs and userspace services. Rebuild the module
family for the exact kernel/config/toolchain, rather than changing CRC values,
vermagic, or disabling module validation. Replacement is limited to the actual
validated .ko files; no whole-vendor replacement is required.

## Reproducible reference compilation stage

The kernel repository contains only the native built-in connectivity adapters,
not complete standalone WMT/WLAN/BT/GPS/FM implementations. Earlier recovered
X652 hardware models remain authoritative. The existing reference work identified
danya2271/kuroneko_r_mt6765 at9c94c431cb4bc0b184ab525bc1619c4b35b9782e.
The CI script fetches only that immutable connectivity subtree into a separate
reference checkout and builds against the just-built kernel output.

`scripts/x652/build_connectivity_reference.sh` builds WMT before its consumers,
and the WLAN adaptor before WLAN, passing actual generated symbol tables.
GPS's source-root variable and FM's standalone obj-m selection are build linkage
adaptations; exact diffs are retained. No hardware register/protocol/callback code
is substituted into the integrated kernel by this assessment stage. The selected
CONNAC/AXI/6765 and MT6631 FM flags come from the native build and stock selections;
they do not settle the remaining ADIE, firmware or power-sequence questions.

`verify_connectivity_reference.py` checks all six expected ELF modules, matching
release/build metadata, the mandatory module_layout record, every imported CRC,
provider availability and GPL-only import restrictions against the aggregate
kernel/provider Module.symvers. Missing WMT never receives a fabricated symbol
table so downstream builds can appear successful.

The workflow uses its existing pinned Clang6.0.2/GCC4.9 and Ubuntu22.04 environment,
adding python3-pyelftools for actual ELF inspection. Candidate files and failures
are archived separately as `connectivity-reference-build-only`, with an explicit
NOT-FOR-DEPLOYMENT notice. Build and ABI success are not hardware acceptance.

## Target adaptation still required

The target CONSYS ops object is344 bytes/43 pointer slots, versus512 bytes/64
in the reference. Target resource storage is88 bytes/11 slots, versus112 bytes/14.
Callbacks inserted in the reference shift chip-ID, EMI and later offsets. Review
all producer/consumer declarations and actual X652 callback behavior; do not cast
the objects or index the target using reference ordinals. A coherently rebuilt
private internal table need not preserve a binary layout that no external
consumer uses, but that ownership must be established and all callers rebuilt.

The reconstructed regulator/reset/clock/EMI and logging behavior must be carried
into a documented target adaptation before any reference module is eligible for
installation. Preserve firmware/user interfaces and original init property/node
contracts. Load acceptance, radio firmware bring-up, coexistence, suspend and
power handling need controlled tests of the adapted module family.

FPSGO is separate and proprietary. No matching rebuilt estimator is supplied by
this source. The built-in xgf_qudeq_enter already returns0 when its estimator
pointer is NULL, but previously emitted WARN_ON every frame. WARN_ON_ONCE keeps
the diagnostic and identical fallback/callback behavior while avoiding repeated
stack dumps that erase the useful early log. It does not implement the estimator
or bypass its module ABI. A matching source or separately proven private-interface
compatibility remains necessary to restore that optional performance algorithm.

No module has been installed, force-loaded or hot-patched by this work. The
boot-tested branch and working boot backup remain the fallback.

## First reference build: verified native callback boundary

Run 46831626349 passed the kernel, DT and in-tree module checks, then failed
the separate reference WMT compilation. The newer reference header included
linux/sched/clock.h and mtk-clkbuf-bridge.h, which do not describe this selected
4.9 provider. Consumers now use the actual native connectivity adapter header,
without adding artificial headers or replacing the built-in implementations.

Stock wmt_drv.ko SHA256 is
2387c0a067ddab0e065385598cd39a3bebd164d78f424681cbeca6bace208996.
REA inspect_kernel_module evidence
ev_802bf0d21b73eb6ba397a5f581b0029a36ec737b65c2cbe70219b633bd0f27ac
establishes its ELF/module facts. REA's configured Windows objdump cannot
disassemble AArch64; the existing Android binutils 2.27 objdump under WSL was
used as the disassembly fallback, with relocations retained locally. No IDA
database was opened, replaced or closed by this inspection.

In the stock module's .text (section-relative addresses):

* mtk_wcn_cmb_stub_reg at 0x1bbc checks size 0x40 at 0x1bf0.
* It reads aif/function/thermal at offsets 8/16/24, deep-idle at 32
  (0x1c7c), reset at 40 (0x1c94), and clock-failure at 56 (0x1cbc).
* At 0x1cc0 and 0x1ce8 it writes just two bridge callbacks, to stack offsets
  8 and 16. It passes sp+8 to wmt_export_platform_bridge_register at 0x1cec.
  Relocations identify callbacks at .text+0x1d74 and .text+0x1dd8.
* wmt_plat_init at 0x5c3c sets the same 64-byte registration size at 0x5d04
  through 0x5d10. The native CMB header's optional AUTOK slot explains the
  otherwise unused offset 48; it is not a trigger-assert callback.

This agrees with the selected native CMB header and two-pointer bridge
implementation. The reference three-pointer bridge and trigger_assert_cb
registration would shift the clock-failure pointer across the kernel boundary.
The isolated reference build now restores the native declarations and removes
that newer bridge-only route from its producer and consumer together. Internal
WMT assertion handling remains present. CMB storage is initialized and compile
time assertions check its size, deep-idle/clock offsets, and the bridge size
and clock offset. This does not establish the rest of the reference hardware
implementation as X652-compatible.

The reference UART logging macros expand to no-ops, leaving gDbgLevel unused.
It is marked __maybe_unused, as is the retained newer assertion helper after
removing its unsupported bridge route. Interface errors remain fatal.

## Second reference build: coexistence destination

Run46890320040 again passed kernel, DT and in-tree module validation. WMT
compilation passed the prior callback/header boundaries and reached diagnostics
plus the newer MD_MOD_GMMGR route, absent from the selected CCCI destination
table. Stock wmt_idc_init at .text+0x54040 initializes source0x80000003 and
destination5 (native AP_MOD_WMT and MD_MOD_EL1), with its combined store at
0x5408c. The complete stock wmt_idc_msg_to_lte_handing body at0x54430..0x547f0
updates msg_id at ILM offset12 (0x546b4), then sends at0x546b8. It never rewrites
the destination at offset4. Therefore the reference-only per-message GMMGR/EL1
destination switch is removed; the evidenced initialization remains unchanged.
No guessed modem ID or compatibility alias is introduced.

REA command evidence, generated with the existing package and a direct WSL
objdump adapter without changing the IDA session:

* CMB registration: ev_144e189c7050cadcb4057fc5b6c8e89e447ca7a52caf9659de09c44004a8c5ce.
* Platform init: ev_eab0a2f911847d310e2084bb517e7b3fc57107cdb4347fcb39f7ed3b54c1d549.
* IDC init: ev_894af947ce4252edd0a67484e7a05b30cf3869c945e861869ecc237a4373192e.
* IDC outbound: ev_cf85480e1c5912f95fd4697b42728a4214d15e6bbbdcad09b2d153bde2d65ca0.

All four observations exited0, without truncation or artifact hash changes.
The initial Windows owned-process launcher failed with exit127; that failed
observation is preserved separately and is not code evidence. The direct
execFile adapter preserves actual arguments, bounded output and timeouts.

Four MT6765 dump temporaries and two SDIO diagnostic timestamp temporaries are
annotated __maybe_unused because the reference log macros discard their uses.
The volatile register reads remain in place; no diagnostic read side effects,
hardware constants or transfer behavior are removed to obtain compilation.

## Third reference build: WLAN feature and GPS header boundaries

Run46892601505 passed the native kernel/DT gates and advanced through WMT,
Wi-Fi adaptor, Bluetooth and FM module linking. GPS needs the actual reference
common_main/core/include directory for wmt_core.h; that directory is added to
the external-consumer search paths without copying a guessed header.

The newer WLAN reference unconditionally enables CFG_SUPPORT_WPA3 and its
cfg80211 external-auth callback. The selected native cfg80211 has neither
that callback/parameter structure nor cfg80211_external_auth_request, and the
stock kallsyms has no named external-auth provider. No new framework members,
placeholder types or request stubs are invented. In this quarantined reference
assessment only, that newer feature is disabled when the actual provider header
lacks its request API, and the decision is recorded in build metadata. The
kernel defconfig and existing native WLAN framework are unchanged.

This does not prove that the stock driver lacks every possible vendor WPA3
mechanism or certify stock feature equivalence. Such equivalence remains an
explicit deployment blocker; compile-only candidates do not restore that feature.

Run46895962813 then linked WMT, Wi-Fi adaptor, Bluetooth, GPS and FM. WLAN's
remaining failure was a reference Makefile path: GL_PROC_OBJ used immediate
expansion before OS_DIR was assigned and requested nonexistent root gl_proc.o.
Deferred expansion preserves the intended os/linux/gl_proc.o and its proc
interface; the component is not dropped from the module to obtain a successful
build. No new C compiler or native kernel errors were reported in that run.

Source20ea0868f passed CI46899770712 after this path correction. Source37e463018
then added the stock-reconstructed AW3644 backend and passed CI46902013117.
Both runs pass all six real reference ELF/kernel ABI checks. The latter artifact
is x652-kernel-46902013117-1, id15618355212, GitHub digest
sha256:3b3f86bf1599d859bf7c4ffb5259635de696cdc0246290dab5134a31f869c162.
Reference archives remain NOT-FOR-DEPLOYMENT; target hardware, firmware and
feature equivalence are still separate gates. The AW3644 offline comparisons
and target compilation do not establish illumination on the handset.
