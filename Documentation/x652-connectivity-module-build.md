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
