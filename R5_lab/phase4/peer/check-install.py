"""Run from the desktop launcher with --check. Never starts a guest."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
import subprocess as sp
from stock import audit,check,HERE
from camera import rgba,FRAME,ROOT
from viewer import application
from PIL import Image

def main():
    app=application()
    check(app.platformName()=='offscreen','Qt')
    Image.frombytes('RGBA',(640,480),rgba(bytes(FRAME)))
    print('Windows | Qt, NumPy, Pillow OK')
    from check_os import inputs as boot_inputs
    inputs=boot_inputs('dualboard')
    memory=boot_inputs('dualrecall')
    from pcie.check import seed
    fixture=seed()
    check(inputs['programs']==memory['programs'] and inputs['desktop']==memory['desktop'] and
          inputs['stock_boot']==memory['stock_boot'] and inputs['scratch']==memory['scratch'] and
          inputs['image_sources']==memory['image_sources'],'boot mismatch')
    check(len(inputs['image_sources'])==5 and len(inputs['scratch'])==6,'filesystem sources')
    check(inputs['load_order']==memory['load_order'] and '/usr/kmod/pcie-if.ko' in inputs['load_order']
          and len(inputs['load_order'])==32,'original link driver')
    check(set(inputs['devices'])==set(memory['devices']) and
          {k for k,v in inputs['devices'].items()if memory['devices'][k]!=v}=={'nmnt/power'},'recall isolation')
    print('v0.4 | 5 read-only images, 6 virtual RAM volumes, original PCIe endpoint driver')
    print('Boot | original /sbin/init and /sbin/init2,',len(inputs['load_order']),'module loads')
    print('Firmware |',inputs['stock_files'],'original files,',inputs['stock_links'],'links OK')
    print('RAMFS |',inputs['ramfs'])
    print('APS-C recall |',memory['ramfs'])
    print('PCIe RAM |',fixture['size'],'bytes, counter',fixture['counter_hz'],'Hz')
    print('Board |',inputs['desktop'])
    def wsl(*args):
        cmd=['wsl.exe','-d','A7RV-Research','-u','ubuntu','--exec',*args]
        p=sp.run(cmd,cwd=ROOT,stdin=sp.DEVNULL,stdout=sp.PIPE,check=True,timeout=35)
        return p.stdout.decode('utf-8','replace').strip()
    for board in ('link',):
        v=wsl('R5_lab/phase4/peer/out/qemu-r5-'+board,'--version').splitlines()[0]
        check('11.1.2' in v,v)
        print('WSL |',board,v)
    v=wsl('python3','-B','-c','import hashlib; print(hashlib.file_digest.__name__)')
    check(v=='file_digest',v)
    print('PASS | ready for local boot')
if __name__=='__main__':main()
