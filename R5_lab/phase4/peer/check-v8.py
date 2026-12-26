"""Read-only check of the v0.8 launch path. No boot and no device capture."""
import json,os,hashlib,subprocess as sp,zipfile
os.environ['QT_QPA_PLATFORM']='offscreen'
import cv2
from viewer8 import application,CameraWindow,Chooser,choose
from camera import ROOT,Guide
from stock import digest,check,HERE,FW
from v6.firmware import KERNEL
from v6.library import inspect_image,candidates
from v6.power import preferences
from v8.firmware import prior_body
from v7.boot import IMAGE,RESOURCE,SHA,RESOURCE_SHA
from body_store import decode,directory

def main():
    app=application()
    app.setQuitOnLastWindowClosed(False)
    p=Chooser()
    p.show()
    app.processEvents()
    profiles=p.items[:]
    check(profiles and profiles[0]==choose('stock') and len(set(b.user for b in profiles))==len(profiles),'boot catalog')
    check(len(profiles)==len(list(candidates())) and all(b.user.startswith('v8_') for b in profiles),'desktop catalog')
    p.reject()
    check(digest(FW/'fs/nflasha3/vmlinux.bin')==KERNEL,'kernel identity')
    check(all(len(Guide(lang,True).steps)>10 for lang in ('cn','zh','en')),'first setup')
    w=CameraWindow(profiles[0])
    w.resize(998,602)
    w.show()
    app.processEvents()
    check(len(w.wheels)==4 and len(w.depth_buttons)==2 and w.width()<=998 and w.height()<=602,'desktop controls')
    check(not w.quick.isChecked() and w.quick.isVisible() and w.number_layer,'standby and display')
    check(w.card.isVisible() and 'F12' in w.save_button.text(),'SD reader and screen capture')
    w.close()
    for b in profiles:
        b.check_body(b.user)
        check(digest(b.path)==b.sha and inspect_image(b.path)==b.ap,b.title)
        path=directory(b.user)/'body.bin'
        saved=path if path.is_file() else prior_body(path)
        if saved:preferences(decode(saved.read_bytes()))
        print('OK  ',b.title,b.sha[:20],'saved' if path==saved else 'prior copy on first boot' if saved else 'empty')
    accepted=json.loads((HERE/'v8/version.json').read_bytes())
    check(accepted['cpapp-b.bin']==SHA and accepted['cpImg.dat']==RESOURCE_SHA,'stock CP manifest')
    files=[HERE/'out'/name for name in ('sd-observer.so','qemu-r5-v8','qemu-r5-cp7','sd8.cpio','pixels8.so')]
    files.extend([IMAGE,RESOURCE,HERE/'v7/_linux/unicorn/lib/libunicorn.so.2'])
    for path in files:
        actual=digest(path)
        check(accepted[path.name]==actual,'与验收的 v0.8 文件不同，请核对 '+path.name)
        print(path.name,actual)
    wheel,=(HERE/'v7/wheels').glob('unicorn-2.1.4-*.whl')
    check(digest(wheel)==accepted['unicorn-2.1.4-wheel'],'Unicorn 2.1.4')
    with zipfile.ZipFile(wheel) as package:
        for name in package.namelist():
            if name.startswith('unicorn/') and name.endswith('.py'):
                check((HERE/'v7/_linux'/name).read_bytes()==package.read(name),'ARM runtime '+name)
    wheel,=(HERE/'v8/wheels').glob('pillow-*.whl')
    check(digest(wheel)==accepted['pillow-wheel'],'Pillow wheel')
    with zipfile.ZipFile(wheel) as package:
        for name in package.namelist():
            if name.startswith(('PIL/','pillow.libs/')) and not name.endswith('/'):
                check(digest(HERE/'v8/_linux'/name)==hashlib.sha256(package.read(name)).hexdigest(),'image runtime '+name)
    for name,sha in accepted['source'].items():
        check(digest(HERE/name)==sha,'source '+name)
    wsl=['wsl.exe','-d','A7RV-Research','-u','ubuntu','--exec']
    for exe in ('qemu-r5-v8','qemu-r5-cp7'):
        line=sp.check_output(wsl+['R5_lab/phase4/peer/out/'+exe,'--version'],cwd=ROOT,timeout=45)
        check(b'11.1.2' in line,'WSL QEMU')
    code=('import sys;sys.path.insert(0,"R5_lab/phase4/peer");'
          'from v7.core import uc;print(uc.__version__,uc.__file__);uc.Uc(uc.UC_ARCH_ARM,uc.UC_MODE_ARM)')
    line=sp.check_output(wsl+['python3','-B','-c',code],cwd=ROOT,timeout=35)
    check(b'2.1.4' in line and b'v7/_linux/unicorn/' in line,'ARM runtime')
    code=('import sys;sys.path.insert(0,"R5_lab/phase4/peer");'
          'from v8 import codec;from v8.power import PORT_SIZE;import ctypes;'
          'ctypes.CDLL("R5_lab/phase4/peer/out/pixels8.so").sample8;'
          'print(codec.Image.__version__,codec.Image.__file__,PORT_SIZE)')
    line=sp.check_output(wsl+['python3','-B','-c',code],cwd=ROOT,timeout=35)
    check(b'13.0.0' in line and b'v8/_linux/PIL/' in line and b'77594624' in line,'still engine')
    print('PASS | ILCE-7RM5 v0.8 | AP + CP 4.00 |',len(profiles),'profiles | SD / ARW / JPEG / Qt / OpenCV',cv2.__version__)
if __name__=='__main__':main()
