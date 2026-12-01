# X652 LinearCharging restoration

The recovered X652 board DT selects `LinearCharging`. The donor's charger
manager accepted that name without installing an algorithm. Consequently its
primary charger could bind while the normal algorithm, current/CV programming
and periodic charger-watchdog service never ran.

`CONFIG_X652_COMPAT` now builds `x652_linear_charging.c` in the existing charger
framework. All six native manager callbacks are supplied. Initialization errors
propagate; an unsupported algorithm is rejected instead of silently succeeding.
No DT/defconfig values or removed CONFIG_TRAN_* switches are restored.

The implementation derives from the project's stock X652 `Image-elf`, SHA256
`8b6ad1bdb8c574db9f285afb3d6db68e696df2ff9350630a3b8b9efc42bcf6c5`.
Linked IDA addresses include:

| Function | Address |
|---|---|
| mtk_linear_charging_init | 0xffffff8008a1e1a0 |
| mtk_linear_charging_run | 0xffffff8008a1e3d0 |
| linear_chg_select_charging_current_limit | 0xffffff8008a1ec08 |
| set_jeita_charging_current | 0xffffff8008a1fec8 |
| change_current_by_pcb_temp | 0xffffff8008a1fbc4 |
| tran_dual_linear_adaptor_check | 0xffffff8008a20d20 |
| linear_charger_safety_check | 0xffffff8008a212d4 |
| tran_dual_linear_charger_init | 0xffffff8008a215b8 |
| linear_charger_thread_handler | 0xffffff8008a21a7c |
| pmic_get_avg_charging_current | 0xffffff800862066c |

The candidate uses native manager fields and callback types rather than stock
offsets. Stock custom data has an additional termination-current field, so
copying numeric offsets into the donor layout would select the wrong fields.
Its extended per-device private state owns the dual worker/timer; devm cleanup
is registered. The original common manager's permanent thread still lacks
hot-remove support. Driver unbinding/unloading is not certified.

The actual board properties and dual pinctrl states remain authoritative.
Adapter classification runs in the linear plug-in callback after DCP detection,
since the donor detection path lacks the OEM call. Its pinctrl, calibrated ADC
and PMIC transitions follow the recovered stock path. Existing native PMIC,
ADC and thermal providers remain in use. Native cooling ceilings and charging
permission checks also apply to the asynchronous programming path.

This restores normal default charging behavior. OEM factory aging/sysfs,
custom PCB coefficient and camera/call-state controls are not exposed by this
candidate. No generic PD/PE charging algorithm is substituted. The X652 DT does
not enable PE4.

Pre-build validation in the reconstruction workspace passed:

- Fresh x652_h627_defconfig and olddefconfig, retaining native FT8006P and
  LOG_BUF_SHIFT=22.
- Linux host syntax checking with actual native ARM64 headers/configuration.
- 2160 candidate run-state comparisons against original AArch64.
- 454 default PCB/averaged ADC comparisons, including ADC/delay ordering.
- 648 dual-safety decision/read/delay/wakeup comparisons.
- All 191 historical power comparisons in the preserved isolated harness.

The binary comparisons mock hardware calls and selected helpers; they do not
certify the complete driver, native scheduling, ADC calibration or charging.
The source evidence, test harnesses and detailed reports remain in the separate
X652 reconstruction workspace under `charging_investigation_20261201/`.
No stock binary, firmware or provisioning material is included in this commit.

A target build and subsequent controlled boot must establish registration,
sustained current/voltage/capacity behavior, watchdog/IRQ activity, cable and
thermal transitions, termination/recharge and asynchronous dual behavior.
Compilation alone is not hardware acceptance. No device is flashed by CI.
