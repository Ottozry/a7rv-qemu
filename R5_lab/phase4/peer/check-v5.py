"""Read-only preflight. Never launches a guest or changes an instance."""
import os,subprocess as sp
os.environ['QT_QPA_PLATFORM']='offscreen'
from stock import HERE,check
from media.audit import archive
from camera import ROOT,Guide
from viewer5 import BodyWindow,application
from body_store import directory,decode
def main():
    app=application()
    w=BodyWindow()
    w.show()
    app.processEvents()
    check(len(w.wheels)==4 and len(w.depth_buttons)==2,'controls')
    check([len(Guide(s,True).steps) for s in ['cn','zh','en']]==[18,17,13],'guides')
    w.close()
    info=archive('v5')
    check(info['desktop']=='b4184a55d94be3af22d78fe530cc6bccd3060e7d24a4df5deee89238cbeb555f','v5 board')
    print('v0.5 | Qt and controls OK | 5 original images |',info['stock_files'],'files')
    print('Board',info['desktop'])
    print('Boot',info['ramfs'])
    slot=directory('main')/'body.bin'
    if slot.exists():decode(slot.read_bytes())
    print('Settings', 'verified' if slot.exists() else 'new body')
    line=sp.check_output(['wsl.exe','-d','A7RV-Research','-u','ubuntu','--exec',
        'R5_lab/phase4/peer/out/qemu-r5-v5','--version'],cwd=ROOT,timeout=35)
    check(b'11.1.2' in line,'WSL QEMU')
    print('PASS | offline ILCE-7RM5 4.00')
if __name__=='__main__':main()
