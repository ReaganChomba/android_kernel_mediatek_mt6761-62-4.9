#!/usr/bin/env python3
"""Verify resolved root configuration and linked implementations, not runtime access."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

p = argparse.ArgumentParser()
p.add_argument('config', type=Path)
p.add_argument('system_map', type=Path)
p.add_argument('--output', type=Path)
args = p.parse_args()
# The default-branch workflow calls this verifier from the selected kernel
# checkout. Run new compatibility guards even when that workflow is older.
for test in ('test_ksud_nosuid.py', 'test_mdp_meta_x652.py', 'test_pnpmgr.py'):
    subprocess.run([sys.executable, str(Path(__file__).with_name(test))], check=True)
config = dict(line.split('=', 1) for line in args.config.read_text().splitlines()
              if line.startswith('CONFIG_') and '=' in line)
required = ['KSU', 'KSU_MANUAL_HOOK', 'KSU_SUSFS', 'KSU_SUSFS_ENABLE_LOG',
            'OVERLAY_FS', 'SECURITY', 'SECURITY_SELINUX',
            'TOUCHSCREEN_MTK_FT8006P_NO_FLASH_COMMON', 'X652_COMPAT',
            'MTK_X652_MDP_META', 'X652_PNPMGR']
missing = [name for name in required if config.get('CONFIG_'+name) != 'y']
if missing:
    raise SystemExit('Required resolved configuration missing: '+', '.join(missing))
if config.get('CONFIG_KSU_SUSFS_HAS_MAGIC_MOUNT') == 'y':
    raise SystemExit('Official v0.9.5 uses overlayfs, not the Magic Mount fork')
if config.get('CONFIG_KSU_SUSFS_HIDE_KSU_SUSFS_SYMBOLS') == 'y':
    raise SystemExit('Bring-up requires visible KernelSU/SUSFS symbols')
symbols = {line.split()[-1] for line in args.system_map.read_text().splitlines()
           if len(line.split()) >= 3}
expected = ['ksu_kernelsu_init', 'ksu_handle_prctl', 'ksu_handle_execveat',
            'ksu_handle_faccessat', 'ksu_handle_stat', 'ksu_handle_vfs_read',
            'ksu_handle_input_handle_event', 'ksu_handle_devpts',
            'susfs_init', 'path_umount', 'ksu_allow_ksud_nosuid',
            'x652_mdp_ioctl', 'x652_mdp_release', 'x652_pnpmgr_init']
missing = sorted(set(expected)-symbols)
if missing:
    raise SystemExit('Implementations absent from linked kernel: '+', '.join(missing))
result = {'built_in_symbols': expected, 'resolved_required': required,
          'runtime_validated': False,
          'scope': 'Configuration and actual linked symbols; manager/root/module behavior requires a controlled device test.'}
if args.output:
    args.output.write_text(json.dumps(result, indent=2)+'\n')
print('PASS: KernelSU/SUSFS, X652 MDP and pnpmgr configuration, guards and linked implementations')
