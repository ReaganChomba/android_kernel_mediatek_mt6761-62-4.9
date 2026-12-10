# X652 module debug separation

Kernel and module compilation do not need to be repeated to remove DWARF.
`scripts/x652/strip_modules.py` runs the pinned AArch64 GNU objcopy with
`--strip-debug` and keeps `--only-keep-debug` output separately as `.ko.debug`.
It preserves input files and requires fresh, non-overlapping output directories.
Python3, pyelftools and the existing AArch64 objcopy are required; CI already
installs these dependencies. CONFIG_DEBUG_INFO remains enabled for diagnostics.

Before publishing outputs the script checks AArch64/ELF identity, every
SHF_ALLOC section's size, flags, alignment and bytes, non-debug relocations with
normalized symbol identities, defined loadable symbols, undefined imports,
vermagic, build ID and exact module ABI sections (.modinfo, __versions and any
extended versions). Comparing symbol names/sections rather than numeric symbol
indices permits objcopy's normal index rewriting. Stripped files must contain
no debug sections. Signed modules are rejected: debug removal belongs before
signing. No strip-all/strip-unneeded, symbol-version patching or code removal.

Example using the existing Linux build toolchain:

```sh
python3 scripts/x652/strip_modules.py \
  --input-dir /path/to/unstripped-modules \
  --output-dir /path/to/stripped-modules \
  --debug-dir /path/to/module-debug \
  --objcopy /path/to/toolchains/aarch64/bin/aarch64-linux-android-objcopy
```

The input directory may be a complete modules_install tree; its regular metadata
files are copied. Remove build/source symlinks as the existing workflow does;
the script refuses symlinked input trees. A strip-validation.json manifest in
each output records original/stripped/debug hashes and verified section,
relocation and symbol counts. The full input .ko files remain available.

CI now splits installed in-tree modules before creating their inventory.
Reference connectivity modules are ABI-checked both before and after stripping.
Their final abi-validation.json describes the actual stripped hashes, while
abi-validation-unstripped.json identifies full inputs. Debug files are archived
separately as x652-module-debug.tar.zst and are unnecessary on the phone.
Earlier pinned source revisions without the verified splitter retain unstripped
in-tree outputs with an explicit workflow warning.

Existing CI47507012276 outputs were processed without recompilation:

| Module | Original bytes | Stripped bytes | Stock bytes |
|---|---:|---:|---:|
| bt_drv.ko | 570208 | 49848 | 51904 |
| fmradio_drv.ko | 2156768 | 518824 | 465136 |
| gps_drv.ko | 624792 | 77128 | 57408 |
| wlan_drv_gen4m.ko | 46769608 | 1910032 | 3711480 |
| wmt_chrdev_wifi.ko | 603608 | 52216 | 54432 |
| wmt_drv.ko | 7390528 | 922472 | 1924152 |
| tcp_htcp.ko | 393568 | 9824 | Not part of the stock vendor set |
| tcp_westwood.ko | 386296 | 7040 | Not part of the stock vendor set |

Identical stock byte counts are not a packaging requirement: these reference
drivers have unresolved implementation/feature differences. The isolated
reference set remains NOT-FOR-DEPLOYMENT after stripping. ELF/CRC preservation
does not validate CONSYS hardware callbacks, memory ownership or firmware.
The existing boot image and compiled kernel do not change during this operation.
