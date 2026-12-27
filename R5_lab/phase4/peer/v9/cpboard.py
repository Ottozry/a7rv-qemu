"""Relink the existing QEMU 11.1.2 ARM build with a private CP board.
Only temporary files, and the dedicated out/qemu-r5-cp9, are written."""
from pathlib import Path
import hashlib, json, os, shlex, shutil, subprocess as sp, tempfile, sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'pcie'))
from reference import item,BASE_DIR
from factory9 import include
Q=Path('/opt/r5/qemu-11.1.2')
BUILD=Q/'build'
DEST=HERE.parent/'out/qemu-r5-cp9'
def build():
    compdb=json.loads(sp.check_output(['ninja','-t','compdb','-x'],cwd=BUILD))
    def command(name):
        row,=[r for r in compdb if r['output']==name]
        args=shlex.split(row['command'])
        if args[0]!='cc' or args[args.index('-o')+1]!=name:raise RuntimeError(name)
        return args
    obj='libsystem.a.p/hw_core_null-machine.c.o'
    cc=command(obj)
    link=command('qemu-system-aarch64')
    source=(Q/'hw/core/null-machine.c').read_text()
    def change(a,b):
        nonlocal source
        if source.count(a)!=1:raise RuntimeError(a)
        source=source.replace(a,b)
    change('mc->max_cpus = 1;', 'mc->max_cpus = 4;')
    change('if (mch->cpu_type) {', 'for (unsigned core=0; mch->cpu_type && core<mch->smp.cpus; ++core) {')
    change('static void machine_none_init(', '#include "chip.inc"\nstatic void machine_none_init(')
    change('if (mch->kernel_filename) {','r5_cp_devices(mch);\n    if (mch->kernel_filename) {')
    with tempfile.TemporaryDirectory(prefix='r5-cp9-') as td:
        t=Path(td)
        include(t/'pins9.h')
        for src in ('registers.h','registers.c','lli.h','lli.c'):
            (t/src).write_bytes(item(BASE_DIR+src))
        sp.run(['cc','-std=gnu11','-O2','-fPIE','-c','registers.c','lli.c'],cwd=t,check=True)
        (t/'cp.c').write_text(source)
        cc[cc.index('../hw/core/null-machine.c')]=str(t/'cp.c')
        for key,file in [('-o','cp.o'),('-MQ','cp.o'),('-MF','cp.d')]:
            cc[cc.index(key)+1]=str(t/file)
        cc+=['-iquote',str(HERE),'-iquote',str(t)]
        sp.run(cc,cwd=BUILD,check=True)
        # The locally installed AArch64 build excludes DesignWare I2C.
        # Link its unmodified controller only into this private target.
        extra=[]
        if not (BUILD/'libsystem.a.p/hw_i2c_designware_i2c.c.o').exists():
            dw=cc.copy()
            dw[dw.index(str(t/'cp.c'))]='../hw/i2c/designware_i2c.c'
            for key,file in [('-o','dw.o'),('-MQ','dw.o'),('-MF','dw.d')]:
                dw[dw.index(key)+1]=str(t/file)
            sp.run(dw,cwd=BUILD,check=True)
            extra.append(str(t/'dw.o'))
        if link.count(obj)!=1:raise RuntimeError(obj)
        pos=link.index(obj)
        link[pos:pos+1]=[str(t/name) for name in ('cp.o','registers.o','lli.o')]+extra
        link[link.index('-o')+1]=str(t/'qemu')
        sp.run(link,cwd=BUILD,check=True)
        tmp=DEST.with_suffix('.next')
        shutil.copyfile(t/'qemu',tmp)
        if not os.access(tmp,os.X_OK):tmp.chmod(0o755)
        tmp.replace(DEST)
    print(DEST.name,hashlib.sha256(DEST.read_bytes()).hexdigest())
if __name__=='__main__':build()
