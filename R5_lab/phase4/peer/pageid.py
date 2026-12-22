"""Page markers from readbacks of the Chinese A7RV guest, no OCR dependency."""
from pathlib import Path
from functools import lru_cache
import numpy as np

D=Path(__file__).resolve().parent
SPLIT={4:('detail',30),21:('detail',49),23:('detail',61),
       46:('powerpage',80),51:('powerpage',64)}
# Screen numbers were read visually. The first column is the physical
# regular file number in frames/, never a menu ID supplied to the camera.
TOUR=[74,17,19,*range(20,26),27,28,30,*range(32,51),
      *range(52,57),*range(58,74)]
GROUPS=[i for i in range(1,58) if i not in SPLIT]
if len(TOUR)!=len(GROUPS):raise RuntimeError('screen count')
REFERENCE={**dict(zip(GROUPS,(('tour',x)for x in TOUR))),**SPLIT}
def origin(name,number):
    path,=list((D/'runs'/name/'frames').glob(f'{number:03}-*.raw'))
    return path
def marker(raw):
    pixels=np.frombuffer(raw,'<u2').reshape(480,640)
    return (pixels[2:36,560:640]>>12)>=6
@lru_cache(maxsize=1)
def examples():
    samples=np.stack([marker(origin(*REFERENCE[i]).read_bytes()) for i in range(1,58)])
    if len(set(p.tobytes()for p in samples))!=57:raise ValueError('duplicate marker')
    return samples
def classify(raw):
    diff=np.count_nonzero(examples()!=marker(raw),axis=(1,2))
    best=int(diff.argmin())
    return (best+1 if diff[best]==0 else None,int(diff[best]))
if __name__=='__main__':
    for run in ('ratio','zh','tour','detail','powerpage'):
        values=[classify(p.read_bytes())[0]for p in sorted((D/'runs'/run/'frames').glob('*.raw'))]
        print(run,' '.join(str(v)for i,v in enumerate(values)if v and (i==0 or v!=values[i-1])))
