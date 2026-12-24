"""Local, read-only preflight. No WSL launches of camera guests and no capture devices."""
import os,json
os.environ['QT_QPA_PLATFORM']='offscreen'
import subprocess as sp
from pathlib import Path
import cv2
from viewer6 import application,CameraWindow,Chooser,choose
from camera import ROOT,Guide
from stock import digest,check,HERE,FW
from v6.firmware import KERNEL
from v6.library import inspect_image,candidates
from v6.stream import font
from body_store import decode,directory
from v6.power import preferences

def main():
    app=application()
    app.setQuitOnLastWindowClosed(False)
    p=Chooser()
    p.show()
    app.processEvents()
    profiles=list(candidates())
    check(profiles and profiles[0]==choose('stock') and len(set(b.user for b in profiles))==len(profiles),'boot catalog')
    check(len(p.items)==len(profiles),'desktop catalog')
    p.reject()
    check(digest(FW/'fs/nflasha3/vmlinux.bin')==KERNEL,'kernel identity')
    check(len(font())==73728,'LCD glyphs')
    check(all(len(Guide(lang,True).steps)>10 for lang in ('cn','zh','en')),'first setup')
    w=CameraWindow(profiles[0])
    w.resize(998,602)
    w.show()
    app.processEvents()
    check(len(w.wheels)==4 and len(w.depth_buttons)==2 and w.width()<=998 and w.height()<=602,'desktop controls')
    w.close()
    for b in profiles:
        check(digest(b.path)==b.sha and inspect_image(b.path)==b.ap,b.title)
        path=directory(b.user)/'body.bin'
        if path.is_file():preferences(decode(path.read_bytes()))
        print('OK  ',b.title,b.sha[:20],'saved' if path.is_file() else 'empty')
    accepted=json.loads((HERE/'v6/version.json').read_bytes())
    for name in ('cp-observer.so','qemu-r5-v6'):
        actual=digest(HERE/'out'/name)
        check(accepted[name]==actual,'与验收的 v0.6 构建不同，请核对本机编译记录 '+name)
        print(name,actual)
    line=sp.check_output(['wsl.exe','-d','A7RV-Research','-u','ubuntu','--exec',
         'R5_lab/phase4/peer/out/qemu-r5-v6','--version'],cwd=ROOT,timeout=45)
    check(b'11.1.2' in line,'WSL QEMU')
    print('PASS | ILCE-7RM5 v0.6 | kernel 4.00 |',len(profiles),'profiles | Qt / OpenCV',cv2.__version__)
if __name__=='__main__':main()

