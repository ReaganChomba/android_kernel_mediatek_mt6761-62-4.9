# External WLAN registration rather than built-in wrappers

The clean-boot calibration build48ccbac57 completes normal RF calibration and
coexistence without the previous backup timeout/firmware assertion. Wi-Fi then
fails in wmt_func_wifi_on with a NULL mtk_wcn_wlan_probe callback. The loaded
WLAN object has no platform driver registered under /sys/bus/platform/drivers/wlan.

## Proven discrepancy

Pinned reference danya2271/kuroneko_r_mt6765 at
9c94c431cb4bc0b184ab525bc1619c4b35b9782e unconditionally sets
`ccflags-y += -DCFG_BUILT_IN_DRIVER=1` in wlan/core/gen4m/Makefile.
With AXI selected, os/linux/gl_init.c consequently exports
mtk_wcn_wlan_gen4_init/exit wrappers instead of selecting
module_init(initWlan)/module_exit(exitWlan).

The actual generated wlan_drv_gen4m.ko contains those built-in wrappers, has no
init_module or cleanup_module, and was accepted by Linux without invoking WLAN
initialization. Successful insmod did not establish a registered driver. The
previous ELF/import-CRC gate missed this distinction.

Stock vendor wlan_drv_gen4m.ko has a real init_module at .text+0x467e8
(1236 bytes) and cleanup_module at +0x46cbc (448 bytes). These are original ELF
symbol facts, not proposed source signatures or reconstructed driver bodies.

## Integration correction

scripts/x652/build_connectivity_reference.sh now adapts the pinned Makefile:
external KBUILD_EXTMOD selects CFG_BUILT_IN_DRIVER=0, while an in-tree build
retains1. No global X652 defconfig option, callback structure, native kernel
framework or hardware implementation is replaced.

The other uses of CFG_BUILT_IN_DRIVER were audited. The external logging path's
get_logtoomuch_enable()/set_logtoomuch_enable(int) signatures match the actual
native header and exports. The external single-SKU branch defines an unused
local mtk_is_world_regdom helper; it is marked __maybe_unused, preserving its
body and the warnings-as-errors policy.

The existing module initializer can now run initWlan -> glRegisterBus -> platform
driver registration. A matching DT device reaches mtk_axi_probe, which uses the
existing mtk_wcn_wmt_wlan_reg interface to install hifAxiProbe/Remove and its
other callbacks. This restores the intended registration path rather than
inventing a callback or invoking an exported built-in wrapper from userspace.

verify_connectivity_reference.py now requires each of the six selected hardware
modules to contain defined init_module/cleanup_module functions and actual
AArch64 ABS64 references to them inside __this_module. Section-symbol/addend
relocations are resolved as well as named-symbol relocations. No numeric struct
module field offset is guessed; the actual native module_layout CRC gate remains.

## Validation boundary

Running the new gate on the real previous candidate rejects WLAN's two missing
registered entrypoints and confirms both entrypoints for the other five modules.
The full source adaptation applies to a fresh pinned checkout. New CI must link
and inspect the corrected objects and recheck import CRCs and debug stripping.
Live registration, firmware loading, wlan0, association and data transfer remain
separate acceptance gates.

The separate hot-reload experiment exposed retained IRQ ownership and a
CONNSYS EMI violation storm. WMT must not be hot-unloaded/reloaded for another
trial until teardown ownership is corrected. A fresh boot was used for the
calibration result described above. Bluetooth is intentionally disabled by the
user through pm; identify and re-enable its package when Bluetooth work starts.
