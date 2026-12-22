"""Read five public Linux header references. Do not execute downloaded code."""
from pathlib import Path
import hashlib, urllib.request
here=Path(__file__).resolve().parent
manifest={line.split(maxsplit=1)[1]:line.split()[0] for line in (here.parents[3]/'reference/repo-manifest.txt').read_text().splitlines() if len(line.split(maxsplit=1))==2}
for rel in ('arch/arm64/include/asm/current.h','arch/arm64/include/asm/thread_info.h','include/linux/pid.h','include/linux/preempt.h','include/linux/sched.h'):
    path='source/persistent-flash/abi/source/'+rel
    expected=manifest[path]
    target=here/'headers'/rel
    target.parent.mkdir(exist_ok=True,parents=True)
    if target.exists():
        raw=target.read_bytes()
    else:
        with urllib.request.urlopen('https://raw.githubusercontent.com/chocotan/a7c2-qemu/main/'+path,timeout=20) as f:
            raw=f.read(300000)
    if hashlib.sha256(raw).hexdigest()!=expected: raise ValueError(path)
    if not target.exists(): target.write_bytes(raw)
    print(rel,len(raw),expected)
