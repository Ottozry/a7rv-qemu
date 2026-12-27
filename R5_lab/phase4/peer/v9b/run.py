"""Isolated CP boot. Frozen baseline is never overwritten."""
from pathlib import Path
import sys,argparse
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'v9'))
import ram as resident
class RoundB(resident.Instance):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.meta['campaign']='v0.9-b'
        self.meta['harness']=resident.digest(Path(__file__))
        self.meta['board_source']={p.name:resident.digest(p) for p in HERE.iterdir()
                                   if p.suffix in ('.py','.inc','.h','.c') and p.name!='audit.py'}
def run():
    ap=argparse.ArgumentParser()
    ap.add_argument('test')
    ap.add_argument('--seconds',type=float,default=34)
    ap.add_argument('--peek',action='append',default=[])
    a=ap.parse_args()
    a.peek.extend(['/1wx 0x195e9dc','/6wx 0x193e9f4','/4wx 0x194ca14','/4wx 0x242d8000']+
                  [f'/4wx {0x19d41a8+0x878*i:#x}' for i in range(4)])
    a.config=True
    a.backup='local'
    a.level=2
    a.shift=1
    a.board='qemu-r5-cp9b'
    resident.Instance=RoundB
    resident.HERE=HERE
    resident.run(a)
if __name__=='__main__':run()
