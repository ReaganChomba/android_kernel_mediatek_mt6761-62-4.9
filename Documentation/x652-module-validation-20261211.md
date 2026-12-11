# Module validation checkpoint: 2026-12-11

Source branch: x652/performance-radio-20261211.

* fe9a6a3b3: FPSGO/MET integration and stock GPS/BT contracts.
  Full build: https://github.com/ReaganChomba/android_kernel_mediatek_mt6761-62-4.9/actions/runs/48783275523
* c9d6fc713: WLAN display/PM adapter-readiness correction.
  Full build: https://github.com/ReaganChomba/android_kernel_mediatek_mt6761-62-4.9/actions/runs/48805711383

Both builds passed configuration, kernel, DTB/DTBO, in-tree modules and external
connectivity compilation/ABI checks. Assigned configuration values were retained,
apart from the intentional firmware-directory path. No TRAN symbols reappeared.
The two new performance selections remain modules. All six latest connectivity
artifacts passed local checks against the accepted running native symbol table.

FPSGO and MET also passed real import CRC checks against that running kernel:
10 and 143 imports, including module_layout=9c6ca887. They have real registered
initializers, intentionally absent exits, no imported debug sections, and no
duplicate native exports. Stripped sizes: FPSGO8120bytes, MET817000bytes.
Their hashes are identical between the two successful CI builds:

```
fpsgo.ko 3a26fe025bfbae9d4cbc7b8cc76ccde0029e82fc6e48a8fcd60ec550b60ffd69
met.ko   ec2dd17a7da772154ebb5a6461cc3a790163e2d6f990eb6b2da9e0d0e7cd980c
```

## Live results

Kernel/boot partition were unchanged. Current boot at test time:
11e8c9b8-7464-4728-91d1-1bf24543dbf4; system_server1283.

| Component | Observed result | Acceptance still open |
|---|---|---|
| FPSGO | Normal insmod,60seconds stable,native framework enabled | Real callback/performance and stress measurements |
| MET | Normal insmod,60seconds stable,/dev/met,run=-1,4MiB SSPM buffer | Active metrics and firmware profiling; complete stock metric equivalence |
| Bluetooth | AdapterON,stable after normal reload | Discovery,pairing,HFP/A2DP,suspend/coexistence |
| Corrected GPS | Normal insertion,45seconds stable idle | HAL permissions,firmware/EMI loading,satellite fix |
| FM | Normal insertion and read-only open/ioctls:chip0x6631,powered0 | RF,tuning,RDS and audio |
| Corrected WLAN | Association,IPv4,100second enable and120second traffic observation,no new kernel/reset fault | High latency/TX errors,physical display transitions,suspend/reset endurance |

WLAN's traffic observation recorded1789RX/1144TX packets,
1450477RX/245946TX bytes,0new RX errors and11new TX errors. Early pings lost
2/3 and1/10 packets. The final3/3replies had0%loss but653–2612ms RTT.
Do not describe this as clean link-performance acceptance.

The saved panic was an actual NULL-adapter access on screen POWERDOWN. Both
synthetic sleep and numeric power-key attempts after the fix left Android Awake
and produced no new display transition. They neither reproduce nor validate the
physical screen-off path. The96compiled lifecycle cases verify the source guard;
hardware display/suspend acceptance remains separate.

## Regression and evidence

Windows/Linux host tests passed550stock-derived estimator fixtures,19MET table
fields and24SSPM start/stop pairs. GPS policy test passed34compiled calls. WLAN
notifier test passed96state combinations plus malformed-payload/force-monitor
cases. Existing191PMIC and30WMT/CONSYS comparisons reran without regressions.

Workspace evidence is under module_reconstruction_20261211 and
connectivity_calibration_20261211. Principal records:
fpsgo-test-144516,met-test-144735,gps_drv-test-144912,fm-readonly-145245,
wifi-test-145825,wifi-enable-150015,active-wifi-150623 and
unexpected-reboot-143414. No original binary was copied into the kernel repo.

All eight stock module names were present at the final checkpoint. Loading was
temporary; quarantined vendor filenames and startup scripts were not restored.
No partition was flashed, module forced, CRC rewritten or reboot requested.
FPSGO/MET intentionally remain resident until reboot because native callback
unregistration is unsynchronized. Do not hot-unload WMT or active WLAN.
