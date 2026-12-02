#!/usr/bin/env python3
"""Check real reference-module ELF/version records. Never certifies hardware."""
import hashlib
import json
from pathlib import Path
import struct
import sys
from elftools.elf.elffile import ELFFile

directory, symvers, release_file, output = map(Path, sys.argv[1:])
required = ['wmt_drv', 'wmt_chrdev_wifi', 'wlan_drv_gen4m', 'bt_drv', 'gps_drv', 'fmradio_drv']
release = release_file.read_text().strip()
symbols = {}
errors = []
for line in symvers.read_text().splitlines():
    fields = line.split()
    if len(fields) < 3:
        continue
    crc, name, provider = fields[:3]
    item = (int(crc, 16) & 0xffffffff, provider, fields[3] if len(fields) > 3 else '')
    if name in symbols and symbols[name] != item:
        errors.append('Conflicting providers/CRC for ' + name)
    symbols[name] = item
modules = []
for name in required:
    path = directory / (name + '.ko')
    if not path.is_file():
        errors.append('Missing ' + path.name)
        continue
    with path.open('rb') as stream:
        elf = ELFFile(stream)
        if (elf.elfclass, elf.little_endian, elf['e_machine'], elf['e_type']) != (64, True, 'EM_AARCH64', 'ET_REL'):
            errors.append(path.name + ': wrong ELF architecture/type')
        info = {}
        for entry in elf.get_section_by_name('.modinfo').data().split(b'\0'):
            if b'=' in entry:
                key, value = entry.decode().split('=', 1)
                info.setdefault(key, []).append(value)
        magic = info.get('vermagic', [''])[0]
        expected = release + ' SMP preempt mod_unload modversions aarch64'
        if ' '.join(magic.split()) != expected:
            errors.append(path.name + ': build vermagic mismatch')
        section = elf.get_section_by_name('__versions')
        versions = {}
        if section is None:
            errors.append(path.name + ': no symbol version records')
        else:
            data = section.data()
            assert len(data) % 64 == 0
            for offset in range(0, len(data), 64):
                crc = struct.unpack_from('<Q', data, offset)[0]
                symbol = data[offset + 8:offset + 64].split(b'\0')[0].decode()
                versions[symbol] = crc
        if 'module_layout' not in versions:
            errors.append(path.name + ': missing mandatory module_layout')
        gpl = {'GPL', 'GPL v2', 'GPL and additional rights', 'Dual BSD/GPL', 'Dual MIT/GPL', 'Dual MPL/GPL'}
        for symbol, crc in versions.items():
            provider = symbols.get(symbol)
            if provider is None or provider[0] != crc:
                errors.append(path.name + ': unresolved/version mismatch ' + symbol)
            elif provider[2].endswith('_GPL') and not gpl.intersection(info.get('license', [])):
                errors.append(path.name + ': GPL-only import ' + symbol)
        imports = {s.name for s in elf.get_section_by_name('.symtab').iter_symbols()
                   if s.name and s['st_shndx'] == 'SHN_UNDEF'}
        for symbol in imports - versions.keys():
            errors.append(path.name + ': import lacks CRC ' + symbol)
        modules.append({'name': path.name, 'vermagic': magic, 'depends': info.get('depends', []),
                        'module_layout': f"{versions.get('module_layout', 0):08x}",
                        'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
report = {'abi_checks_pass': not errors, 'deployment_ready': False, 'hardware_validated': False,
          'kernel_release': release, 'modules': modules, 'errors': errors,
          'scope': 'ELF, actual module_layout and imported symbol CRCs only; target hardware adaptation remains required.'}
output.write_text(json.dumps(report, indent=2) + '\n')
if errors:
    raise SystemExit('\n'.join(errors))
print('PASS: six reference module ABI manifests; NOT hardware/deployment acceptance')
