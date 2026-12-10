#!/usr/bin/env python3
"""Separate module DWARF from .ko files and verify loader-facing ELF content.

Requires pyelftools and an AArch64-capable GNU objcopy. Never changes inputs or
kernel configuration. Stripping does not establish target hardware compatibility.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def is_debug(name):
    return name.startswith(('.debug', '.zdebug', '.stab')) or name == '.gdb_index'


def snapshot(data):
    require(not data.endswith(b'~Module signature appended~\n'),
            'Signed module: strip before signing instead of invalidating its signature')
    elf = ELFFile(io.BytesIO(data))
    require((elf.elfclass, elf.little_endian, elf['e_machine'], elf['e_type']) ==
            (64, True, 'EM_AARCH64', 'ET_REL'), 'Expected relocatable AArch64 ELF64')
    sections = list(elf.iter_sections())
    symtab = elf.get_section_by_name('.symtab')
    require(symtab is not None, 'Kernel module symbol table missing')

    def symbol_identity(symbol):
        index = symbol['st_shndx']
        section_name = sections[index].name if isinstance(index, int) else index
        return (symbol.name, section_name, symbol['st_value'], symbol['st_size'],
                symbol['st_info']['bind'], symbol['st_info']['type'],
                symbol['st_other']['visibility'])

    alloc, relocations, metadata = {}, {}, {}
    debug_size = 0
    for section in sections:
        name = section.name
        if is_debug(name):
            debug_size += section['sh_size']
        if section['sh_flags'] & 2:
            require(not is_debug(name), 'Unexpected allocated debug section')
            alloc[name] = dict(type=section['sh_type'], flags=section['sh_flags'],
                               bytes=section['sh_size'], alignment=section['sh_addralign'],
                               entry_size=section['sh_entsize'], address=section['sh_addr'],
                               sha256=None if section['sh_type'] == 'SHT_NOBITS' else sha(section.data()))
        if name in ('.modinfo', '__versions', '__version_ext_crcs', '__version_ext_names',
                    '.note.gnu.build-id'):
            metadata[name] = sha(section.data())
        if isinstance(section, RelocationSection):
            target = sections[section['sh_info']].name
            if is_debug(target):
                continue
            symbols = sections[section['sh_link']]
            entries = [(r['r_offset'], r['r_info_type'],
                        r['r_addend'] if section.is_RELA() else None,
                        symbol_identity(symbols.get_symbol(r['r_info_sym'])))
                       for r in section.iter_relocations()]
            relocations[name] = dict(target=target, type=section['sh_type'],
                                     entries=sorted(entries, key=repr))
    require('.modinfo' in metadata and '.gnu.linkonce.this_module' in alloc,
            'Required module registration sections missing')
    # STT_FILE and debug-only symbols may disappear; actual undefined imports,
    # referenced symbols and their definitions must remain identical.
    imports = sorted(symbol_identity(s) for s in symtab.iter_symbols()
                     if s.name and s['st_shndx'] == 'SHN_UNDEF')
    definitions = sorted(symbol_identity(s) for s in symtab.iter_symbols()
                         if (isinstance(s['st_shndx'], int) and sections[s['st_shndx']]['sh_flags'] & 2)
                         or (s['st_shndx'] == 'SHN_ABS' and s['st_info']['type'] != 'STT_FILE'))
    modinfo = elf.get_section_by_name('.modinfo').data()
    vermagic = [v[len(b'vermagic='):].decode() for v in modinfo.split(b'\0')
                if v.startswith(b'vermagic=')]
    return dict(alloc=alloc, relocations=relocations, metadata=metadata,
                imports=imports, definitions=definitions, debug_bytes=debug_size, vermagic=vermagic,
                header={key: elf[key] for key in ('e_type', 'e_machine', 'e_version', 'e_entry', 'e_flags')},
                abi={key: elf['e_ident'][key] for key in ('EI_OSABI', 'EI_ABIVERSION')})


def compare(before, after):
    for field in ('header', 'abi', 'alloc', 'relocations', 'metadata', 'imports', 'definitions', 'vermagic'):
        require(before[field] == after[field], 'Stripping altered loader-facing ' + field)
    require(after['debug_bytes'] == 0, 'Debug sections remain in stripped module')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-dir', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--debug-dir', required=True, type=Path)
    parser.add_argument('--objcopy', required=True, type=Path)
    args = parser.parse_args()
    source, output, debug = (p.resolve() for p in (args.input_dir, args.output_dir, args.debug_dir))
    require(source.is_dir(), 'Input module directory missing')
    require(not output.exists() and not debug.exists(), 'Output/debug paths must not exist')
    require(source != output and source != debug and output != debug, 'Paths must differ')
    for a, b in ((source, output), (source, debug), (output, debug)):
        require(a not in b.parents and b not in a.parents, 'Input/output/debug trees must not overlap')
    require(args.objcopy.is_file(), 'objcopy missing')
    paths = sorted(source.rglob('*'))
    require(not any(p.is_symlink() for p in paths), 'Input contains symlinks; provide an isolated module tree')
    modules = [p for p in paths if p.is_file() and p.suffix == '.ko']
    require(modules, 'No .ko files found')
    output.parent.mkdir(parents=True, exist_ok=True)
    debug.parent.mkdir(parents=True, exist_ok=True)
    records = []
    with tempfile.TemporaryDirectory(prefix='strip-staging-', dir=output.parent) as staging:
        staged = Path(staging) / 'modules'
        staged_debug = Path(staging) / 'debug'
        staged.mkdir()
        staged_debug.mkdir()
        for path in paths:
            if not path.is_file():
                continue
            relative = path.relative_to(source)
            destination = staged / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if path.suffix != '.ko':
                shutil.copy2(path, destination)
                continue
            original = path.read_bytes()
            before = snapshot(original)
            symbols = (staged_debug / relative).with_suffix('.ko.debug')
            symbols.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run([str(args.objcopy), '--only-keep-debug', str(path), str(symbols)], check=True)
            subprocess.run([str(args.objcopy), '--strip-debug', str(path), str(destination)], check=True)
            stripped = destination.read_bytes()
            after = snapshot(stripped)
            compare(before, after)
            require(sha(path.read_bytes()) == sha(original), 'Input changed during stripping')
            destination.chmod(0o644)
            symbols.chmod(0o644)
            records.append(dict(path=relative.as_posix(), original_bytes=len(original),
                                stripped_bytes=len(stripped), debug_bytes=symbols.stat().st_size,
                                original_sha256=sha(original), stripped_sha256=sha(stripped),
                                debug_sha256=sha(symbols.read_bytes()), vermagic=after['vermagic'],
                                allocated_sections_verified=len(after['alloc']),
                                nondebug_relocations_verified=sum(len(s['entries']) for s in after['relocations'].values()),
                                undefined_imports_verified=len(after['imports']),
                                loadable_symbol_definitions_verified=len(after['definitions']),
                                metadata_sections_verified=sorted(after['metadata']), loader_content_preserved=True))
        report = dict(passed=True, operation='GNU objcopy --strip-debug; --only-keep-debug retained separately',
                      input_dir=str(source), output_dir=str(output), debug_dir=str(debug),
                      inputs_modified=False, kernel_rebuild_required=False,
                      hardware_acceptance_not_established_by_stripping=True, modules=records)
        (staged / 'strip-validation.json').write_text(json.dumps(report, indent=2) + '\n')
        (staged_debug / 'strip-validation.json').write_text(json.dumps(report, indent=2) + '\n')
        # Publish module tree only after every comparison passes. Preserve inputs.
        shutil.move(str(staged_debug), str(debug))
        shutil.move(str(staged), str(output))
    for row in records:
        print(f"{row['path']}: {row['original_bytes']} -> {row['stripped_bytes']} bytes; loader ELF content preserved")
    print(f'PASS: {len(records)} modules; debug files in {debug}')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error))
