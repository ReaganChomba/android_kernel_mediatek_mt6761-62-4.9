#!/usr/bin/env bash
# Compile/ABI assessment only. These reference modules are NOT a deployment set.
set -euo pipefail
: "${CI_ROOT:?}" "${KERNEL_SRC:?}" "${KERNEL_OUT:?}" "${BUILD_JOBS:?}" "${TOOLCHAINS:?}"
revision=9c94c431cb4bc0b184ab525bc1619c4b35b9782e
repository=https://github.com/danya2271/kuroneko_r_mt6765.git
checkout="$CI_ROOT/connectivity-reference"
candidate="$CI_ROOT/connectivity-reference-build-only"
mkdir -p "$candidate" "$CI_ROOT/logs" "$CI_ROOT/metadata"
cat > "$candidate/NOT-FOR-DEPLOYMENT.txt" <<'NOTICE'
Pinned reference source compilation and kernel ABI assessment only.
X652 hardware callbacks, DT resource ownership, firmware and userspace contracts
must be reconciled before these modules may be considered for installation.
The resource/reset-diagnostic panic correction is narrow; it does not resolve
the separately observed WMT firmware assertion or certify working Wi-Fi.
In particular target CONSYS ops=344 bytes versus reference=512 bytes.
No vendor partition, init script, firmware or live device has been changed.
The proprietary stock fpsgo.ko implementation is NOT rebuilt by this job.
NOTICE
test -s "$KERNEL_OUT/Module.symvers"
test -s "$KERNEL_OUT/.config"
test ! -e "$checkout"
git init "$checkout"
git -C "$checkout" remote add origin "$repository"
git -C "$checkout" fetch --depth=1 --filter=blob:none origin "$revision"
git -C "$checkout" sparse-checkout init --cone
git -C "$checkout" sparse-checkout set drivers/misc/mediatek/connectivity
git -C "$checkout" checkout --detach "$revision"
test "$(git -C "$checkout" rev-parse HEAD)" = "$revision"
export CONNECTIVITY_REFERENCE="$checkout/drivers/misc/mediatek/connectivity"
export CONNECTIVITY_CANDIDATE="$candidate"
python3 "$KERNEL_SRC/scripts/x652/test_consys_resource_adapter.py" \
    --source "$CONNECTIVITY_REFERENCE"
python3 "$KERNEL_SRC/scripts/x652/test_consys_calibration.py" \
    --source "$CONNECTIVITY_REFERENCE"
python3 "$KERNEL_SRC/scripts/x652/test_wlan_reserved_x652.py" \
    --source "$CONNECTIVITY_REFERENCE"
python3 "$KERNEL_SRC/scripts/x652/test_wlan_init_x652.py" \
    --source "$CONNECTIVITY_REFERENCE"
python3 "$KERNEL_SRC/scripts/x652/test_radio_x652.py" \
    --source "$CONNECTIVITY_REFERENCE"
python3 "$KERNEL_SRC/scripts/x652/test_wlan_notifier_x652.py" \
    --source "$CONNECTIVITY_REFERENCE"
python3 "$KERNEL_SRC/scripts/x652/test_consys_thermal_x652.py" \
    --source "$CONNECTIVITY_REFERENCE"
python3 "$KERNEL_SRC/scripts/x652/adapt_consys_thermal_x652.py" \
    --source "$CONNECTIVITY_REFERENCE"
python3 "$KERNEL_SRC/scripts/x652/test_wlan_address_notifier_x652.py" \
    --source "$CONNECTIVITY_REFERENCE"
python3 "$KERNEL_SRC/scripts/x652/adapt_wlan_address_notifier_x652.py" \
    --source "$CONNECTIVITY_REFERENCE"
python3 - <<'PY'
import json, os, pathlib, shutil, subprocess, sys
source = pathlib.Path(os.environ['CONNECTIVITY_REFERENCE'])
kernel = pathlib.Path(os.environ['KERNEL_SRC'])

def replace_once(path, old, new):
    text = path.read_text()
    assert text.count(old) == 1, (str(path), old)
    path.write_text(text.replace(old, new))

# Use declarations belonging to the actual built-in providers. The reference
# headers describe a newer kernel and a three-pointer WMT bridge, while both
# selected native code and stock X652 WMT use two pointers. See the evidence
# offsets in Documentation/x652-connectivity-module-build.md.
for header in ('connectivity_build_in_adapter.h', 'wmt_build_in_adapter.h'):
    shutil.copyfile(kernel/'drivers/misc/mediatek/connectivity/common'/header,
                    source/'common'/header)
stub = source/'common/common_detect/mtk_wcn_stub_alps.c'
for old in ('static wmt_trigger_assert_cb cmb_stub_trigger_assert_cb;\n',
            'static int _mtk_wcn_cmb_stub_trigger_assert(void);\n',
            '\tcmb_stub_trigger_assert_cb = p_stub_cb->trigger_assert_cb;\n',
            '\tpbridge.trigger_assert_cb = _mtk_wcn_cmb_stub_trigger_assert;\n'):
    replace_once(stub, old, '')
text = stub.read_text()
start = text.index('#ifdef MTK_WCN_REMOVE_KERNEL_MODULE\nint mtk_wcn_cmb_stub_trigger_assert(void)')
end = text.index('\n#ifndef MTK_WCN_REMOVE_KERNEL_MODULE', start)
stub.write_text(text[:start] + text[end:])
replace_once(stub, '\tstruct wmt_platform_bridge pbridge;', '''\tstruct wmt_platform_bridge pbridge;

\tBUILD_BUG_ON(sizeof(struct _CMB_STUB_CB_) != 64);
\tBUILD_BUG_ON(offsetof(struct _CMB_STUB_CB_, deep_idle_ctrl_cb) != 32);
\tBUILD_BUG_ON(offsetof(struct _CMB_STUB_CB_, clock_fail_dump_cb) != 56);
\tBUILD_BUG_ON(sizeof(struct wmt_platform_bridge) != 16);
\tBUILD_BUG_ON(offsetof(struct wmt_platform_bridge, clock_fail_dump_cb) != 8);''')
platform = source/'common/common_main/platform/wmt_plat_alps.c'
replace_once(platform, '\tstub_cb.trigger_assert_cb = wmt_plat_assert_ctrl;\n', '')
replace_once(platform, '\tstruct _CMB_STUB_CB_ stub_cb;',
             '\tstruct _CMB_STUB_CB_ stub_cb = { 0 };')
# Retain the newer reference helper without exporting an unverified target ABI.
replace_once(platform, 'static INT32 wmt_plat_assert_ctrl(VOID)',
             'static INT32 __maybe_unused wmt_plat_assert_ctrl(VOID)')
replace_once(source/'common/common_main/linux/stp_uart.c',
             'static INT32 gDbgLevel = UART_LOG_INFO;',
             'static INT32 __maybe_unused gDbgLevel = UART_LOG_INFO;')
# Stock X652 maps only ten resources. The reference-only resource12 debug
# callback panicked on the handset; do not invent a DT bank to satisfy it.
subprocess.run([sys.executable, str(kernel/'scripts/x652/adapt_consys_x652.py'),
                '--source', str(source)], check=True)
subprocess.run([sys.executable, str(kernel/'scripts/x652/adapt_wlan_reserved_x652.py'),
                '--source', str(source)], check=True)
subprocess.run([sys.executable, str(kernel/'scripts/x652/adapt_wlan_init_x652.py'),
                '--source', str(source)], check=True)
subprocess.run([sys.executable, str(kernel/'scripts/x652/adapt_radio_x652.py'),
                '--source', str(source)], check=True)
subprocess.run([sys.executable, str(kernel/'scripts/x652/adapt_wlan_notifier_x652.py'),
                '--source', str(source)], check=True)
sdio = source/'common/common_main/linux/stp_sdio.c'
text = sdio.read_text()
start = text.rindex('static VOID stp_sdio_tx_wkr(struct work_struct *work)\n{')
prefix, worker = text[:start], text[start:]
assert worker.count('\tUINT64 ts;') == 1
assert worker.count('\tULONG nsec;') == 1
sdio.write_text(prefix + worker.replace('\tUINT64 ts;', '\tUINT64 __maybe_unused ts;')
               .replace('\tULONG nsec;', '\tULONG __maybe_unused nsec;'))
idc = source/'common/common_main/linux/wmt_idc.c'
replace_once(idc, '''\t\t\t\t\tif (gWmtIdcInfo.iit.msg_id == IPC_MSG_ID_MD_CONSYS_VERIFICATION_REQ)
\t\t\t\t\t\tgWmtIdcInfo.iit.dest_mod_id = MD_MOD_GMMGR;
\t\t\t\t\telse
\t\t\t\t\t\tgWmtIdcInfo.iit.dest_mod_id = MD_MOD_EL1;''',
'''\t\t\t\t\t/* X652 keeps the MD_MOD_EL1 destination set at init.
\t\t\t\t\t * Stock .text+0x54430 has no per-message destination rewrite. */''')
# The newer reference enables Linux external-auth WPA3 unconditionally. This
# selected native provider has neither its callback nor request API. Do not
# invent the missing cfg80211 ABI, or claim this reference-only mode preserves
# any separate stock/vendor WPA3 implementation.
cfg80211 = (kernel/'include/net/cfg80211.h').read_text()
external_auth = 'cfg80211_external_auth_request' in cfg80211
if not external_auth:
    replace_once(source/'wlan/core/gen4m/include/config.h',
                 '#define CFG_SUPPORT_WPA3\t1', '#define CFG_SUPPORT_WPA3\t0')
# OS_DIR is assigned later in this Makefile. Immediate expansion discarded
# os/linux/ and asked Kbuild for a nonexistent root gl_proc.o. Keep proc support.
replace_once(source/'wlan/core/gen4m/Makefile',
             'GL_PROC_OBJ := $(OS_DIR)gl_proc.o',
             'GL_PROC_OBJ = $(OS_DIR)gl_proc.o')
# External .ko files need their real module_init/module_exit branch. The pinned
# Makefile otherwise exports built-in wrappers but leaves this_module.init NULL.
# Keep the original behavior when the same source is built in-tree.
replace_once(source/'wlan/core/gen4m/Makefile',
             'ccflags-y += -DCFG_BUILT_IN_DRIVER=1',
'''ifneq ($(KBUILD_EXTMOD),)
ccflags-y += -DCFG_BUILT_IN_DRIVER=0
else
ccflags-y += -DCFG_BUILT_IN_DRIVER=1
endif''')
# External mode exposes a reference-only local helper with no call sites. Keep
# its implementation and regulatory behavior without weakening -Werror.
replace_once(source/'wlan/core/gen4m/os/linux/gl_cfg80211.c',
             'static bool mtk_is_world_regdom(const char *alpha2)',
             'static bool __maybe_unused mtk_is_world_regdom(const char *alpha2)')
gps = source/'gps/Makefile'
text = gps.read_text()
old = 'GPS_SRC_FOLDER := $(srctree)/drivers/misc/mediatek/connectivity/gps'
assert text.count(old) == 1
gps.write_text(text.replace(old, 'GPS_SRC_FOLDER := $(src)'))
fm = source/'fmradio/Makefile'
text = fm.read_text()
old = 'obj-y += $(MODULE_NAME).o'
assert text.count(old) == 1
fm.write_text(text.replace(old, 'obj-m += $(MODULE_NAME).o'))
metadata = pathlib.Path(os.environ['CI_ROOT'])/'metadata/connectivity-reference.json'
metadata.write_text(json.dumps({
    'repository': 'https://github.com/danya2271/kuroneko_r_mt6765',
    'commit': '9c94c431cb4bc0b184ab525bc1619c4b35b9782e',
    'scope': 'Reference compilation and ABI assessment; not X652 hardware integration',
    'deployment_ready': False,
    'x652_hardware_adaptations': [
        'MT6765 maps the ten stock X652 resources; no resource12 infra dump callback',
        'Checked mappings with native devres cleanup on probe failure and detach',
        'Restore WMT error/warning/info and platform info logs at existing stock default level2',
        'MT6765 has no backup/restore capability callback; preserve normal RF calibration',
        'External WLAN builds select the module initializer instead of built-in wrappers',
        'AXI consumes the native no-map Wi-Fi pool with checked eight-byte allocations',
        'Normal-NC pool preserves reference coherent-buffer semantics; stock cache policy differs',
        'Managed CSR and pool cleanup on failed AXI probe; no invented CMA DT binding',
        'Guard reset work before initialization; propagate immediate WMT probe failures',
        'Restore WLAN diagnostics under the existing per-module/class level mask',
        'GPS EMI MPU callback preserves the verified stock return-zero policy',
        'Bluetooth accepts the stock legacy assert ioctl alias (not exercised)',
        'Display and PM notifiers require adapter-ready state after successful probe',
        'Preserve native mtktswmt ownership when CONSYS has no DT thermal-provider declaration',
        'Own the IPv4 address notifier once across repeated probe/remove paths'],
    'hardware_blockers': ['Target CONSYS ops 344 bytes versus reference 512 bytes',
                          'Target mapped-resource object 88 bytes versus reference 112 bytes',
                          'Target hardware callback/lifecycle/firmware reconciliation remains required'],
    'build_only_adaptations': ['GPS uses external-module source directory',
                               'FM builds a standalone module as required by stock loader',
                               'Use actual native connectivity provider declarations',
                               'Restore stock two-pointer WMT bridge and native 64-byte CMB layout',
                               'Zero-initialize native CMB callbacks and assert boundary offsets',
                               'Mark disabled reference logging/helper variables as maybe unused',
                               'Preserve stock EL1 coexistence destination; no newer GMMGR route',
                               'Supply actual WMT core include directory to external consumers',
                               'Defer WLAN proc object path until OS_DIR is assigned'],
    'reference_wpa3_external_auth_enabled': external_auth,
    'feature_limitations': [] if external_auth else [
        'Newer reference external-auth WPA3 path unavailable in selected cfg80211; '
        'stock/vendor WPA3 equivalence is not established by this build'],
    'fpsgo_rebuilt': False}, indent=2)+'\n')
PY
git -C "$checkout" diff > "$CI_ROOT/metadata/connectivity-reference-adaptations.patch"
common="$CONNECTIVITY_REFERENCE/common"
includes="-I$common/common_main/include -I$common/common_main/linux/include -I$common/debug_utility"
includes+=" -I$common/common_main/platform/include -I$common/common_detect"
includes+=" -I$common/common_main/core/include"
includes+=" -I$common/common_detect/drv_init/inc"
symbols=()
status=0
for specification in \
    'common:wmt_drv' \
    'wlan/adaptor:wmt_chrdev_wifi' \
    'wlan/core/gen4m:wlan_drv_gen4m' \
    'bt/mt66xx/legacy:bt_drv' \
    'gps:gps_drv' \
    'fmradio:fmradio_drv'; do
    directory="${specification%%:*}"
    name="${specification#*:}"
    path="$CONNECTIVITY_REFERENCE/$directory"
    test -f "$path/Makefile"
    extra_symbols="${symbols[*]}"
    set +e
    "$CI_ROOT/make-kernel" -k -j"$BUILD_JOBS" M="$path" \
        MTK_PLATFORM=mt6765 TARGET_BOARD_PLATFORM_WMT=mt6765 \
        MTK_COMBO_CHIP=CONNAC WLAN_CHIP_ID=6765 \
        CONFIG_MTK_COMBO_WIFI_HIF=axi MTK_ANDROID_WMT=y \
        CFG_FM_CHIP=MT6631_FM CFG_FM_CHIP_ID=6631 \
        EXTRA_CFLAGS="$includes" KBUILD_EXTRA_SYMBOLS="$extra_symbols" \
        modules 2>&1 | tee "$CI_ROOT/logs/connectivity-$name.log"
    outcome=${PIPESTATUS[0]}
    set -e
    if [[ "$outcome" != 0 || ! -s "$path/$name.ko" ]]; then
        printf '%s: build failed (%s) or expected module absent\n' "$name" "$outcome" \
            >> "$candidate/BUILD-FAILURES.txt"
        status=1
        # WMT is the provider: do not fabricate a symvers to build its consumers.
        if [[ "$name" = wmt_drv ]]; then break; fi
        continue
    fi
    mkdir -p "$candidate/modules"
    cp "$path/$name.ko" "$candidate/modules/"
    cp "$path/Module.symvers" "$candidate/$name.symvers"
    symbols+=("$path/Module.symvers")
done
if [[ "$status" != 0 ]]; then
    exit "$status"
fi
cat "$KERNEL_OUT/Module.symvers" "$candidate/"*.symvers \
    > "$candidate/aggregate.Module.symvers"
python3 "$KERNEL_SRC/scripts/x652/verify_connectivity_reference.py" \
    "$candidate/modules" "$candidate/aggregate.Module.symvers" \
    "$KERNEL_OUT/include/config/kernel.release" "$candidate/abi-validation.json"

# Preserve full build outputs in CI's work area, keep DWARF separately, and
# validate both loader-facing ELF equivalence and actual import CRCs afterward.
# This changes packaging only; these reference modules remain NOT-FOR-DEPLOYMENT.
mv "$candidate/modules" "$CI_ROOT/connectivity-reference-unstripped-modules"
mv "$candidate/abi-validation.json" "$candidate/abi-validation-unstripped.json"
python3 "$KERNEL_SRC/scripts/x652/strip_modules.py" \
    --input-dir "$CI_ROOT/connectivity-reference-unstripped-modules" \
    --output-dir "$candidate/modules" \
    --debug-dir "$CI_ROOT/module-debug/connectivity-reference" \
    --objcopy "$TOOLCHAINS/aarch64/bin/aarch64-linux-android-objcopy"
python3 "$KERNEL_SRC/scripts/x652/verify_connectivity_reference.py" \
    "$candidate/modules" "$candidate/aggregate.Module.symvers" \
    "$KERNEL_OUT/include/config/kernel.release" "$candidate/abi-validation.json"
