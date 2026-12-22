"""Relink a separate device experiment with the existing QEMU build products."""
from pathlib import Path
import json,hashlib,subprocess as sp,sys,shlex,os
root=Path(__file__).resolve().parent
out=root/'out'
base=Path('/opt/r5/qemu-11.1.2')
build=base/'build'
commands=json.loads(sp.check_output(['ninja','-t','compdb','-x'],cwd=build))
obj='libsystem_arm.a.p/hw_arm_virt.c.o'
exe='qemu-system-aarch64'
def command(target):
    match=[e for e in commands if e['output']==target]
    if len(match)!=1:raise RuntimeError(target)
    args=shlex.split(match[0]['command'])
    if args[0]!='cc' or args[args.index('-o')+1]!=target:raise ValueError(args[:6])
    return args
compile_args=command(obj)
link=command(exe)
print('link',link[:8],len(link),[a for a in link if 'libsystem_arm.a'==a or 'hw_arm_virt.c' in a])
if '--check' in sys.argv:sys.exit(0)
if link.count(obj)!=1:raise RuntimeError('QEMU linkage changed')
source=(base/'hw/arm/virt.c').read_text()
anchor='static void machvirt_init(MachineState *machine)'
hook='    create_gic(vms, sysmem);'
if source.count(anchor)!=1 or source.count(hook)!=1:raise RuntimeError('Unsupported virt board')
version=sys.argv[1] if len(sys.argv)>1 else 'observe'
if version not in ('observe','pe','sp','compact','video'):raise ValueError(version)
inc='observe.inc' if version=='observe' else 'gpe.inc'
dest=out/('qemu-r5-gfx' if version=='observe' else 'qemu-r5-'+version)
extra='' if version=='observe' else ', qdev_get_gpio_in(vms->gic, 22)'
source=source.replace(anchor,'#include "'+inc+'"\n'+anchor).replace(hook,hook+'\n    r5_gfx_install(sysmem, OBJECT(vms)'+extra+');')
if version=='video':
    source=source.replace(anchor,'#include "sysv.inc"\n'+anchor).replace(hook,hook+'\n    r5_video_install(sysmem, OBJECT(vms), qdev_get_gpio_in(vms->gic, 37));')
import tempfile
out.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(prefix='r5-graphics-') as name:
    temp=Path(name)
    src=temp/'virt-gfx.c'
    src.write_text(source)
    args=compile_args[:]
    if version in ('sp','compact','video'):args.append('-DR5_SP=1')
    if version in ('compact','video'):args.append('-DR5_SHORT=1')
    args[args.index('../hw/arm/virt.c')]=str(src)
    for option,file in [('-o','virt-gfx.o'),('-MQ','virt-gfx.o'),('-MF','virt-gfx.d')]:
        args[args.index(option)+1]=str(temp/file)
    args.extend(['-iquote',str(base/'hw/arm'),'-iquote',str(root)])
    sp.run(args,cwd=build,check=True)
    link[link.index(obj)]=str(temp/'virt-gfx.o')
    link[link.index('-o')+1]=str(dest)
    sp.run(link,cwd=build,check=True)
print(hashlib.sha256(dest.read_bytes()).hexdigest())
