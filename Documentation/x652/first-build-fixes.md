# Fixes from the first X652 CI compilation

The 2026-12-01 run `46578650383`, attempt 2, built kernel commit
`9dd0cb054ded77c65d3bc8dad6dedf8025632242`. Its environment, toolchain, firmware
and assigned-defconfig audits passed. Compilation stopped in GC5035 OTP code.
These changes correct that native header dependency and the GPU pointer/API
mismatch independently identified in the same compiler log.

## GC5035 OTP

`gc5035_otp_native.c` now includes `linux/bug.h`, the selected Linux 4.9 provider
of `BUILD_BUG_ON_ZERO`. This preserves `ARRAY_SIZE` and its native array-type
checking rather than replacing it or disabling compiler errors. The source body,
register values, OTP checksums, gains, delays and reconstructed state are intact.
The original reconstruction capsules are unchanged.

The follow-up target run46581896203 compiled and linked the recovered OTP
subtree, then exposed another missing native header in `native_feature.c`.
That translation unit now includes `linux/ratelimit.h`, the provider of
`DEFINE_RATELIMIT_STATE` and `__ratelimit` used by `pr_warn_ratelimited`.
The diagnostic remains rate limited and unknown sensor features still return
`ERROR_SENSOR_FEATURE_NOT_IMPLEMENT`; no feature is falsely reported supported.

Run46582882741 passed the camera dispatcher and progressed to the display
subtree. `x652_lcm_state.c` now includes `linux/compiler.h` before `linux/export.h`
so that modversion exports have the native `__visible`/`__used` definitions.
The three shared scalar definitions and their GPL exports are unchanged.

Run46584554113 compiled and linked the LCM, MT6357 and Microtrust subtrees. It
stopped on unused USB VBUS helper functions with X652's Type-C options disabled.
The deferred VBUS worker, scheduler and on/off wrappers in `usb20_host.c` are now
defined only with both `CONFIG_MTK_USB_TYPEC` and `CONFIG_TCPC_CLASS`, matching
their sole caller `otg_tcp_notifier_call`. The native `_set_vbus` and IDDIG/OTG
paths remain defined. No Type-C hardware option or warning suppression is added.

Run46585764800 passed USB compilation and reached the final `vmlinux` link.
All six selected `SensorInit` definitions were absent from the link because
the X652 project Makefile depended on `project_drv`, a parent-local variable
that is not exported to recursive Kbuild. The project now derives its own
sensor subdirectories from `CONFIG_CUSTOM_KERNEL_IMGSENSOR`, restricted to
drivers with a Makefile in this project. This retains configured sensor order
and both MAIN2 alternatives without compiling arbitrary unselected drivers or
duplicating common/platform fallback drivers. The implementations/registry
entries are preserved; no replacement SensorInit stub is introduced.

`python3 scripts/x652/check_camera_kbuild.py` exercises the actual project
Makefile with GNU make in a fresh process. It verifies all six directories,
configured order, independence from parent-local variables, subset selection,
common/platform fallback boundaries and each selected implementation's local
object/registration definition. These checks passed; they are not a substitute
for compiling the newly reached sensor wrappers and linking `vmlinux`.

## GPU native interface adaptation

The actual selected Services framework has:

- `PVRSRV_DATA.psDeviceNodeList` as a list head (`pvrsrv.h`).
- `PVRSRV_DEVICE_NODE.psNext` as the next node (`device.h`).
- `PVRSRVDeviceCreate` inserting nodes with
  `List_PVRSRV_DEVICE_NODE_InsertTail` (`services/server/common/pvrsrv.c`).
- Device-node pointer arguments for clock-speed, power-state and power-lock
  operations (`services/server/include/power.h` and `common/power.c`).

The platform helper previously indexed the list head as an array and retained a
cached integer index for legacy DVFS operations. It now traverses the actual
native list, still selecting the first configured node, and returns a borrowed
node pointer. It tolerates absent Services and an empty/unconfigured list.
No ownership transfer, raw target stride or pointer cast is introduced.

`MTKDoGpuDVFS` passes that node to the pre/post frequency callbacks, power-state
query and timing writeback. The optional `MTK_CAL_POWER_INDEX` branch likewise
uses a node for its query and every power-lock/unlock path, and returns without
using the state if its query fails. This optional branch is not enabled by the
selected generated DDK configuration; its target compilation is a separate gate.

Frequency limits, OPP selection, `PVRSRV_ERROR_RETRY` behavior, callback ordering,
clock/voltage policy and the hardware APM register write sequence are preserved.
Existing initialization/teardown serialization still owns node lifetime; this
change does not establish full Services removal/concurrency correctness.

The historical config text remains `rgx doma m1.9ED4940716`; the selected
`m1.10ED5130912` implementation is retained in accordance with the saved stock
binary, firmware and runtime release evidence. No DDK version is relabeled.

## GPU diagnostics

Ten APM debug messages now use `%p` for their pointer arguments instead of `%x`.
Four already-formatted debug buffers are emitted through a literal `%s` format,
preventing their contents from becoming another format string. Three separate
no-argument trace-template formatting calls are deliberately left for semantic
review: replacing their format interpretation with a string copy could change
handling of escaped percent characters.

Unrelated scheduler/per-CPU header diagnostics and unused legacy GPU branches
are not suppressed. Compiler error/warning settings are unchanged.

## Validation

Local host checks compiled and executed the actual updated lookup and legacy
DVFS helper bodies using mock providers. They exercise noncontiguous list nodes,
absent Services/empty lists, first configured-node selection, powered/off paths,
retry/failure behavior and frequency limits. The mock records assert that each
provider receives the expected node and that callback ordering is preserved.
These are behavioral fixtures, not native structure-layout or hardware tests.

Source comparisons verify that the OTP change consists solely of its include,
that the APM register-write sequence is unchanged, and that no cached-index,
array-walk or parameterless power-lock call remains in this platform file.
`git diff --check` passed. Local AArch64 compilation was unavailable because WSL
failed to start with `Wsl/Service/CreateInstance/CreateVm/HCS/ERROR_NOT_SUPPORTED`.
GitHub Actions target compilation is required before declaring the build fixed.

Run46581896203 compiled both GPU objects without the four index/pointer, ten
pointer-format or four preformatted-buffer diagnostics. Its remaining 1041
warnings include the documented three trace-template and repeated header
diagnostics. The subsequent ratelimit include still needs a follow-up build.

Boot, GPU firmware/userspace compatibility, peripheral acceptance and rebuilding
external vendor modules remain separate requirements after a complete build.
