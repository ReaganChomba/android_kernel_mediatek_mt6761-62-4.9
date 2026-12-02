# X652 non-GKI KernelSU and SUSFS

This branch adds built-in KernelSU v0.9.5 (11872) and SUSFS v1.5.5 to the
boot-tested X652 4.9.117 integration. Hardware-specific implementations and
device trees are unchanged. Configuration/build completion does not establish
manager access, Android startup, module mounting or device acceptance.

## Immutable sources

- KernelSU: https://github.com/tiann/KernelSU/tree/b766b98513b5a7eb33bc1c4a76b5702bf1288f07,
  official tag v0.9.5. Kernel sources are vendored in `drivers/kernelsu/`, with
  the upstream license. No nested repository, submodule or network setup script
  is required by the build.
- SUSFS: https://gitlab.com/simonpunk/susfs4ksu/-/tree/41ba0b533b8524a0ba95a5952506a75f17355450,
  branch kernel-4.9, version v1.5.5. The two supplied patches are
  `kernel_patches/KernelSU/10_enable_susfs_for_ksu.patch` and
  `kernel_patches/50_add_susfs_in_kernel-4.9.patch`. Its `fs/susfs.c`, two Linux
  headers and original license are preserved. Android modules/tools remain
  external userspace dependencies, not kernel drivers.
- Manual hooks follow https://kernelsu.org/guide/how-to-integrate-for-non-gki.html
  and the exact callbacks/prototypes in the pinned KernelSU source.

The SUSFS README asks newer KernelSU trees to revert the non-GKI removal
commit 898e9d4f8ca9b2f46b0c6b36b80a872b5b88d899. That commit is dated after
v0.9.5 and is not applied to this release; its compatibility code already exists.
Applying its reverse again would duplicate old compatibility paths.

## Framework adaptations

- KSU is built in, with explicit exec/access/stat/read/input/PTY hooks. The
  pinned two-argument 4.9 `security_add_hooks` interface registers the upstream
  LSM handlers for prctl, setuid, rename and init keyring capture.
- `CONFIG_KSU_MANUAL_HOOK` makes both positive and negative KPROBES guards select
  manual behavior. Existing KPROBES=n is preserved; enabling unrelated probes
  later cannot also register KernelSU's dynamic hooks.
- PTY handling calls the same callback with the same inode at
  `pts_unix98_lookup` as the pinned upstream kprobe adapter. Volume-down handling
  preserves the upstream safe-mode counter and input dispatch order.
- The base uses `vfs_fstatat` rather than statx. Hooks use its actual flag
  argument and the existing `user_arg_ptr` exec calling convention.
- SUSFS patch conflicts were resolved against actual 4.9.117 declarations:
  older readdir error checking; the earlier task_mmu include/declaration layout;
  MTK task_struct additions before thread; and the old uname implementation.
  Uname still performs its original release/architecture compatibility steps.
  `may_create_in_sticky` does not exist here, so its upstream hunk is inapplicable;
  no substitute generic function was invented.
- The SUSFS overlay getattr path restores credentials with this tree's native
  `revert_creds`, paired with its existing `ovl_override_creds`. The donor
  `ovl_revert_creds` wrapper does not exist in this 4.9 overlayfs implementation.
- `get_cred_rcu` and `path_umount` are explicit source changes. The latter keeps
  the native syscall's flags, namespace/mount locks, capabilities and reference
  consumption, including mntput_no_expire. No Makefile edits C files at build time.
- Generated SELinux class headers use the native genheaders tool and classmap
  in KernelSU's object directory, with explicit object dependencies. Standalone
  and parallel builds do not rely on the SELinux directory winning a race.
- The two failed KernelSU rename hunks and SELinux SID helpers were adapted
  without replacing its existing root-profile handling or older SELinux API.
- Version 11872 is pinned from the official release instead of deriving a wrong
  version from the parent kernel's Git history. The official manager certificate
  remains the sole expected signer; SUSFS's additional fork-manager signer was
  not imported. No manager authentication checks were disabled.
- APK certificate hashing checks the native integer crypto return status and
  initializes the 4.9 shash flags. A short certificate read fails authentication.
  Prctl pointer operands use explicit __user types without changing command
  values or authorization. Standalone KSU builds use the same -Werror policy
  inherited during the full drivers build.
- Upstream implicit-function/int-conversion warning suppression is removed;
  native interface mismatches must be fixed. Upstream legacy C formatting flags
  remain local to KernelSU.

## Configuration and external interfaces

All previously enabled defconfig assignments survive Kconfig resolution.
Overlayfs is enabled for KernelSU's actual dependency. KSU/SUSFS and the manual
hooks survive olddefconfig; the FT8006P, PMIC, camera and logging selections remain.
Official v0.9.5 uses overlayfs, so HAS_MAGIC_MOUNT=n and SUS_OVERLAYFS=y.
SUSFS logging stays enabled, and automatic kallsyms hiding is disabled to retain
bring-up visibility. No uname/cmdline replacement data is provisioned by this
integration. No recovery ramdisk or proprietary firmware is copied into source.

Use the official v0.9.5 manager/daemon and a v1.5.5-compatible SUSFS userspace
tool/module when testing. The upstream embed_ksud source stub is retained; this
tree does not silently download or install an Android userspace executable.
KernelSU permissions, userspace tools and Android module operation require
separate runtime checks; a working recovery alone cannot validate them.

SUSFS extends vfsmount and task_struct. Assembly offsets and in-tree modules
must be built together. Existing stock external .ko files are not certified
compatible; retain the project's module ABI/rebuild gate. Do not force-load them
or change vermagic to conceal differences.

## Validation

The configuration targets x652_h627_defconfig and olddefconfig passed locally.
CI retains the earlier charger regression check and full kernel/DT/module build.
`scripts/x652/verify_root_build.py` additionally checks the resolved configuration
and actual System.map for the built-in KSU hooks, SUSFS initializer and unmount
provider. Source provenance and this result are copied into CI artifacts.

On a later controlled Android boot: verify manager/kernel versions, authenticated
manager discovery, granted versus denied root requests, safe mode, PTY behavior,
SELinux policy loading and module mount/unmount behavior. Check ordinary filesystem
and app operation as well as charging, touch, suspend and external module loading.
This work does not flash the device or install an app/module on it.
