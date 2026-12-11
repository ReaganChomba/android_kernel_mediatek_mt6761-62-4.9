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
