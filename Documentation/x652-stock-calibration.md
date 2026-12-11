# X652 normal RF calibration without firmware backup/restore

The Dec10 logging build exposed the next initialization discrepancy: normal RF
calibration finishes, then the reference requests calibration-backup data which
never arrives. Coexistence control subsequently times out and firmware asserts.
The corrected reset path completes without the previous kernel NULL dereference.
These observations do not establish working Wi-Fi.

## Stock evidence

Stock vendor WMT SHA256:
`2387c0a067ddab0e065385598cd39a3bebd164d78f424681cbeca6bace208996`.

- Stock `.data+0xeb8` is a one-entry initialization script: command length5,
  event length6, with AArch64 ABS64 relocations at +0xeb8/+0xec8 to
  `.data+0x163a`/`.data+0x163f`. Bytes are `01 14 01 00 01` and
  `02 14 02 00 00 01`: normal RF calibration, matching the reference table.
- REA observation
  `ev_83d2815ab5ff4d0a39ff232c04843ea5b6d5e26410cedd219d7010534fb92dd6`
  covers the original `.text+0x2c424..0x2c504` calibration flow fragment. It turns
  the BT/Wi-Fi PALDO controls on, calls wmt_core_init_script with the above table
  and count1, checks failure and proceeds directly to PALDO-off controls on
  success. This is an identified fragment within software init, not a recovered
  full function signature or source listing.
- The previously reconstructed stock43-slot hardware ops table has no
  calibration-backup/restore capability. Its reset sequence also has no Wi-Fi
  calibration restore. Stock ELF contains the normal calibration fixture and
  coexistence strings, but lacks the new backup function/error strings and the
  static get-backup command `01 14 01 00 03` in its data sections. Absence of
  these bytes/strings is corroboration, not the sole behavioral proof.

The retained REA observation uses the existing programmatic REA service and
Android GNU AArch64 objdump through WSL; exact commands, artifact digests and
untruncated output are preserved in the workspace's connectivity_calibration_20261211.
No IDA database, stock source reconstruction or proprietary firmware was replaced.

## Interface discrepancy and correction

Pinned reference: danya2271/kuroneko_r_mt6765 at
`9c94c431cb4bc0b184ab525bc1619c4b35b9782e`, under
drivers/misc/mediatek/connectivity/common/common_main/.

Reference platform/mt6765.c registers
consys_ic_calibration_backup_restore = consys_calibration_backup_restore_support,
whose body unconditionally returns1. The shared framework therefore enables
the newer core/wmt_ic_soc.c backup/restore firmware protocol on X652.

scripts/x652/adapt_consys_x652.py now removes that MT6765 registration,
declaration and constant-return body. The real shared
mtk_consys_is_calibration_backup_restore_support() already returns0 for an absent
optional callback; no substitute function, fake structure or new configuration
switch is introduced. The private reference ops declaration remains unchanged
and all its producers/consumers still compile together.

The existing core flow consequently:

1. Runs the original normal RF calibration table on initial bring-up and reset.
2. Propagates RF calibration errors with the existing cleanup.
3. Skips the unsupported get-backup command and restore paths for this MT6765
   profile, including Wi-Fi calibration memory restoration during chip reset.

Other SoC callbacks and generic CFG_CALIBRATION_BACKUP_RESTORE support remain.
Coexistence commands, firmware, patch selection, NVRAM, regulator sequencing,
timeouts and retries are unchanged. Removing coexistence because it timed out
after the backup failure would not be justified by the stock evidence.

## Validation and acceptance

scripts/x652/test_consys_calibration.py compiles the actual reference support
getter and calibration function with provider mocks. Eight cases cover normal
and assert-flow paths, stale buffers, RF success/failure; they require exactly
one stock RF command/event script and no backup/restore. Two positive controls
with the original capability verify that the old backup/restore branches really
are selected. This is10 control-flow scenarios, not a hardware or ops-layout test.

The existing23 compiled resource lifecycle scenarios must still pass, and CI
links all six modules against real kernel exports, checks CRC/license/dependencies
and validates debug stripping. A compile pass alone does not resolve the live
firmware failure. The next controlled trial must observe normal RF completion,
absence of the backup request, coexistence acknowledgments and a real wlan0,
then Wi-Fi scan/association/recovery before radio acceptance can be claimed.
