"""Archive just the current project sources used in the joint run.
Local source only. No application, O/S image, generated commands, test
inputs, mounted filesystems, extracted camera resources or saves.
"""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile,ZIP_DEFLATED
import json
BASE=Path(__file__).resolve().parents[1]
DEST=BASE.parent/'proof/v9c/sources'
def store_sources(want):
    DEST.mkdir(parents=True,exist_ok=True)
    manifest=json.dumps(want,sort_keys=True,indent=2).encode()+b'\n'
    stem=sha256(manifest).hexdigest()
    path=DEST/(stem+'.zip')
    if not path.exists():
        files={}
        for key,h in sorted(want.items()):
            f=(BASE/key).resolve()
            if not f.is_relative_to(BASE) or f.suffix not in {'.py','.inc','.h','.c','.sh'}:
                raise ValueError('unexpected source '+key)
            data=f.read_bytes()
            if sha256(data).hexdigest()!=h:raise ValueError('changed while archiving '+key)
            files[key]=data
        with ZipFile(path,'x',compression=ZIP_DEFLATED,compresslevel=4)as z:
            z.writestr('source-sha256.json',manifest)
            for key,data in files.items():z.writestr('v9c/'+key,data)
    with ZipFile(path)as z:
        if z.read('source-sha256.json')!=manifest or len(z.namelist())!=len(want)+1:
            raise ValueError('archive manifest')
        for key,h in want.items():
            if sha256(z.read('v9c/'+key)).hexdigest()!=h:raise ValueError('archive '+key)
    return dict(file=path.name,sha256=sha256(path.read_bytes()).hexdigest(),count=len(want))
