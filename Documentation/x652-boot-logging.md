# X652 successful boot and remaining tasks, 2026-12-12

The Dec12 kernel has completed Android boot. Passive observation plus the
final snapshot at351seconds shows unchanged boot ID
6be431df-ac31-45cb-992f-12bf384ba2f5 and system_server1113. Shell root is
available. Boot partition hash remains
ea9ffebb1a175e5b5341e29acd956497c5aa95fc24654eb3e801b978f9a6e5a6.
This is boot-x652-48949694969-earlylog-data.img, kernel sourcef81dbe240.
No vendor radio files were changed during this test.

## Logo hang: diagnosed and corrected

Both captured failed Android boots run the Dec12 kernel. They reach userspace;
no panic/Oops occurs in the retained logs. ksud reaches post-fs-data and starts
/data/adb/post-fs-data.d/capture-boot-logs.sh, which waits indefinitely for
sys.boot_completed. KernelSU v0.9.5 executes that phase synchronously, while
Android init waits for ksud. This creates a circular boot dependency. The
0755 .bak copy in that same directory is also executable by KernelSU's generic
script enumerator, which does not filter by filename extension.

Native drivers/kernelsu/ksud.c explicitly uses an init exec action. Supporting
upstream source:
https://github.com/tiann/KernelSU/blob/v0.9.5/userspace/ksud/src/init_event.rs#L90
https://github.com/tiann/KernelSU/blob/v0.9.5/userspace/ksud/src/module.rs#L149

The scripts were saved on host and under
/data/adb/x652-log-hook-backup-20261212-091419/. The active hook was replaced
with a detached setsid launcher; the backup inside post-fs-data.d is now0644,
with unchanged contents. New bounded worker:/data/adb/x652-boot-capture.sh.
SHA, ownership,0755 active modes and adb_data_file labels were verified.
The actual device BusyBox includes every required applet. The launcher returns
in0.004seconds in the host lifecycle test; six storage cases and shell syntax
checks pass. The same kernel then reaches boot completion. No kernel rollback,
module replacement, vendor edit or firmware change was needed for that result.

The attempted boot-ramdisk overlay was not active: LK supplies skip_initramfs,
and Linux mounts the system partition as root. The ramdisk recorder therefore
cannot be claimed to run. I should have checked the live command line before
flashing that diagnostic overlay. Effective logging now uses the verified
KernelSU hook; do not remove skip_initramfs or change the bootloader to hide
this limitation.

## Recorder and current compatibility evidence

/data/x652-boot-logs/6be431df-ac31-45cb-992f-12bf384ba2f5 contains the successful
session. Capture began at uptime5 and finished at305.27seconds. Its kmsg stream
begins with sequence0/time0, preserving the retained earliest kernel messages.
The completed session was pulled to persistent-logs in the retest directory.
The final retained dmesg has zero panic, Oops, unsupported ioctl, bounded
transition, CHRWDT storm, glResetTrigger/MCU assertion or missing-SPM-firmware
markers. This is a bounded observation, not global hardware acceptance.

SUSFS module files are now populated, modules_update.img has become modules.img,
and module metadata reports active status. Detailed feature correctness remains
to test. Charging reports98%,28C and65000uA at near-full battery; native WMT
thermal zone reports42C. PERF requests are released(-1/-1); CPU max limits are
2.001GHz and1.5GHz rather than the old fixed400MHz second-cluster cap. These
snapshots do not certify charging endurance, thermal response or suspend.

## Connectivity status

| Component | Current evidence | Pending |
|---|---|---|
| WMT/CONSYS + Wi-Fi adapter | Four known c9 radio binaries autoload with matching hashes/ABI; Wi-Fi has association and IPv4 | Deploy separately built WMT thermal fix; cold-start/reset/coexistence and suspend tests; full stock callback/layout closure remains open |
| WLAN | Current c9 module connected; no new assertion in retained test | Rebuilt IPv4 notifier fix is staged but not installed; address changes, repeated enable/disable, sustained traffic and screen-off/resume |
| Bluetooth | bt_drv loaded; package enabled; BLE_ON;0 crash count | Full adapter enable, scan/pairing/reconnect, classic/BLE traffic and A2DP/SCO audio |
| GPS | Reconstructed candidate builds and passes ABI; prior insertion test exists | Normal vendor path absent/not loaded now; real GNSS acquisition/tracking and power tests |
| FM/MT6631 | Reconstructed candidate builds; earlier basic chip-ID/open tests passed | Normal vendor path absent/not loaded now; antenna/tuning/audio and coexistence |
| Cellular/CCCI | SIM property LOADED, network type LTE, ccci_mdinit running | Actual calls, mobile data, modem reset/reconnect and suspend validation |

The new WMT and WLAN module files are not installed: the kernel-only test
retained c9 binaries to isolate regressions. Adapter and Bluetooth new artifacts
are byte-identical to those installed. GPS/FM/FPSGO/MET remain absent from their
normal vendor paths. FPSGO/MET are performance/profiling work, not radios;
they build/pass ABI and previously passed basic insertion, but require current
kernel load/profiling/runtime validation before any persistent deployment.

## Remaining project work in priority order

1. Controlled replacement/test of the two changed WMT/WLAN modules with exact
   backups, while preserving the working radios and original firmware/init.
2. Power acceptance: unplugged idle, screen-off suspend/resume, wake sources,
   regulator/charger/thermal behavior and battery drain. Do not force SPM or
   thermal controls. Keep observing whether PERF caps release after real use.
3. Full Bluetooth, GPS, FM and cellular acceptance listed above; MET/FPSGO tests
   separately. Stock operations/resource-layout equivalence remains incomplete
   even though adapted source modules now work in several scenarios.
4. Deferred by user: camera black screen and RAW ancillary/CAL/GC5035 OTP,
   ISP/SENINF/CCU/lens stack; flashlight; speaker/audio; fingerprint settings,
   Sunwave metadata and Microtrust/userspace/secure-world acceptance.
5. Graphics/DDK/firmware contract, touch optional controls and gesture/ESD
   stress, other board sensor/SCP/audio/modem/LED/vibrator/security paths,
   complete DTBO deployment/acceptance and whole-device testing.
6. KernelSU/SUSFS detailed feature/module lifecycle and reboot acceptance.
7. Android16/GKI/new kernel/vendor and Ubuntu Touch/LK dual-boot remain a
   separate unimplemented migration. This running system is Android9/Linux4.9.

No task above is marked complete merely from compilation or absence of log
errors. This report supersedes older matrices that predate successful builds,
radio tests and the corrected boot logger.
