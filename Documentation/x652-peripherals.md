# X652 torch, speaker and camera compatibility closure

## Runtime follow-up: build48979568977

Full CI passed for0b5599c2b and the user-authorized boot-only deployment
completed. The new kernel boots Android with root and the installed module
set unchanged. The torch node now has the expected0666/sysfs_torch_file
permissions/label. The external amplifier GPIO is owned and speaker output
is audible; the user reports clear sound but wrong maximum-volume quality.
No mixer/NVRAM gain change was made, and audio quality remains unaccepted.

Camera preview remains black. New logs progress beyond the earlier missing
scenario-FPS response and show ISP frame/DMA/statistic IRQ wait timeouts plus
unreconstructed features3080/3082/3086/3093/3116/3063. This is an unresolved
streaming/controller compatibility boundary, not successful camera acceptance.
The source/pre-deployment account below is retained as the earlier checkpoint.

## Evidence and scope

2026-12-12 live Android runs source f81dbe240, kernel 4.9.117, build
07:57:24 UTC, boot 208d715b-7090-4c85-b351-03b0c24eff7d. These new changes
have not yet run on the handset. Stock IDA target remains Image-elf, SHA256
8b6ad1bdb8c574db9f285afb3d6db68e696df2ff9350630a3b8b9efc42bcf6c5.
No donor hardware driver, register value, DT address or global SELinux change
is introduced. Existing defconfig, DT/DTBO, AW3644 tables and sensor programs
remain intact. Existing X652_COMPAT selects the adaptations.

Local private evidence: peripheral_closure_20261212 in the reconstruction
workspace. It contains saved logcat/dmesg, IDA output, original-instruction
query fixtures, host replay tests, targeted compilation logs and probe source.
Android APKs and runtime logs are not added to this kernel repository.

## Rear torch

Both AW3644 bindings and /dev/flashlight exist. A bounded native ioctl test
acquired the rear channel, set timeout300ms/duty0, enabled, waited500ms,
disabled and released it. All requests returned0; no AW3644 I2C error was
reported. After three repeated pulses, the user confirmed visible flashing.
The boot-default100ms timeout was restored without another ON request.
This validates low-duty illumination, not electrical current or full torch UI.

The live SystemUI APK contains /sys/class/torch/torch/torch_level; stock vendor
init.mt6765.rc lines556-557 and686 grant access to that exact path. The path
is absent from the running reconstruction. Stock torch_level_store at
0xffffff80088ed720 calls sysfs_strobe_store at0xffffff80088ed7b4. Init at
0xffffff80092684d8 creates class/device torch and a0644 torch_level attribute.
The inline signed-short policy at0xffffff80097f1f00 is
{2,6,8,0,1,0,7,1,31,1,31}; the front policy is entirely-1. Disassembly uses
ADRL/SMADDL, not a pointer load; the IDA type was corrected accordingly.

x652-torch.h restores this rear interface through native core callbacks:
first nonzero write acquires the driver, selects scenario3 and timeout0;
1/2 select duties2/6 and emit TORCH=LOW1/LOW2;0 disables, selects scenario2
and releases. Established raw/video-call/flash controls and RF uevents are
also retained. Factory flashlight_strobe and the validated AW3644 backend
are unchanged. Core fl_mutex owns lookup and callback lifetime.

Intentional differences: malformed writes fail parsing; backend/class/device
errors propagate and unwind; strict-power policy is saved once per owned
session and restored on release instead of losing its original value on a
second brightness write. Commands700..899 return EOPNOTSUPP because they only
modify separate unreconstructed front/screen controls. No inert front device
is fabricated. The existing stock init permission rules require no edits.
Normal ioctl-to-OEM-state/uevent synchronization is still a separate parity
check; this patch restores the actual SystemUI sysfs consumer.

## External speaker amplifier

ALSA card/PCMs and AudioFlinger are present; music is unmuted and routed to
speaker. This alone does not prove audible output. Live/recovered DT supplies
extamp_gpio on MTK GPIO151 and music/speech mode1 under mt_soc_dl1_pcm.

Stock AudDrv_GPIO_probe at0xffffff8008b52434 reads all three properties and
requests the GPIO output-low. Tran_AudDrv_GPIO_EXTAMP_Sel at
0xffffff8008b52ff8 drives raw low/1us/high/1us for the selected mode count,
or low when disabled. Stock Ext_Speaker_Amp_Set at0xffffff8008b69a40 calls
that helper and waits40ms on/500us off. The donor instead uses the separate
pinctrl AudDrv_GPIO_EXTAMP_Select(3), which is not the stock active path.

The native GPIO provider now acquires the recovered GPIO with devm ownership;
the MT6357 external-speaker callback uses that provider and stock waits.
Missing properties, failed acquisition or a sleeping GPIO are errors, not
successfully substituted pinctrl states. Both board modes are1, so selecting
music reproduces the effective stock pulse count without inventing the
separate vendor speech-state global. Generic non-X652 behavior is unchanged.
No amplifier identity, arbitrary pulse count or PMIC register is guessed.

## Black camera preview

All five physical IDs are read successfully. For rear camera0, saved live HAL
logs show CmdQMgr_attach_imp and CamIOPipe::configPipe rejecting fps=0,
P1 hardware start returning-22, then configureStreams returning-38. The
kernel explicitly logs feature3059 not reconstructed during sensor discovery.
Thus detection is working but required stream configuration is incomplete.

native_feature.c now supplies original scenario FPS, crop, MIPI/pixel rate
queries and the observed PDAF/HDR-capacity behavior. Source callbacks used:

| Sensor | Stock feature callback |
|---|---|
| S5K3P9SX | 0xffffff80086d8aa0 |
| S5KGD1 | 0xffffff80086dad34 |
| SP250A | 0xffffff80086dc488 |
| OV2685 | 0xffffff80086dec9c |
| GC5035 | 0xffffff80086e2d70 |

Feature3059 returns tenths of FPS, including S5KGD1 capture=130/custom1=240;
unknown scenarios leave its output unchanged. Other scenario queries retain
their original fallback-to-preview behavior. HDR capacity and non-S5K3P9SX
PDAF-capacity queries leave output untouched exactly as observed; the native
framework already zero-initializes its allocated response. S5K3P9SX reports
PDAF capacity1 only for capture/video. Other unreconstructed features continue
to fail explicitly rather than receiving invented responses.

The native framework replaces argument[1] with an allocated kernel pointer
and performs copy-back. The adapter preserves that ownership and unchanged
length. The selected crop declaration is32bytes, sixteen16-bit fields, not
the64-byte layout used by some other trees. Compile-time assertions enforce
size, final-field offset and all six numeric feature IDs.

## Verification and remaining gates

* 420 integrated-C versus original AArch64 comparisons cover all five sensors,
six queries, normal/unknown scenarios,64-bit argument truncation, untouched
bytes and length.150 further original capture-query cases confirm responses
are unchanged across alternate FPS state.
* 35 torch sysfs callback/event traces match original instructions, including
the1/2/0 cycle, repeated writes, raw controls and timed flash disable.
* 16 external-amplifier pulse sequences match original instructions; missing
GPIO is separately rejected.
* Existing1376 AW3644 comparisons and the complete existing RAW lifecycle,
exposure/info/ID/CCU replay suite pass again. These are mocked/offline tests.

Targeted compilation initially skipped ancestor Kbuild include flags. The
test invocation now reproduces the actual selected ancestors' flags without
source compatibility hacks. A subsequent Windows/WSL .cmd rename failure was
an infrastructure error. The final rerun passes all four targeted ARM64
objects with no compiler warnings: flashlight core, audio GPIO, MT6357 codec
and native camera features. Full CI status must be recorded separately before
deployment; targeted compilation does not establish full link or runtime.

Next controlled boot: verify normal torch low/high/off and permissions/labels;
play bounded speaker audio and verify GPIO/PCM routing and audible output;
open rear and front preview independently and inspect P1 start, FPS and frames.
Do not assume removing the observed fps=0 blocker fixes every camera path.
Flash HAL also reports an invalid energy table; separate front screen-flash,
remaining sensor features, calibration/lens and ISP/SENINF/CCU equivalence
remain open. No source/build test certifies camera images or speaker sound.
