# X652 manual GitHub Actions build

The portable workflow is [x652-build.yml](../../.github/workflows/x652-build.yml).
It can live in this kernel repository **or in a separate, otherwise empty
workflow repository**. Only that YAML file is required in the workflow repository:
all build orchestration is inline and the kernel is checked out separately.

It builds source and collects diagnostics. It does not flash a device, load
modules, publish a release, sign images or create a flashable boot/vendor set.

## First use in a clean repository

1. Put the YAML at `.github/workflows/x652-build.yml` on the workflow repository's
   **default branch**. GitHub requires this for the manual dispatch event.
2. Supply the original external FT8006P no-flash firmware using one of the methods
   below. The selected defconfig embeds it, so a clean source checkout alone
   cannot complete the build.
3. Open **Actions → X652 kernel - manual build → Run workflow**.
4. Keep the default source repository
   `ReaganChomba/android_kernel_mediatek_mt6761-62-4.9`, or enter another accessible
   fork. Choose `x652/integration`, `x652-pre-first-build`, or a full commit SHA.
5. Start with two parallel jobs. Download the artifact from the completed run,
   including logs if the job failed. Its source metadata records the exact SHA
   actually built, even when a moving branch was selected.

The workflow has only `workflow_dispatch`; pushes and pull requests do not run it.
No GitHub Release is created automatically and no code is pushed by the workflow.

## External touchscreen firmware

Required asset:

```
focaltech_ts_fw_ft8006p_hdp_dsi_vdo_tm_tm_x652.bin
bytes: 131072
SHA-256: 8ce1450336d4d61501f52b9056bba564b5878d7ecfd1f5052b2fcef4922d80a9
```

The preserved workspace copy is under `recovered_touchscreen/firmware/`, outside
the kernel repository. Keep it separate from reconstructed driver source.
The workflow accepts only this exact size and digest; missing or different
firmware fails the job.

Choose one input method:

- **Release asset:** create a release tagged `x652-build-inputs` in the
  **workflow repository**, and attach the exact file under the name above.
  Leave the URL input empty. The normal read-only `GITHUB_TOKEN` retrieves it,
  including from a private workflow repository. A different release tag can be
  supplied in the dispatch form.
- **HTTPS URL:** supply a direct download URL in the manual form, or store it as
  repository secret `X652_TOUCH_FIRMWARE_URL`. A URL input takes precedence over
  that secret and the release fallback. Private signed URLs are masked in logs.

No firmware publication/upload was performed while implementing the workflow.
The compiled kernel contains the firmware selected by `CONFIG_EXTRA_FIRMWARE`;
the raw input file is not separately added to the output artifact.

For a private kernel repository different from the workflow repository, supply
`KERNEL_SOURCE_TOKEN` with read access to that source repository. The default
workflow token normally covers its own repository and public repositories.

## Compiler identification and pins

Stock `config` and the X652 defconfig contain:

```
CONFIG_CROSS_COMPILE="aarch64-linux-gnu-"
```

This is a tool prefix, not a compiler version. The preserved stock running-kernel
banner identifies:

```
Android (4691093 based on r316199) clang version 6.0.2
clang source: 183abd29fc496f55536e7d904e0abae47888fc7f
LLVM source: 34361f192e41ed6e4e8f9aca80a4ea7e9856f327
```

The matching AOSP `clang-4691093/AndroidVersion.txt` identifies 6.0.2/r316199.
The downloaded executable reproduces that exact banner. Build tools are pinned
to these AOSP prebuilt repository commits, resolved from `android-9.0.0_r1`:

| Tool | Repository under android.googlesource.com | Commit |
|---|---|---|
| Clang 4691093 | `platform/prebuilts/clang/host/linux-x86`, subdirectory `clang-4691093` | `c9cc9e7d29b8970d8ddb734c88fb62d01e0b7279` |
| AArch64 GCC 4.9 tools | `platform/prebuilts/gcc/linux-x86/aarch64/aarch64-linux-android-4.9` | `961622e926a1b21382dba4dd9fe0e5fb3ee5ab7c` |
| ARM GCC 4.9 tools | `platform/prebuilts/gcc/linux-x86/arm/arm-linux-androideabi-4.9` | `cb7b3ac1b7fdb49474ff68761909934d1142f594` |

The GNU companions report GCC 4.9.x and binutils 2.27. Their exact equivalence to
the original stock linker/assembler has not independently been established;
they are identified Android 9 companions. Clang matches the stock identification.

The workflow verifies SHA-256 of the compiler executables and Python wrappers,
checks the Clang banner and compiles/links AArch64 and compiles ARM probe objects.
Generated Gitiles gzip archives can differ in serialization across requests, so
their downloaded hashes are recorded rather than treated as fixed content pins.
The underlying revisions and verified compiler bytes remain fixed.

Kbuild uses its native Clang support:

```
CC="<pinned-clang>/bin/clang --target=aarch64-linux-gnu --gcc-toolchain=<pinned-gcc64>"
CROSS_COMPILE=<pinned-gcc64>/bin/aarch64-linux-android-
CLANG_TRIPLE=aarch64-linux-gnu-
CROSS_COMPILE_ARM32=<pinned-gcc32>/bin/arm-linux-androideabi-
```

This Linux 4.9 tree does not require modern `LLVM=1` build conventions. Target
assembler, linker and binutils come from the pinned GNU companions. Host helpers
use Ubuntu GCC/G++ with the tree's GNU89 flags plus `-fcommon`, needed by older
host DTC sources with modern GCC defaults. Target warning/error settings remain.

The explicit target in `CC` is necessary: this tree's old `ld-option` probes omit
`KBUILD_CFLAGS`. With bare `CC=clang`, they generated x86 objects and the AArch64
linker's Cortex-A53 option probe failed. The workflow tests both
`--fix-cortex-a53-843419` and `--no-apply-dynamic-relocs` using real AArch64 objects.

## Build environment and configuration

The hosted runner is explicitly `ubuntu-24.04`; compilation runs inside the
pinned Ubuntu **22.04** container digest in the YAML. This avoids depending on
the moving `ubuntu-latest` label or the future availability of the Ubuntu 22.04
hosted runner label. Node-based checkout/upload actions work with Jammy's glibc.

APT sources explicitly enable Jammy main/universe, updates and security. All
32 named package dependencies were checked against the official Jammy package
indexes and the complete package set passed an APT install simulation on Jammy.
The actual job installs them and records exact installed versions. Relevant
legacy dependencies include:

- Python 2.7 and `/usr/bin/python`: both compiler toolchains contain Python
  entry-point wrappers, and MediaTek's DCT scripts use Python 2.
- `libtinfo5` / `libncurses5`: Clang 6 requires `libtinfo.so.5`.
- GNU make, GCC/G++, bison/flex, bc, OpenSSL/ELF/zlib development headers,
  kmod/depmod, device-tree-compiler/fdtoverlay, XML tools and compression tools.
- 32-bit runtime libraries for legacy host-side executable compatibility.

The repository's vendor `dtc_overlay` and `ufdt_apply_overlay` are retained;
the distribution DTC package supplies independent overlay validation tools.

The workflow runs `x652_h627_defconfig` then `olddefconfig` with the actual target
compiler selected. It fails if an assigned defconfig value is lost or changed,
except for the intentional build-only `CONFIG_EXTRA_FIRMWARE_DIR` override to
the downloaded CI input directory. It explicitly checks FT8006P, MT6357,
PWrap/SSPM, gauge30, modules/modversions, symbols/debug info and the 4MiB log ring.
No source defconfig is rewritten and no hardware option is removed for CI.

`CONFIG_LOCALVERSION` is left as configured. An empty make-level `LOCALVERSION=`
prevents Linux 4.9's implicit Git-tag/dirty-tree `+` suffix from varying between
checkouts when LOCALVERSION_AUTO is disabled. With this defconfig the release is
`4.9.117`. Stock's `4.9.117+` string is recorded for comparison; a `+` suffix is
not invented to make vendor modules appear compatible. All newly built modules
must match the actual generated release.

## Artifacts

One run artifact contains logs/metadata and these tar.zst packages when available:

| Package | Contents |
|---|---|
| `x652-kernel-images.tar.zst` | `Image`, `Image.gz`, `Image.gz-dtb`; MT6765 base DTB; X652 raw overlay under `.dtb` and `.dtbo`; unpadded `dtbo-unsigned.img` and unsigned padded `dtbo.img` |
| `x652-symbols.tar.zst` | Unstripped debug `vmlinux`, `System.map`, `Module.symvers`, sorted `vmlinux.nm` |
| `x652-modules.tar.zst` | Unstripped configured in-tree `.ko` files and depmod indexes under `lib/modules/<actual-release>/` |
| `x652-build-metadata.tar.zst` | Prepared generated/configuration headers and source/config/toolchain metadata; requires the exact kernel source for external builds |
| `x652-uapi-headers.tar.zst` | Userspace headers from `headers_install`; these are not sufficient for building kernel modules |
| `SHA256SUMS` | SHA-256 of the produced packages |

Metadata includes the exact source commit, compiler versions/URLs/archive hashes,
installed Ubuntu package versions, resolved `.config`, config comparison,
`kernel.release`, module inventory/vermagic and overlay application outputs.
Tar preserves executable permissions and symlinks through artifact upload.
The full object directory and private signing keys are not uploaded.

The defconfig selects in-tree `tcp_westwood.ko` and `tcp_htcp.ko`; the workflow
checks both. Standalone WMT, WLAN, BT, FM, GPS and proprietary FPSGO module sources
are not supplied by this tree. Their absence is recorded explicitly; stock
vendor `.ko` files are never relabeled as newly built modules. Those require the
same completed kernel build/configuration/symvers and their separate ABI gate.

## Device trees and signing boundary

The kernel's native build appends the MT6765 **base** DTB to `Image.gz`. The X652
overlay remains separate. Both `fdtoverlay` and the native UFDT tool must apply
the compiled overlay successfully. Merged trees are retained as diagnostics.

The recovered stock Android DTBO table is version0 with one entry, data offset64,
page size2048, ID/revision/custom values0 and an 8MiB partition. The workflow's
packer reproduces that table and payload; its stock fixture matches all45,030
table/payload bytes. The remaining partition bytes are zero in the generated
unsigned candidate.

The actual stock image has an MTK certificate after the unsigned payload and an
AVB footer at the partition end. Those are **not** valid signatures for a changed
overlay and are deliberately not copied. This DTBO artifact still requires the
approved signing/verification and boot packaging process. No boot ramdisk,
vendor image or vbmeta replacement is constructed here. Use the unpadded
`dtbo-unsigned.img` as input to the approved signing process, then apply its
required partition padding; do not attempt to append signing data to an image
already padded to the full partition size.

## Failure behavior and validation limits

Compilation, tree validation, module installation or config loss fails the job.
Artifact collection/upload runs even after earlier failures and marks outputs
as partial using `job-status.txt`. Raw logs remain available if dependency
installation failed before archive compression became available.

Local checks cover workflow/action syntax, inline Bash syntax, APT resolution,
the pinned compiler/runtime probes, configuration resolution and the stock
unsigned DTBO packaging fixture. They do not prove a complete kernel link,
external module compatibility or successful hardware operation. The GitHub
workflow itself must be run after this file is placed on the default branch and
the original firmware input is made accessible.

References: [AOSP compiler identification](https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86/+/c9cc9e7d29b8970d8ddb734c88fb62d01e0b7279/clang-4691093/AndroidVersion.txt),
[Jammy legacy ncurses](https://packages.ubuntu.com/jammy/libncurses5),
[manual workflow events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch),
[artifact action](https://github.com/actions/upload-artifact/tree/cf430e030ddbb5b0abf93d22962f4752f3646cd9).
