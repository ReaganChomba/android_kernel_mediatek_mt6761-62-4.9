from pathlib import Path
import subprocess,tempfile,time
text=Path(__file__).with_name('post-fs-data-launcher.sh').read_text()
with tempfile.TemporaryDirectory(prefix='x652-launch-') as d:
 root=Path(d);bb=root/'bb';worker=root/'worker';logs=root/'logs'
 bb.write_text('#!/bin/sh\ncase "$1" in setsid) shift; exec /usr/bin/setsid "$@";; sh) shift; exec /bin/sh "$@";; esac\n');bb.chmod(0o755)
 worker.write_text('echo started > "'+str(root/'started')+'"; sleep 2; echo done > "'+str(root/'done')+'"\n')
 launcher=text.replace('/data/adb/ksu/bin/busybox',str(bb)).replace('/data/adb/x652-boot-capture.sh',str(worker)).replace('/data/x652-boot-logs',str(logs))
 start=time.monotonic();p=subprocess.run(['/bin/sh','-c',launcher],timeout=1,capture_output=True);elapsed=time.monotonic()-start
 assert p.returncode==0 and elapsed<1,(elapsed,p.stderr)
 for i in range(30):
  if (root/'done').exists():break
  time.sleep(0.1)
 assert (root/'started').exists() and (root/'done').exists()
 print('PASS: actual launcher returns in %.3fs while detached bounded test worker continues.'%elapsed)
