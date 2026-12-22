"""Run sampler against plain fixture files only. Never mount or read debugfs."""
import subprocess, tempfile
from pathlib import Path
from read_counts import scan
here=Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(dir=here/'out') as td:
    root=Path(td)
    for key,val in dict(accepted=15,released=14,inflight=1,faulted=0,retained=0,sync_rejected=3).items():
        (root/key).write_text(f'{val}\n')
    body=(here/'sample.sh').read_text().replace('c=/sys/kernel/debug/r5_cp_counts','c=.')+'\nr5_cp_counters guest\n'
    ok=subprocess.run(['sh','-c',body],cwd=root,capture_output=True,text=True,check=True)
    assert scan(ok.stdout)['samples'][0]['rejected']==3
    print(ok.stdout.strip())
    (root/'released').write_text('7\n')
    bad=subprocess.run(['sh','-c',body],cwd=root,capture_output=True,text=True)
    assert bad.returncode!=0 and scan(bad.stdout)['snapshot_unstable']==1
    print(bad.stdout.strip())
