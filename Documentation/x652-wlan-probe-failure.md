# WLAN registration failure and reset readiness

Live trial of53303a5dd (CI48764432889) passed source/archive/native import and
all six entrypoint gates. Sixteen new WLAN imports also matched the actually
loaded48ccbac57 WMT/adapter exports. Normal removal of the proven inert WLAN
and insertion of the new WLAN returned zero. WMT was never unloaded.
The new platform driver bound to18000000.wifi, confirming the reserved-pool
and CSR setup reached callback registration. This was not successful Wi-Fi:
there was no wlan0 and no successful firmware/hardware initialization.

Retained workspace `connectivity_calibration_20261211/wlan-pool-test-104639/`
contains full PC kernel/Android streams, exact hashes, state and probe delta.
WMT retained `gWifiProbed` from the earlier request while WLAN was inert. Its
registration function synchronously called the new callback. That path failed
in `wlanSetChipEcoInfo -> wlanAccessRegisterStatus`, then `glResetTrigger`
scheduled reset work before `glResetInit`, producing a __queue_work warning.
No new MPU violation or panic was observed in the probe window; the same
boot/server remained running. Wi-Fi enable was not attempted after that failure.

The original trial's observation-completed field means its bounded insertion
recorder finished; its initial fault marker set missed this WARN/reset-trigger
case. The probe delta and later analysis supersede any interpretation that the
trial passed hardware initialization. Runtime gates now include those markers.

Stock module SHA256 remains
66474b41fceb2c8d234e66d4219c670a91a34afbeb254daf59aca04651caf9fe.
REA `ev_28aad058b0cbc23f44d516da2789fbc6400739413bba15f9a407c8af36285d46`
shows stock init calls glRegisterBus at.text+0x46c20, then glResetInit at0x46c3c.
REA `ev_6660b4d3fbe4c4cbfed7095ecfe5d7db6fc582d476debc24b02c2d285ce1cb84`
retains the stock glResetTrigger body at0x8a954..0x8aad4. Its private object and
duplicate/reset guards differ; no recovered private offsets are cast onto the
reference driver. The original init order is preserved.

Explicit compatibility changes:

* A private readiness flag is published with release/acquire ordering only
  after reset context/work initialization; early reset requests fail before
  dereferencing a reset context or scheduling work. This prevents the observed
  warning, not the original register-response failure. Uninit withdraws readiness;
  this is not a claim of full reset-worker cancellation/teardown correctness.
* Honor mtk_wcn_wmt_wlan_reg's immediate-probe error. That provider installs
  callbacks before calling the probe, so unregister them on error and fail
  platform probe, allowing the native managed mappings to unwind. Successful
  bus registration alone no longer conceals this particular probe failure.
* Restore DBGLOG/DBGLOG_LIMITED and kalPrint through printk and its rate-limited
  counterpart. The existing per-module/class mask and its0x2f default remain.
  Trace/loud and raw memory-dump macros remain disabled by default; the
  reference had compiled out all diagnostics despite its proc level display.
  No hardware/register/protocol change is made to mask the response failure.

Compiled tests execute the generated init/uninit/trigger functions through early
non-NULL/NULL, initialized, duplicate and post-uninit states. Existing resource,
calibration, pool and binary ABI checks remain mandatory. Compiler/build success
does not close hardware acceptance. A clean startup sequence with WMT/adapter/
WLAN registered before the first radio request is required for the next trial;
do not hot-unload WMT or the now-active WLAN module.

## Subsequent live success and build result

Android subsequently retried Wi-Fi on the same boot, without another insmod or
an enable command from our scripts in that interval. WMT reported successful
WLAN probe at uptime23015.760, driver status became `ok`, supplicant started
and wlan0 appeared. The initiator of that enable/retry is not attributed.

Workspace `connectivity_calibration_20261211/active-wifi-111050/` retains a
120-second observation: completed association, IPv4, WLAN-bound local gateway
ping,20,393 RX packets/23,060,977 bytes,10,754 TX packets/2,660,861 bytes,
zero RX errors/one TX error, no new kernel/reset fault, unchanged boot/server.
This proves functioning Wi-Fi in this session. It does not certify cold startup,
suspend, reset, other radios or full lifecycle equivalence.

That working RAM set is WMT/adapter48ccbac57 and WLAN53303a5dd. New guard/log
source26d437fe65f86d79e4eb71d79e6670d99881b962 passed GitHub run48769030708,
archive integrity and all six actual native import/entrypoint checks; it is not
loaded over the working session. Its stripped WLAN is4,020,592 bytes versus
stock3,711,480, both without DWARF sections. Text diagnostics explain the extra
size. No vendor startup or firmware file changed; vendor module names remain
quarantined, so automatic loading/persistence is still a separate deployment
task. Preserve the working session and validate the newer candidate from a
clean startup rather than hot-replacing WMT/WLAN.
