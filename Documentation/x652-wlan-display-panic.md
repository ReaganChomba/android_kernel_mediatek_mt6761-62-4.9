# WLAN display notifier after an unsuccessful probe

The user's 2026-12-11 reboot was a kernel panic. Pstore was preserved under
workspace `module_reconstruction_20261211/unexpected-reboot-143414/`.
The subsequent Wi-Fi-enable attempt never executed: its preflight found ADB
disconnected, so it cannot be described as the triggering action.

At previous-boot uptime769.058549, `HwBinder:401_2` received screen POWERDOWN.
The preceding log is `kalPerMonDisable`. Fault:

```
Internal error: Accessing user space memory outside uaccess.h routines
PC: wlan_fb_notifier_callback+0x258/0x3f8 [wlan_drv_gen4m]
LR: wlan_fb_notifier_callback+0x24c/0x3f8 [wlan_drv_gen4m]
x20: 0x00000000000d6058
```

The exact26d437fe6 CI artifact and its separate DWARF identify ELF.text+0x5f8f4
as test_bit, inlined from gl_kal.c:7502 (kalPerMonDisable). Disassembly adds
0xd6058 to the adapter pointer then loads through that result. The low fault
address establishes a NULL adapter, rather than a speculative structure offset.

The pinned reference registers its framebuffer/PM notifiers in initWlan against
the long-lived wiphy GLUE_INFO. That object can exist while prAdapter is NULL
after unsuccessful probe or WLAN off. wlanProbe publishes its existing
u4ReadyFlag only after adapter configuration and performance-timer initialization;
removal clears readiness before teardown. The callbacks previously checked the
GLUE_INFO pointer and halt state, without checking adapter readiness.

`adapt_wlan_notifier_x652.py` adds those readiness/adapter checks under the
existing halt semaphore in both framebuffer and PM callbacks. It also rejects
NULL framebuffer event payloads. Registered callbacks remain available for a
later successful probe. Ready-state behavior, force-monitor handling, notifier
ordering and firmware protocols are preserved. This is an explicit lifetime
adaptation of the pinned reference, not a claim of recovered stock code.

The executable host regression compiles both actual adapted callbacks with
mocked lock and monitor providers:96state combinations plus malformed payload
and forced-monitor cases. Every return checks lock balance. The panic case
(GLUE_INFO present, readiness0, adapterNULL, nonhalted) is included.

```
python3 scripts/x652/test_wlan_notifier_x652.py --source /pinned/connectivity
```

Do not hot-unload an active WLAN/WMT set to test this fix. Rebuild and validate
the normal module ABI, then use a clean baseline. A passing compile/mock test
does not establish successful Wi-Fi probing or suspend/resume on hardware.
Bluetooth was restored separately, with WLAN left unloaded after the panic.
