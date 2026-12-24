"""Optional read-only study material, never loaded as Python or C."""
from pathlib import Path
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from urllib.request import urlopen
import json

D=Path(__file__).resolve().parents[1]
commit='a372e5ad3b6826a33a1bd9604c45b3d173625217'
root=D/'reference'/commit/'imager'
base='https://raw.githubusercontent.com/chocotan/a7c2-qemu/'+commit+'/'
manifest={s[66:]:s[:64] for s in (D.parents[1]/'reference/repo-manifest.txt').read_text().splitlines() if len(s)>66}
names="""cp-state-publication.c cp-notification-control.c cp-iris-status.c cp-background-device.c
cp-cold-control.c cp-parameter-state.c virtual-lens-hud.c virtual-lens-hud.h
functional-camera-control.c cp-start-state-provider.c cp-slot1-publication.c cp-parameter-view.c
cp-state-snapshot.c cp-upm-hcrn.c cp-start-state-data.c cp-full-state-snapshot.c""".split()
def fetch(name):
    file=root/(name.replace('/','_')+'.txt')
    path=name if '/' in name else 'runtime/analysis/device-models/'+name
    try:
        data=file.read_bytes() if file.is_file() else urlopen(base+path,timeout=20).read(2500000)
        actual=sha256(data).hexdigest()
        if actual!=manifest[path]:
            return [name,'digest differs']
        file.write_bytes(data)
        return [name,len(data)]
    except Exception as e:return [name,str(e)]
if __name__=='__main__':
    root.mkdir(parents=True,exist_ok=True)
    names+=['report/virtual-lens-hud/README.md','report/exposure-encoding/README.md',
        'report/control-lens-exposure-frontiers.md','report/exposure-publication-field.md',
        'runtime/analysis/menu-observe.c','runtime/analysis/headless-osd.c']
    with ThreadPoolExecutor(5) as pool: rows=list(pool.map(fetch,names))
    print(json.dumps(rows))
    if all(type(r[1])!=int for r in rows): raise SystemExit(1)
