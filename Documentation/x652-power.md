# X652 power event bridge, 2026-12-12

The vendor pnpmgr process runs on the rebuilt kernel, but /dev/pnpmgr and
/sys/power/pnpmgr were absent. Live boot logs independently show
ActivityManagerService failing to open activity/foreground, InputMethodManager
failing to update ime, and MWN failing to open mwn. These are real missing
interfaces, not evidence that the daemon or CPU-frequency framework is absent.

## Implemented interface

kernel/power/x652_pnpmgr.c restores the stock event bridge. It registers the
pnpmgr character class/device and these attributes under the existing power
kobject, before Android init runs:

| Group | Attributes |
|---|---|
| /sys/power/pnpmgr | state, install, mwn |
| /sys/power/pnpmgr/ams | activity, process, process_list, adj, foreground, foreground_list, usage, ime |

Attributes start with stock0644 permissions. The unchanged vendor init script
already owns their0664 root:system policy. Stock initial values and textual
formats are retained, including the lack of trailing newline in most reads.
The process and foreground/adj queues hold512 events. The adj and foreground
views consume the SAME queue; their score fields have distinct observed
positions. Queue reads consume one event, not a snapshot of all events.

The only implemented character ioctl is0xc0046b1a, encoded _IOWR('k',26,int).
Its input is a PID in the first int. It returns up to511 thread IDs, copying
only count*4 bytes, with return0 rather than a thread count. The caller must
provide an adequate buffer despite the encoded size4. Stock wrong-magic
EINVAL, other-k-magic no-op and absence of compat_ioctl are retained.

This bridge supplies events to the original vendor userspace. It does NOT set
CPU/GPU frequencies, override thermal limits, change charging currents, create
a substitute power policy or prove improved battery life. Native task/RCU,
device, sysfs, locking and ownership APIs are used instead of stock offsets.

## Evidence and configuration

Primary input: X652 Image-elf SHA256
8b6ad1bdb8c574db9f285afb3d6db68e696df2ff9350630a3b8b9efc42bcf6c5.

| Stock implementation | Linked address |
|---|---|
| pnpmgr_init | 0xffffff800922f7a4 |
| pnp_ioctl | 0xffffff800811fc84 |
| scalar/activity/process callbacks | 0xffffff800811f138..0xffffff800811f628 |
| adj and foreground callbacks | 0xffffff800811f630..0xffffff800811fb0c |
| usage and ime callbacks | 0xffffff800811fb14..0xffffff800811fc7c |
| root/AMS attribute groups | 0xffffff800972a5d0 /0xffffff800972a5f8 |

The actual ELF descriptors prove callback addresses, names, modes, mask511
and8/144-byte queue entries. Native fields and compile-time assertions express
the corresponding event layout. Stock init_rc ownership and current missing-
file failures corroborate the consumers. No donor implementation was copied.

The stock config says RLK_PNPMGR is disabled despite its compiled initcall and
live device. That disabled metadata is preserved. The new implemented option
X652_PNPMGR depends on X652_COMPAT and PM and is explicitly enabled in the X652
defconfig. No TRAN option is restored. Config resolution keeps all previous
hardware selections, including FT8006P and Sunwave/Microtrust. Local versus CI
EXTRA_FIRMWARE_DIR differs only because of the existing firmware staging path.

## Deliberate safety adaptations

- Serialize queues with a native spinlock. Stock's unprotected producer and
  consumer counters are not safe for multiple concurrent sysfs writers.
- Bound foreground names to127 bytes instead of stock's unbounded sscanf %s.
- Use a per-call allocated ioctl buffer; preserve valid output while avoiding
  the global allocation's sharing/failure hazards. Allocation failure is ENOMEM.
- Unwind every character-device/class/kobject/group acquisition on init error.
  late_initcall ensures the native power kobject already exists.
- Ratelimit queue-overflow diagnostics; preserve drop-new and notification
  behavior. No synthetic success replaces a hardware operation.

Routine alarm-set timestamps previously used unconditional pr_notice. On X652
they now follow the same existing IO debug category as alarm-clear operations.
Alarm scheduling, expiry, wake behavior, global log levels and log-buffer size
are unchanged. Detailed IO output uses the existing debug/build controls.

## Validation

- Original AArch64 sysfs instructions replayed across2990 synthetic operations:
  defaults, malformed input, truncation, FIFO capacity/drop, wrap/reuse, shared
  adj/foreground consumption and notification strings.
- scripts/x652/test_pnpmgr.py compiles the ACTUAL native queues, callbacks,
  tables and ioctl with isolated host services and compares those vectors.
  Snapshot eligibility and ioctl bounds/copy/allocation failures also pass.
- Host mocks are not kernel ABI declarations or concurrency/hardware tests.
  A Windows-only pointer-width adaptation in the copied host signature avoids
  LLP64 truncation; production ARM64 declarations are unchanged.
- Fresh defconfig/olddefconfig/prepare/modules_prepare pass. Pinned Android
  Clang6 compiles x652_pnpmgr.o and alarm-dev.o with no warnings in the targeted
  log. Full link/CI remains a separate gate.
- Existing191 PMIC comparisons,20 charger-watchdog comparisons,17 daemon-guard
  cases and CMDQ metadata/readback suite remain passing.
- verify_root_build.py runs the pnpmgr fixture suite and checks the new resolved
  option and actual linked x652_pnpmgr_init symbol. An older default-branch
  workflow still invokes this verifier from the selected source checkout.

The compressed fixture contains synthetic event strings/output, not stock
instructions, phone data or proprietary binaries. Original replay scripts and
raw device evidence remain in workspace power_closure_20261212.

## Live power boundaries and next test

Before this source change the current kernel reaches basic CPU idle states,
uses schedplus, and retains enabled thermal/PPM policies. Screen-off Android
has released its display/wake-lock blockers, but USB holds a kernel wake source
and an SSUSB resource request. USB-connected evidence cannot certify standby.
The boot recorder has finished; no concurrent boot log stream was found.

An explicit user-requested unplugged screen-off sample is being collected by
a temporary read-only script, without force-suspend, alarm programming or boot
hooks. Review its elapsed time, USB/display conditions and suspend counters
before claiming success or calculating drain. The native CHARGE_COUNTER is
derived from UI SOC*q_max, not an independent precise coulomb measurement.

After deployment, verify exact boot/module identity, pnpmgr init, attributes,
permissions/labels and absence of the old AMS/IME errors. Observe actual daemon
poll descriptors/events and lifecycle behavior. Compare performance/drain under
the same load, recorder state and unplugged conditions; do not attribute an
improvement solely to successful registration. Charger transitions, JEITA,
termination/recharge, GPU residency and long suspend/coexistence remain open.
