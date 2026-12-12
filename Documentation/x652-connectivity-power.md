# X652 connectivity power checkpoint, 2026-12-12

This is a bounded power compatibility pass, not full suspend acceptance.
Workspace evidence: connectivity_power_20261212/*.json and the unchanged
stock Image-elf/kallsyms inputs. No phone settings, partitions or modules were
changed; no live WMT/WLAN unload was attempted.

## Thermal registration correction

The selected native thermal implementation already registers mtktswmt in
drivers/misc/mediatek/thermal/common/thermal_zones/mtk_ts_wmt.c. Its temperature
path consumes the native CMB callback; the running zone reports40000mC and
/proc/driver/thermal/tzwmt retains its trips/cooling configuration.

The pinned connectivity reference separately calls
devm_thermal_zone_of_sensor_register despite the recovered CONSYS node having
no #thermal-sensor-cells declaration or DT thermal-zone consumer. That attempt
returns ENODEV; it does not establish absence of native thermal protection.

scripts/x652/adapt_consys_thermal_x652.py now gates that optional OF registration
on the provider declaration. Native X652 ownership remains intact, and a board
with an explicit provider retains the reference registration/error behavior.
No trip values, regulators, temperature conversion, thermal governor, DT values
or Kconfig selections are changed. build_connectivity_reference.sh applies and
records the adaptation against the existing immutable reference:
danya2271/kuroneko_r_mt6765 commit9c94c431cb4bc0b184ab525bc1619c4b35b9782e,
drivers/misc/mediatek/connectivity/common/common_main/platform/mtk_wcn_consys_hw.c.

## Wake IRQ warnings are also present in stock's implementation

Live IRQ232 is MT_SYSIRQ hwirq267/BTIF_WAKEUP_IRQ; IRQ234 is MT_SYSIRQ
hwirq270/CONN_LOG_IRQ. They have recorded interrupts. The native MT_SYSIRQ
chip lacks irq_set_wake and IRQCHIP_SKIP_SET_WAKE, so enable_irq_wake returns
ENXIO through kernel/irq/manage.c. This is not a missing request_irq or invented
DT IRQ mapping.

Stock binary verification, using the existing saved ELF address mapping:

- mtk_sysirq_domain_alloc at0xffffff800844c784 references the chip at
  0xffffff80097793c0 through ADRP/ADD and passes it to domain registration.
- The real chip name pointer identifies MT_SYSIRQ. The irq_set_irq_wake
  disassembly establishes its callback offset0x70 and flags offset0x108;
  both values are zero in the stock object. include/linux/irq.h independently
  agrees with those member offsets.
- irq_set_irq_wake at0xffffff8008127488 tests flag bit4, then the callback;
  the missing callback returns -6, matching the native implementation.

Consequently no global IRQ-chip flag, fake success callback, guessed wake
register or connectivity IRQ mapping was added. SPM's MT6765 definitions have
CONN2AP/CONN_WDT wake-source bits; actual deep-suspend wake behavior still
requires controlled hardware testing. Generic enable_irq_wake success cannot
be substituted for that test. IDA MCP was unavailable during this pass;
stock evidence was obtained from actual ELF bytes and Capstone disassembly.

## Live power observations

Boot6481d0a8-af72-4826-be86-c012023f85bd: battery status Charging, capacity78%,
reported current237000uA, voltage4166000uV, temperature370tenthsC, USB online.
No CHRWDT IRQ/0x400 storm was found; a single retained0x91a=0x40 interrupt is
not the prior watchdog flood.

DP/SODI/SODI3 are enabled but their entry counts were zero. BY_SSR blockers
were recorded; Android was Awake with displayON and USB power/suspend blockers.
The resource-request readout identifies SSUSB and MSDC holding all resources
(mask0x44), with AUDIO additionally holding DRAM(mask0x4c). The CONN user bit
is clear in these masks: connectivity is not the current all-resource requester.
These requests must not be forcibly cleared during USB/storage activity.
This snapshot does not prove deep-idle operation. No SPM FIRMWARE IS NOT READY
message was present in the retained log, but that alone does not certify the
secure firmware status. MT6765 queries that status through an SMC; no arbitrary
firmware, wake mask or idle bypass was installed.

## Validation and remaining work

-5 compiled cases exercise the actual adapted function: no node, native-only
  node, explicit OF provider success, ENODEV and EPROBE_DEFER behavior.
  Idempotence and preservation of unrelated reference source also pass.
-23 resource-lifecycle scenarios pass using freshly retrieved immutable
  reference files; mutated/already-adapted input is rejected as designed.
  An initial test accidentally supplied already-adapted input and correctly
  failed its input guard; the pristine rerun passed. Not a driver regression.
-191 original-AArch64 PMIC comparisons and25+5 WMT/CONSYS comparisons pass.
-Existing MET19-slot/48 SSPM scenarios pass. git diff --check passes.

The host-test logger initially discarded its arguments, producing an unused
variable warning; the harness was corrected to retain compile-time printf
argument checking. No production code was changed for that warning.

No new full kernel/module build or on-device insertion was performed in this
pass. The corrected module must be rebuilt before the warning changes on the
phone. Screen-off/suspend/resume, connectivity wake, thermal reading under load,
and reset/coexistence remain hardware checks. Yesterday's RTNL/reset stall is
still open and independent of this optional thermal-registration correction.
