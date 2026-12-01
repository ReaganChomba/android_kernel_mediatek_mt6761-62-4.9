#!/usr/bin/env python3
"""Check native camera selection in a fresh make, without inherited project_drv.

This validates recursive Kbuild selection, not sensor compilation or hardware.
Run with Python 3 and GNU make available in PATH.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
PROJECT = 'drivers/misc/mediatek/imgsensor/src/mt6765/camera_project/x652_h627'
SENSORS = [
    's5k3p9sx_mipi_raw', 's5kgd1_mipi_raw', 'sp250a_mipi_raw',
    'ov2685_mipi_raw', 'gc5035_mipi_raw', 'gc6153_serial_yuv',
]
MAKE = shutil.which('make')
if not MAKE:
    raise SystemExit('GNU make is required')


def selected(directory, sensors, parent_variable=None):
    fixture = Path(directory) / 'check.mk'
    lines = [
        'srctree := ' + ROOT.as_posix(),
        'src := ' + PROJECT,
        'CONFIG_CUSTOM_KERNEL_IMGSENSOR := "' + ' '.join(sensors) + '"',
    ]
    if parent_variable is not None:
        lines.append('project_drv := ' + parent_variable)
    lines += [
        'include ' + (ROOT / PROJECT / 'Makefile').as_posix(),
        '$(info X652_OBJECTS:$(strip $(obj-y)))',
        '.PHONY: check',
        'check:',
    ]
    fixture.write_text('\n'.join(lines) + '\n')
    result = subprocess.run([MAKE, '--no-print-directory', '-f', str(fixture), 'check'],
                            check=True, capture_output=True, text=True)
    return next(line.split(':', 1)[1].split()
                for line in result.stdout.splitlines() if line.startswith('X652_OBJECTS:'))


def main():
    with tempfile.TemporaryDirectory(prefix='x652-camera-kbuild-', dir=ROOT) as directory:
        expected = [name + '/' for name in SENSORS] + ['recovered/', 'native_feature.o']
        assert selected(directory, SENSORS) == expected, 'Configured sensor directories are omitted or reordered'
        assert selected(directory, SENSORS, './camera_project/other/unselected/') == expected, 'Selection depends on parent-local state'
        subset = ['sp250a_mipi_raw', 'ov2685_mipi_raw']
        assert selected(directory, subset) == [name + '/' for name in subset] + ['recovered/', 'native_feature.o'], 'Unselected sensors are compiled'
        assert selected(directory, SENSORS + ['not_a_project_sensor']) == expected, 'Common/platform fallback is duplicated in the project'

    for sensor in SENSORS:
        directory = ROOT / PROJECT / sensor
        makefile = (directory / 'Makefile').read_text()
        for source in ('native.c', 'gc6153_x652.c'):
            if (directory / source).is_file():
                assert source[:-2] + '.o' in makefile, sensor + ': sensor implementation not selected'
                assert '_SensorInit(' in (directory / source).read_text(), sensor + ': registration definition missing'
                break
        else:
            raise AssertionError(sensor + ': native implementation is missing')
    print('PASS: six X652 sensors selected in a fresh make; order, subsets, parent independence and fallback boundaries verified.')


if __name__ == '__main__':
    main()
