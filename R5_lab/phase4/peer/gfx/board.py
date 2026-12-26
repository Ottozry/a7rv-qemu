"""Build a private QEMU binary for the virtual GPE. Does not replace installed QEMU."""
import json,shlex,sys,subprocess as sp,tempfile,hashlib
from pathlib import Path
G=Path(__file__).resolve().parent
MENU=G.parents[1]/'menu'
OUT=G.parent/'out'
Q=Path('/opt/r5/qemu-11.1.2')
B=Q/'build'
variant=sys.argv[1] if len(sys.argv)>1 else 'ring'
card=variant=='v8'
native=variant in ('v7','v8')
live=variant=='v6' or native
portable=variant=='v5' or live
if portable:variant='link'
board='body' if variant in ('controllers','ports','link') else variant
pci_board=board in ('vlink','station','pll','scu','engine','body')
kind='dial' if pci_board else variant
keys=kind in ('pad','buttons','screen','tone','panel','desktop','dial')
draws=kind in ('sprite','tiles') or keys
slotted=kind in ('fifo','route','reset','apcore') or draws
if kind not in ('ring','words','scan','io','alias','ldec') and not slotted:raise ValueError(kind)
dest=OUT/('qemu-r5-'+variant)
if portable:dest=OUT/'qemu-r5-v5'
if live:dest=OUT/'qemu-r5-v6'
if native:dest=OUT/'qemu-r5-v7'
if card:dest=OUT/'qemu-r5-v8'
def compile():
    table=json.loads(sp.check_output(['ninja','-t','compdb','-x'],cwd=B))
    def command(target):
        rows=[m for m in table if m['output']==target]
        if len(rows)!=1:raise ValueError(target)
        args=shlex.split(rows[0]['command'])
        if args[0]!='cc' or args[args.index('-o')+1]!=target:raise ValueError(target)
        return args
    old='libsystem_arm.a.p/hw_arm_virt.c.o'
    cc=command(old)
    link=command('qemu-system-aarch64')
    s=(Q/'hw/arm/virt.c').read_text()
    init='static void machvirt_init(MachineState *machine)'
    start='    create_gic(vms, sysmem);'
    if s.count(init)!=1 or s.count(start)!=1:raise ValueError('unsupported virt')
    hook=s.replace(init,'#include "engine.inc"\n#include "sysv.inc"\n'+init)
    hook=hook.replace(start,start+'''
    r5_gfx_install(sysmem,OBJECT(vms),qdev_get_gpio_in(vms->gic,22));
    r5_video_install(sysmem,OBJECT(vms),qdev_get_gpio_in(vms->gic,37));''')
    gpu=(MENU/'gpe.inc').read_text()
    if kind in ('desktop','dial'):
        # LIRO installs the SPI routing during camera application startup.
        # Don't fire a one-shot PE completion into a disabled edge input.
        gpu=gpu.replace('#include "pe.h"', '#include "hw/intc/arm_gic_common.h"\n#include "pe.h"')
        gpu=gpu.replace('unsigned level;', 'unsigned level; GICState *dist; unsigned deferred,edges;')
        gpu=gpu.replace('static void r5_signal(', '#include "edge.inc"\nstatic void r5_signal(')
        gpu=gpu.replace('g->level=next;', 'if(next && !r5_edge_ready(g))return;\n        g->level=next;')
        hook=hook.replace('r5_video_install(sysmem', 'if (r5_gfx) r5_gfx->dist=ARM_GIC_COMMON(vms->gic);\n    r5_video_install(sysmem')
    if kind in ('alias','ldec') or slotted:
        hook=hook.replace('#include "engine.inc"','#include "engine.inc"\n#include "mirror.inc"')
        hook=hook.replace('r5_video_install(sysmem','r5_ddr_mirror(sysmem,OBJECT(vms),machine->ram);\n    r5_video_install(sysmem')
        if kind=='ldec' or slotted:
            header=G.parent/'reference/397cf29fbb9f26719e746aa5bb384d2c47fe715c/a6700-ldec-lz77.h.txt'
            if hashlib.sha256(header.read_bytes()).hexdigest()!='c2c379741a32a3afaa43d60859e6ad5062c6e97961487c80d80b3dd25f4a5ce1':
                raise ValueError('pinned stream decoder')
            hook=hook.replace('#include "mirror.inc"','#include "mirror.inc"\n#include "media.inc"')
            hook=hook.replace('r5_video_install(sysmem','r5_media_install(sysmem,vms);\n    r5_video_install(sysmem')
            if keys:
                hook=hook.replace('#include "media.inc"','#include "media.inc"\n#include "pad.inc"')
                hook=hook.replace('r5_video_install(sysmem','r5_pad_install(sysmem,vms);\n    r5_video_install(sysmem')
    if kind in ('io','alias'):
        hook=hook.replace('#include "engine.inc"','#include "engine.inc"\n#include "io.inc"')
        hook=hook.replace('r5_video_install(sysmem','r5_io_install(sysmem,OBJECT(vms));\n    r5_video_install(sysmem')
    anchor='static uint64_t r5_gfx_read'
    point='    g->writes[idx]++;'
    if kind in ('ring','words'):
        gpu=gpu.replace(anchor,'#include "ring.inc"\n'+anchor)
        gpu=gpu.replace(point,point+'\n    if (addr==0x78 && v) r5_door(g,v);')
    else:
        gpu=gpu.replace('#include "pe.h"','#include "cm.h"')
        gpu=gpu.replace('R5Engine engine;', 'R5Engine engine;\n    R5Cmf cm;')
        gpu=gpu.replace(anchor,'#include "draw.inc"\n'+anchor)
        gpu=gpu.replace(point,point+'\n    if (addr==0x78) { r5_door(g,v);return; }')
    if pci_board:
        sys.path.insert(0,str(G.parent))
        from pcie.build import topology,models
        hook=topology(hook)
    if portable:
        hook=hook.replace(init,'#include "body-store.inc"\n'+init)
        hook=hook.replace(start,start+'\n    r5_body_store(sysmem,OBJECT(vms));')
    with tempfile.TemporaryDirectory(prefix='r5-ring-') as temp:
        t=Path(temp)
        c=t/'virt-r5.c'
        c.write_text(hook)
        (t/'engine.inc').write_text(gpu)
        cc[cc.index('../hw/arm/virt.c')]=str(c)
        for k,v in [('-o','virt-r5.o'),('-MQ','virt-r5.o'),('-MF','virt-r5.d')]:cc[cc.index(k)+1]=str(t/v)
        cc+=['-DR5_SP=1','-DR5_SHORT=1','-iquote',str(Q/'hw/arm'),'-iquote',str(G),'-iquote',str(MENU)]
        if kind=='words':cc+=['-DR5_WORDS']
        if slotted and kind!='fifo':cc+=['-DR5_IRQ_TARGETS']
        if draws:cc+=['-DR5_SPRITES']
        if draws and kind!='sprite':cc+=['-DR5_CAPTURE_BATCH']
        if keys:cc+=['-DR5_PAD_BOARD']
        if keys and kind!='pad':cc+=['-DR5_BOARD_BUTTONS']
        if kind in ('screen','tone','panel','desktop','dial'):cc+=['-DR5_SCREEN']
        if kind in ('desktop','dial'):cc+=['-DR5_DESKTOP']
        if kind=='dial':cc+=['-DR5_DIAL']
        if board in ('station','pll','scu','engine','body'):cc+=['-DR5_STATION']
        if board in ('pll','scu','engine','body'):cc+=['-DR5_IMAGE_CLOCK','-iquote',str(G.parent/'pcie')]
        if board in ('scu','engine','body'):cc+=['-DR5_AV_TABLE']
        if board in ('engine','body'):cc+=['-DR5_PANEL_DMA']
        if board=='body':cc+=['-DR5_LIRO_DISPLAY']
        if variant in ('controllers','ports','link'):cc+=['-DR5_DDRC']
        if variant in ('ports','link'):cc+=['-DR5_USB_OFFLINE']
        if variant=='link':cc+=['-DR5_TRANSPORT','-iquote',str(G.parent/'transport')]
        if live:cc+=['-DR5_LIVE','-iquote',str(G.parent/'v6')]
        if native:cc+=['-DR5_NATIVE_AE','-iquote',str(G.parent/'v7')]
        if card:cc+=['-DR5_CARD','-iquote',str(G.parent/'v8')]
        sp.run(cc,cwd=B,check=True,stdout=sp.PIPE,stderr=sp.PIPE)
        if link.count(old)!=1:raise ValueError('link input')
        link[link.index(old)]=str(t/'virt-r5.o')
        if pci_board:
            i=link.index(str(t/'virt-r5.o'))+1
            link[i:i]=models(t,cc,B)
        if slotted:
            # PL330 DMAEND on this virtual board only. Queued transfers must
            # finish before dropping any residual bytes at the end of a burst.
            # See AlphaPrism E9442/9443. Keep all installed objects unchanged.
            obj='libsystem.a.p/hw_dma_pl330.c.o'
            dc=command(obj)
            src=(Q/'hw/dma/pl330.c').read_text()
            a=src.index('static void pl330_fifo_tagged_remove')
            z=src.index('/* Read-Write Queue',a)
            remove=src[a:z]
            old_loop='for (n = 0; n < s->num; n++)'
            if remove.count(old_loop)!=1:raise ValueError('unexpected MFIFO compaction')
            remove=remove.replace(old_loop,'for (int count = s->num, n = 0; n < count; n++)')
            remove=remove.replace('int i, t, n;','int i, t;')
            src=src[:a]+remove+src[z:]
            a=src.index('static void pl330_dmaend(')
            z=src.index('static void pl330_dmaflushp',a)
            end=src[a:z]
            cond='pl330_fifo_has_tag(&s->fifo, ch->tag) ||\n            '
            action='pl330_fifo_tagged_remove(&s->fifo, ch->tag);'
            if end.count(cond)!=1 or end.count(action)!=1:raise ValueError('DMAEND source drift')
            end=end.replace(cond,'').replace(action,'if (pl330_fifo_has_tag(&s->fifo, ch->tag)) {\n        '+action+'\n    }')
            (t/'pl330-r5.c').write_text(src[:a]+end+src[z:])
            dc[dc.index('../hw/dma/pl330.c')]=str(t/'pl330-r5.c')
            for k,v in [('-o','pl330-r5.o'),('-MQ','pl330-r5.o'),('-MF','pl330-r5.d')]:dc[dc.index(k)+1]=str(t/v)
            dc+=['-iquote',str(Q/'hw/dma')]
            sp.run(dc,cwd=B,check=True,stdout=sp.PIPE,stderr=sp.PIPE)
            if link.count(obj)!=1:raise ValueError('PL330 link input')
            link[link.index(obj)]=str(t/'pl330-r5.o')
        link[link.index('-o')+1]=str(t/dest.name)
        sp.run(link,cwd=B,check=True,stdout=sp.PIPE,stderr=sp.PIPE)
        import shutil
        if live:
            temp_board=dest.with_suffix('.next')
            shutil.copyfile(t/dest.name,temp_board)
            temp_board.replace(dest)
        else:shutil.copyfile(t/dest.name,dest)
        import os
        if not os.access(dest,os.X_OK):dest.chmod(0o755)
    print(dest.name,hashlib.sha256(dest.read_bytes()).hexdigest())
try:compile()
except sp.CalledProcessError as e:
    print((e.stderr or b'')[-1400:].decode(errors='replace'))
    sys.exit(1)
