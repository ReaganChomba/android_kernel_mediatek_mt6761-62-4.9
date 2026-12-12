"""Run the actual userdata-selection function against isolated mount fixtures."""
from pathlib import Path
import subprocess
import tempfile
source=Path(__file__).with_name('x652-boot-capture.sh').read_text()
function=source[source.index('choose_data()'):source.index('\nstamp()')]
cases=[('data-rw','A','f2fs','rw',100000,True,False),('data-ro','A','f2fs','ro',100000,False,False),('ramfs-rejected','A','tmpfs','rw',100000,False,False),('other-mount-rejected','B','ext4','rw',100000,False,False),('low-space','A','ext4','rw',1000,False,False),('symlink-rejected','A','ext4','rw',100000,False,True)]
for name,mount,kind,opts,free,expected,symlink in cases:
 with tempfile.TemporaryDirectory(prefix='x652-store-') as tmp:
  root=Path(tmp);(root/mount).mkdir()
  text=function.replace('/proc/mounts',str(root/'mounts')).replace('= /data ]','= '+str(root/'A')+' ]')
  (root/'mounts').write_text(f'dev {root}/{mount} {kind} {opts} 0 0\n')
  if symlink:
   (root/'other').mkdir();(root/mount/'x652-boot-logs').symlink_to(root/'other',target_is_directory=True)
  script='BOOT_ID=test-boot; PERSIST=\n'
  script+=f'df() {{ printf "Filesystem Blocks Used Available Mounted\\ndev 1000000 0 {free} here\\n"; }}\n'
  script+=text+'\nchoose_data\n'
  p=subprocess.run(['/bin/sh','-c',script],capture_output=True,text=True)
  assert (p.returncode==0)==expected,(name,p.returncode,p.stderr)
print('PASS: 6 actual userdata-selection cases; no real device or mount writes.')
