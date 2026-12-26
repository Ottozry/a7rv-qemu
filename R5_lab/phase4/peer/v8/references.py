"""Fetch only pinned source files used as read-only engineering references."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib,sys,urllib.request
PEER=Path(__file__).resolve().parents[1]
REV='a372e5ad3b6826a33a1bd9604c45b3d173625217'
PIN={x[66:]:x[:64] for x in (PEER.parents[1]/'reference/repo-manifest.txt').read_text('utf8').splitlines()}
# This source differs from the bundled index at this revision. Only
# use the text independently obtained from the pinned repository URL.
PIN['runtime/analysis/menu-observe.c']='81eb935d33ddd0231b217555103f2a3c00ff5ce2289353ad588446dbb9600787'
DEST=PEER/'reference'/REV/'card8'
DEFAULT="""report/native-sd-persistence.md report/sd-hotplug-progress.md report/media-firstwrite-root-cause.md report/virtual-cp/SPARSE-SD.md report/2026-11-22-ui-latency-dials-fn-cmos-capture/README.md runtime/analysis/device-models/virtual-cmos-capture.c runtime/analysis/device-models/virtual-cmos-capture.h runtime/analysis/sd-hotplug-runtime.c runtime/analysis/device-models/sd-hotplug-adapter.c runtime/analysis/file-media-config.c runtime/analysis/sd-sparse.c runtime/analysis/sd-state.c runtime/analysis/sd-image.py runtime/analysis/fsys-file-test.c report/capacity-recordable-frontier.md""".split()
def read(name):
    path=DEST/(name.replace('/','_')+'.txt')
    try:
        expected=PIN[name]
        if path.exists():data=path.read_bytes()
        else:
            with urllib.request.urlopen('https://raw.githubusercontent.com/chocotan/a7c2-qemu/'+REV+'/'+name,timeout=30) as f:
                data=f.read(12000000)
        if hashlib.sha256(data).hexdigest()!=expected:raise ValueError(('hash mismatch',len(data),hashlib.sha256(data).hexdigest()))
        if not path.exists():path.write_bytes(data)
        return name,len(data)
    except Exception as e:return name,str(e)
if __name__=='__main__':
    DEST.mkdir(exist_ok=True,parents=True)
    with ThreadPoolExecutor(5) as pool:
        results=list(pool.map(read,sys.argv[1:] or DEFAULT))
    for key,size in results:print(key,size)
    if any(type(x)!=int for _,x in results):sys.exit(1)
