"""Cold boot the offline lab, preserving each first capture."""
from pathlib import Path
import os,sys,re,json,struct,time
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'menu'))
import launch as base
from peer_profiles import BRIDGES, RESERVED, GPIOS, OSD, SCREENS, DIALS, IMAGERS, LINKS, SYSTEMS, NATIVE, BODY
from peer_profiles import OS,RECALL,ENDPOINT
PAD_RUNS={'pad':'edued','card':'cced','readpad':'ced','buttons':'ddueum','slot':'cced'}
PAD_RUNS['keypad']='dduuedurme'
PAD_RUNS['l2']='dduudeme'
PAD_RUNS['l3']='dduudeme'
PAD_RUNS['firstswap']='dduuedurme'

class Peer(base.Menu):
    def __init__(self,name,profile):
        super().__init__('origin')
        for key in (name,profile):
            if not re.fullmatch(r'[a-z][a-z0-9_]{0,31}',key):raise ValueError(key)
        self.name=name
        self.profile=profile
        self.selected=None
        self.crop=None
        self.controllers=()
        self.usb='core'
        self.report_init=False
        self.dma32=name in ('dmalow','dmamid','dmamin','dmawide')
        self.pad=name in PAD_RUNS or profile in GPIOS
        self.taps=os.environ.get('R5_TAPS',PAD_RUNS.get(name,''))
        keys=r'[euldrmpcxfiqv1-5]{0,100}' if profile in DIALS else r'[euldrmpcxf]{0,100}'
        if not re.fullmatch(keys,self.taps):raise ValueError('button sequence')
        self.draws=self.pad or name in ('sprite','tiles')
        self.alias=self.draws or name in ('alias','ldec','irq','fifo','gic','route','reset','apcore')
        self.ap_base={'dmalow':0x4c0000000,'dmamid':0x460000000}.get(name,0x440000000)
        self.ap_size=0x78000000 if name=='dmawide' else 0x40000000
        if name=='ring' or profile=='factory':base.run.q='phase4/peer/out/qemu-r5-ring'
        if name=='words' or profile in BRIDGES:base.run.q='phase4/peer/out/qemu-r5-words'
        if name=='scan' or profile in BRIDGES[2:]:base.run.q='phase4/peer/out/qemu-r5-scan'
        if name=='io' or profile in BRIDGES[13:]:base.run.q='phase4/peer/out/qemu-r5-io'
        if name in ('alias','ldec'):base.run.q='phase4/peer/out/qemu-r5-'+name
        if name=='irq':base.run.q='phase4/peer/out/qemu-r5-ldec'
        if name in ('fifo','route','reset','sprite'):base.run.q='phase4/peer/out/qemu-r5-'+name
        if name=='gic':base.run.q='phase4/peer/out/qemu-r5-fifo'
        if name=='apcore':base.run.q='phase4/peer/out/qemu-r5-apcore'
        if self.draws:base.run.q='phase4/peer/out/qemu-r5-'+name
        if self.pad:base.run.q='phase4/peer/out/qemu-r5-pad'
        if profile=='buttons' or profile in GPIOS:base.run.q='phase4/peer/out/qemu-r5-buttons'
        if profile in SCREENS:base.run.q='phase4/peer/out/qemu-r5-panel'
        if profile in DIALS:base.run.q='phase4/peer/out/qemu-r5-dial'
        if profile in LINKS:base.run.q='phase4/peer/out/qemu-r5-vlink'
        if profile=='station':base.run.q='phase4/peer/out/qemu-r5-station'
        if profile=='station' and os.environ.get('R5_BOARD_CLOCK')=='1':
            base.run.q='phase4/peer/out/qemu-r5-pll'
        if profile in NATIVE or (profile=='station' and os.environ.get('R5_BOARD_CLOCK')=='2'):
            base.run.q='phase4/peer/out/qemu-r5-scu'
        if profile in NATIVE and (profile not in ('scanout','panellist') or os.environ.get('R5_PANEL_DMA')=='1'):
            base.run.q='phase4/peer/out/qemu-r5-engine'
        if profile in BODY:base.run.q='phase4/peer/out/qemu-r5-body'
        if profile in OS:
            self.controllers=('wdt','ddrc','usb')
            self.usb='full'
            base.run.q='phase4/peer/out/qemu-r5-'+('link' if profile in ENDPOINT else 'ports')
        if name=='target':raise ValueError('retired diagnostic. use route')
        self.output=Path('phase4/peer/runs')/name
        if (self.output/'guest.json').is_file():self.output=Path('phase4/peer/latest')/name
        self.archive=Path('phase4/peer/build')/(profile+'.cpio')
        self.card8=False
        self.interactive=False
        self.heartbeat=False
        self.last_beat=None
        self.last_tick=time.monotonic()
        self.log_mark=0
    def progress(self,block,end,t):
        # Approximate wall clock for major guest events. Only names, no payload.
        if self.log_mark==end:return
        for m in re.finditer(rb'open screen: [A-Za-z_0-9]+ -> [A-Za-z_0-9]+|R5_(?:TEST_END|LAB_READY|BOOTIN_BEGIN|OSD_READY|OSD_SWAP seq=[0-9]+ |LAB_FAILED)|Entering exception monitor|Internal error: Oops|Kernel panic',block):
            if end-len(block)+m.end()<=self.log_mark:continue
            with (self.output/'events.tsv').open('a') as f:f.write(f'{t:.2f}\t{m[0].decode().strip()}\n')
        self.log_mark=end
    def verify_display(self,serial,observed):
        if self.profile not in SCREENS or not (self.output/'gpe.log').exists():return {}
        from panel_proof import inspect
        return inspect(self.output,serial,observed)
    def desktop(self):
        if self.profile not in SCREENS:raise ValueError('desktop needs a display')
        if self.profile in LINKS and self.profile not in SYSTEMS:raise ValueError('experimental link is diagnostic only')
        from lifecycle import Lifecycle
        self.heartbeat=True
        self.output=Path('phase4/peer/sessions')/self.name
        self.lifecycle=Lifecycle(self.output)
        base.run.q='phase4/peer/out/qemu-r5-'+('dial' if self.profile in DIALS else 'desktop')
        if self.profile=='vpeer':base.run.q='phase4/peer/out/qemu-r5-vlink'
        if self.profile=='station':base.run.q='phase4/peer/out/qemu-r5-station'
        if self.profile in BODY:base.run.q='phase4/peer/out/qemu-r5-body'
        if self.profile in OS:base.run.q='phase4/peer/out/qemu-r5-ports'
        if self.profile in ENDPOINT:base.run.q='phase4/peer/out/qemu-r5-link'
        if self.profile=='v5':
            from body_store import BodyPower
            self.lifecycle=BodyPower(self.output)
            base.run.q='phase4/peer/out/qemu-r5-v5'
            # Explicitly separate AP-only lab bodies from the normal v0.5 body.
            instance=(self.output/'instance').read_text('ascii')
            if (self.output/'firmware.json').is_file():
                self.card8=instance.startswith(('v8_','q8_'))
                self.native_cp=self.card8 or instance.startswith(('v7_','q7_'))
                if self.card8:
                    from v8.firmware import selected
                    from v8.power import CardPower as ImagingPower
                elif self.native_cp:
                    from v7.firmware import selected
                    from v7.power import ArmPower as ImagingPower
                else:
                    from v6.firmware import selected
                    from v6.power import ImagingPower
                self.selected=selected(self.output,instance)
                self.archive=self.selected.path.relative_to(HERE.parents[1])
                # Console, diagnostics and guest serial remain separate.
                self.lifecycle=ImagingPower(self.output,os.dup(1))
                os.dup2(2,1)
                base.run.q='phase4/peer/out/qemu-r5-v7' if self.native_cp else 'phase4/peer/out/qemu-r5-v6'
                if self.card8:base.run.q='phase4/peer/out/qemu-r5-v8'
            elif instance.startswith(('v6_','q6_','v7_','q7_','v8_','q8_')):
                raise ValueError('missing firmware selection')
            elif re.fullmatch('ha483_[a-z0-9_]{1,18}',instance):
                from community.images import select
                self.archive,info=select(Path('phase4/peer/community'),instance)
                print('HEARTS_ACE_AP_483',info['ap'],flush=True)
    def stop_requested(self):
        if (self.output/'stop').exists():return True
        if self.heartbeat:
            self.lifecycle.tick()
            stamp=self.output/'active'
            if not stamp.is_file():return True
            beat=stamp.stat().st_mtime_ns
            if beat!=self.last_beat:
                self.last_tick=time.monotonic()
                self.last_beat=beat
            return time.monotonic()-self.last_tick>75
        return False
    def board(self,tree,meta):
        super().board(tree,meta)
        use_soc_time=self.profile in ('station',)+NATIVE or self.profile=='vpeer' and self.heartbeat
        if use_soc_time or (os.environ.get('R5_SOC_TIMER')=='1' and self.profile in DIALS):
            # Both the CPU's counter rate and device tree must change.
            # Updating just the device tree would distort Linux timeouts.
            source=base.run.fw/'tar/0800_appli/setting/cxd90057.dtb'
            wanted=base.run.dt_read(source.read_bytes())['/timer']['clock-frequency']
            if wanted!=struct.pack('>I',2000000):raise ValueError('unexpected counter rate')
            tree['/timer']['clock-frequency']=wanted
            meta['counter_hz']=2000000
            meta['timer_source']=base.run.firmware(source)
        if self.profile in LINKS:
            from pcie.board import extend
            stock=base.run.fw/'tar/0800_appli/setting/cxd90057.dtb'
            extend(tree,base.run.dt_read(stock.read_bytes()),meta)
        if self.pad:
            addr=0xf1040000
            meta['io_windows']['adc']=[addr,0x2000]
            tree['/r5-pbl-adc']={'device_type':b'iomap\0','phys':base.run.be(addr),
                'virt':base.run.be(0xffffffff00000000+addr),'size':base.run.be(8192),'memtype':struct.pack('>I',1)}
        if self.profile in NATIVE or (str(base.run.q).endswith('/qemu-r5-scu') and os.environ.get('R5_STATIC_IO')=='1'):
            from pcie.board import io_map
            io_map(tree,base.run.dt_read(stock.read_bytes()),meta)
        if 'usb' in self.controllers and self.usb!='none':
            from pcie.usb import usb_tree
            usb_tree(tree,base.run.dt_read(stock.read_bytes()),self.usb,meta)
    def reserve(self,line,meta):
        if self.profile not in RESERVED:return line
        if self.profile in IMAGERS:
            # The guest calls the PCI DMA client during local settings sync.
            # Let its original initializer register the client, even though
            # this virtual appliance has no physical PCIe endpoint attached.
            absent=',__boottime___udif_init_pcidma,'
            if line.count(absent)!=1:raise ValueError('PCI DMA init selection')
            line=line.replace(absent,',')
            meta['pci_dma']='client-only'
            if self.profile in LINKS:
                controller=',__boottime___udif_init_udif_pcie,'
                if line.count(controller)!=1:raise ValueError('PCI host init selection')
                line=line.replace(controller,',')
                meta['pci_dma']='ram-peer' if self.profile=='vram' else 'enumerated'
        if self.controllers:
            if self.profile not in BODY or (self.heartbeat and self.profile not in OS):
                raise ValueError('controller experiment scope')
            drivers=dict(wdt='__boottime___udif_init_udif_wdt',
                         ddrc='__boottime___udif_init_udif_ddrc',usb='__boottime_sony_usb_init')
            part=' initcall_blacklist='+','.join(drivers.values())
            if line.count(part)!=1:raise ValueError('unknown exclusions')
            left=[s for k,s in drivers.items() if k not in self.controllers]
            required='qemu-r5-link' if self.profile in ENDPOINT else 'qemu-r5-ports'
            if self.profile=='v5':required='qemu-r5-v5'
            if self.selected:
                required='qemu-r5-v7' if self.native_cp else 'qemu-r5-v6'
                if self.card8:required='qemu-r5-v8'
                info=self.selected.record()
                if info['sha256']!=meta['ramfs'] or info['kernel']!=meta['kernel']:
                    raise ValueError('selected firmware differs from boot bytes')
                self.version='v8' if self.card8 else ('v7' if self.native_cp else 'v6')
                meta[self.version]=dict(info,board=base.run.digest(Path(base.run.q)))
            if self.profile in OS and (left or self.usb!='full' or not str(base.run.q).endswith(required)):
                raise ValueError('incomplete virtual board')
            if self.profile in ENDPOINT:
                meta['message_peer']=dict(gpio=18,ready=[17,4],interrupts=[92,91],
                       device='1556:1100',base=0x403f80000,bytes=0x80000,queues=4,capacity=62)
            line=line.replace(part,' initcall_blacklist='+','.join(left) if left else '')
            if self.report_init:line+=' initcall_debug'
            meta['stock_controllers']=list(self.controllers)
            meta['excluded_controllers']=left
        if self.dma32:
            # Keep all AP allocations, including VMAP_STACK backing pages,
            # representable as 32-bit Sony media addresses. The RAM-only
            # rootfs needs additional AP space in this virtual configuration.
            prev='memrsv=0xCEA00000@0x431600000:uc'
            if line.count(prev)!=1:raise ValueError('expected media reservation')
            head=f'memrsv=0x{self.ap_base-0x431600000:08X}@0x431600000:uc'
            end=self.ap_base+self.ap_size
            if end<0x500000000:head+=f' memrsv=0x{0x500000000-end:08X}@{end:#x}:uc'
            line=line.replace(prev,head)
            meta['dma32']={'ddr_end':'0x500000000','ap_expansion':hex(self.ap_base),'initrd':hex(self.ap_base+0x10000000)}
        files=['fs/nflasha8/DmmCfg.bin','tar/0800_appli/setting/DmmCfg.bin']
        desc=[]
        for filename,unit,extent in zip(files,[0xa944,0xfd10],[0x2308,0x2100]):
            f=base.run.fw/filename
            data=f.read_bytes()
            if self.profile in BRIDGES[17:] and filename==files[0]:
                if (struct.unpack_from('<4I',data,0x96b4)!=(0x50b58,0,0xf0,0xffffffff) or
                    struct.unpack_from('<2I',data,0x4e8c)!=(0xf0,0x9600000)):
                    raise ValueError('capacity query')
                meta['capacity_50b58']=dict(unit=0x96b4,extent=0x4e8c,bytes=0x9600000)
            if struct.unpack_from('<4I',data,unit)!=(0x63a,0,0x700,0xffffffff):
                raise ValueError('DMM unit')
            if any(struct.unpack_from('<2I',data,extent+i*20)!=(0x700,0x80000) for i in range(2)):
                raise ValueError('DMM extent')
            desc.append(dict(origin=filename,sha256=base.run.firmware(f),unit=hex(unit),extent=hex(extent)))
        start=0x41e000000
        if self.card8:
            # Five guest-local, 640x480 4:2:2 prefetch buffers, independent
            # of the CP's 1920x1088 decode surfaces and LCD scanout.
            if (struct.unpack_from('<4I',data,0xfde0)!=(0x64d,0,0x71c,0xffffffff) or
                any(struct.unpack_from('<2I',data,0x85b4+i*20)!=(0x71c,0x96000) for i in range(5))):
                raise ValueError('AP prefetch DMM layout')
        size=0x2000000 if self.card8 else 0x100000
        if self.card8:
            cp=(base.run.fw/files[0]).read_bytes()
            for i,n in enumerate((0x64000,0xc800,0xd100)):
                if (struct.unpack_from('<4I',cp,0x9a34+i*16)!=(0x1d9+i,0,0x223+i,0xffffffff)
                    or struct.unpack_from('<2I',cp,0x260+i*20)!=(0x223+i,n)):
                    raise ValueError('mode transition DMM layout')
            for tag,at,kind,off,amount in ((0x50b3f,0x96a4,0xed,0x2330,0x4fb000),
                                          (0xe0b00,0x9624,0xe4,0xe18,0xf80)):
                if (struct.unpack_from('<4I',cp,at)!=(tag,0,kind,0xffffffff) or
                    any(struct.unpack_from('<2I',cp,off+i*20)!=(kind,amount) for i in range(6))):
                    raise ValueError('playback DMM layout')
            if (struct.unpack_from('<4I',cp,0xa224)!=(0x40c,0,0x54e,0xffffffff) or
                    struct.unpack_from('<2I',cp,0x52ec)!=(0x54e,0x4fb000) or
                    struct.unpack_from('<4I',cp,0xa234)!=(0x40d,0,0x54f,0xffffffff) or
                    struct.unpack_from('<2I',cp,0x4f90)!=(0x54f,0x4e00000)):
                raise ValueError('SDF DMM layout')
        for length,addr in re.findall(r'memrsv=(0x[0-9a-f]+)@(0x[0-9a-f]+)',line,re.I):
            if start+size>int(addr,16) and int(addr,16)+int(length,16)>start:raise ValueError('memory conflict')
        meta['media_pool']=dict(address=hex(start),size=size,checks=desc)
        return line+f' memrsv=0x{size:08X}@0x41e000000:uc'
    def configure(self,args,meta):
        os.environ.pop('R5_PANEL_STREAM',None)
        os.environ.pop('R5_AP_ALIAS',None)
        if self.dma32 or self.alias:
            dt=self.output/'guest.dtb'
            tree=base.run.dt_read(dt.read_bytes())
            bank=next(p for p in tree.values() if p.get('device_type')==b'memory\0')
            be=base.run.be
            if bank['reg']!=be(0x400000000)+be(0x180000000):raise ValueError('ddr')
            bank['reg']=be(0x400000000)+be(0x100000000)
            initrd=self.ap_base+0x10000000
            if self.alias:
                bank['reg']+=be(0x540000000)+be(0x80000000)
                initrd=0x544000000
                meta['axi_alias']=dict(low=hex(0x440000000),high=hex(0x540000000),size=hex(0x80000000))
                os.environ['R5_AP_ALIAS']='1'
            size=self.archive.stat().st_size
            if self.card8:
                extra=HERE/'out/sd8.cpio'
                if size%512 or not extra.is_file():raise ValueError('missing or misaligned card device')
                meta['v8']['device']=base.run.digest(extra)
                args[-2:-2]=['-device',f'loader,file={extra},addr={initrd+size:#x},force-raw=on']
                size+=extra.stat().st_size
            if size>0x28000000:raise ValueError('ramdisk too large')
            ch=tree['/chosen']
            if self.profile in RECALL.values() and self.crop is not None:
                if self.crop not in (0,1,2):raise ValueError('virtual crop mode')
                ch['r5,apsc']=bytes([self.crop])
                meta['recall']={'crop':self.crop}
            ch['linux,initrd-start']=be(initrd)
            ch['linux,initrd-end']=be(initrd+size)
            dt.write_bytes(base.run.pack(tree))
            src=f'loader,file={self.archive},addr=0x504000000,force-raw=on'
            args[args.index(src)]=src.replace('0x504000000',hex(initrd))
        super().configure(args,meta)
        if meta.get('counter_hz'):
            pos=args.index('-cpu')+1
            if args[pos]!='cortex-a35':raise ValueError('unexpected CPU')
            args[pos]+=',cntfrq='+str(meta['counter_hz'])
        os.environ.pop('R5_PEER_SOURCE',None)
        os.environ.pop('R5_KEY_PATH',None)
        if self.pad:
            f=base.run.fw/'tar/0110_backup/SYSIPSX-DSLR/GL/CX89200_UC2.bin'
            meta['key_profile']=base.run.firmware(f)
            b=f.read_bytes()
            if self.profile in ('vdata','vpeer','vactive','station')+NATIVE:
                import hashlib
                if meta['key_profile']!='0fa2005692fdc7ca76f5148696efca30559b7043f568412b9c1cec971753f335':
                    raise ValueError('wrong virtual endpoint data')
                if len(b)!=0x243375 or [i.start() for i in re.finditer(b'BK4\x00',b)]!=[12,0xef00c]:
                    raise ValueError('camera setting records')
                data=b[0xef000:]
                if sum(struct.unpack_from('<II',data,24))!=len(data):raise ValueError('second record size')
                os.environ['R5_PEER_SOURCE']=str(f)
                meta['pci_snapshot']=dict(sha256=hashlib.sha256(data).hexdigest(),size=len(data),
                    record_offset=0xef000,remote=0x404000000,local=0x4040ef000,readonly=True)
            o=0x71d04
            if struct.unpack_from('<6I',b,o)!=(0x214e4942,0x348,1,0x348,1,0x300):raise ValueError('key header')
            if self.profile in SCREENS:
                for i,code in [(28,0x7095),(29,0x1f8),(31,0x1f7),(32,0x1ab)]:
                    if struct.unpack_from('<I',b,0x15d514+24+64*i+36)[0]!=code:
                        raise ValueError('secondary key table')
            for i,(code,level) in enumerate([(428,45),(3,182),(21,356),(48,519),(431,686)]):
                w=struct.unpack_from('<16I',b,o+24+64*i)
                if w[1:3]!=(1,0) or not w[5]<=level<=w[6] or w[9]!=code:raise ValueError('key table')
            if self.profile in DIALS:
                indices=[]
                samples=[]
                # From the ADC ladder in the factory table. Only eight
                # physical positions are exposed by the desktop controls.
                levels=(128,512,896,45,182,356,519,None,None,None,519)
                for i,level in enumerate((3,1,2,3,4,2,1,8,7,6,5)):
                    key,group=(0x71c9,0x20102) if i<3 else (0x71ca,0x2010a)
                    row=struct.unpack_from('<16I',b,0x15d514+24+64*i)
                    if row[8:12]!=(4,key,level,group):raise ValueError('switch profile')
                    port=11 if i<3 else 16 if i<7 else 17
                    if row[1:3]!=(1,port) or row[7]!=10:raise ValueError('switch ADC channel')
                    if levels[i] is not None:
                        if not row[5]<=levels[i]<=row[6]:raise ValueError('switch ADC range')
                        samples.append(dict(index=i,port=port,sample=levels[i],limits=row[5:7]))
                    indices.append([hex(key),level])
                meta['mode_dial']=dict(table='0x15d514',positions=indices,samples=samples)
            path=self.output/'keys.in'
            path.write_bytes(self.taps.encode('ascii'))
            os.environ['R5_KEY_PATH']=str(path)
            meta['pad']=dict(initial=self.taps,table=hex(o),irq=[264,265])
        os.environ.pop('R5_IRQ_AP',None)
        if self.draws or self.name=='apcore':
            os.environ['R5_IRQ_AP']='1'
            meta['cpu2_irq_reset']=[145,224]
        if self.name in ('route','reset'):
            # The stock kernel keeps the GICD_ITARGETSR boot state for
            # media IRQs. The virt reset value can have no CPU selected.
            meta['cpu0_irq_reset']=[145,224]
        if self.name in ('irq','fifo','gic','route','reset','apcore','sprite'):
            events=self.output/'events'
            events.write_text('\n'.join('pl330_'+v for v in ('fault','fault_abort','dmaend','dmago','dmasev_evirq','dmasev_event','iomem_write','iomem_write_clr','debug_exec_stall'))+'\n')
            if self.name in ('gic','route'):
                with events.open('a') as f:f.write('gic_enable_irq\ngic_disable_irq\ngic_set_irq\ngic_acknowledge_irq\ngic_dist_write\n')
            if self.name=='reset':
                with events.open('a') as f:f.write('gic_set_irq\n')
            if self.name=='apcore':
                with events.open('a') as f:f.write('gic_set_irq\ngic_acknowledge_irq\ngic_disable_irq\ngic_enable_irq\npl330_iomem_read\n')
            args+=['-trace',f'events={events},file={self.output}/pl.log']
        if self.alias or str(base.run.q).endswith(('-scan','-io')):
            folder=self.output/'frames'
            folder.mkdir(exist_ok=True)
            os.environ['R5_RAW_PATH']=str(folder)
        meta['peer_profile']=self.profile
        if str(base.run.q).endswith(('/qemu-r5-pll','/qemu-r5-scu','/qemu-r5-engine','/qemu-r5-body','/qemu-r5-controllers','/qemu-r5-ports','/qemu-r5-link','/qemu-r5-v5','/qemu-r5-v6','/qemu-r5-v7','/qemu-r5-v8')):
            meta['image_clock']=dict(address=0xf1388100,settle_ns=50000)
        if self.profile in BODY:
            meta['remote_display']=dict(profile='liro',address=0xe0000000,channel=5,capacity=0x1000000)
            meta['stock_adc']=True
        meta['interactive']=self.interactive
        if self.heartbeat:
            # Viewer mode is the same ARM guest without per-instruction
            # research traces or a growing archive of display buffers.
            assert args[-2:] == ['-plugin','phase4/menu/out/perf.so']
            del args[-2:]
            meta.pop('plugin',None)
            os.environ['R5_PANEL_STREAM']='1'
            meta['stream']=True
            if self.selected:
                os.environ['R5_DIAL_LOG']=str(self.output/'dial.log')
                observer=HERE/'out'/('sd-observer.so' if self.card8 else 'cp-observer.so')
                args+=['-plugin',str(observer)]
                meta[self.version]['observer']=base.run.digest(observer)
            elif self.profile=='v5' and os.environ.get('R5_DIAL_TRACE')=='1':
                os.environ['R5_DIAL_LOG']=str(self.output/'dial.log')
                args+=['-plugin',str(HERE/'out/dial-observer.so')]
            return
        if self.profile in ('station',)+NATIVE and os.environ.get('R5_DISPATCH')=='1':
            if meta['av_camera']!='640740f3bbd7e20cf49be3288f496415b1d045020c5b9a46ea77fb187699ab04':
                raise ValueError('wrong LIRO image')
            assert args[-2:]==['-plugin','phase4/menu/out/perf.so']
            plug=HERE/'out/dispatch.so'
            args[-1]=str(plug)
            meta['plugin']=base.run.digest(plug)
            meta['av_counters']=True
            os.environ['R5_DISPATCH_COUNTS']=str(self.output/'dispatch.tsv')
            return
        if self.profile=='station' and os.environ.get('R5_MM_TRACE') in ('1','cache'):
            if meta['kernel']!='bdb129ad6806e3e33f1a1b9c094c0c97c4940bdea7aa9c09cef18f02e4012e66':
                raise ValueError('wrong timer or kernel for the 4.00 memory log')
            assert args[-2:]==['-plugin','phase4/menu/out/perf.so']
            plug=HERE/'out/zero.so'
            if os.environ.get('R5_MM_TRACE')=='cache':
                ma=base.run.fw/'fs/nflasha15/kmod/grm_ma.ko'
                if base.run.digest(ma)!='9d7ef317545d9f81dade233b299c1220c52c6108a3be7ccc9f0c026e98f39aff':
                    raise ValueError('wrong A7R V memory allocator')
                plug=HERE/'out/cache.so'
                meta['pool_observer']=True
            args[-1]=str(plug)
            meta['plugin']=base.run.digest(plug)
            meta['empty_observer']=True
            os.environ['R5_EMPTY_LOG']=str(self.output/'empty.log')
            return
        plug=Path('phase4/peer/out/queues.so')
        os.environ['R5_PEER_TRACE']=str(self.output/'queues.log')
        args+=['-plugin',str(plug)]
        meta['peer_trace']=base.run.digest(plug)
        meta['peer_libs']=json.loads((HERE/'out/libraries.json').read_bytes())
        for lib,value in meta['peer_libs'].items():
            if base.run.digest(base.run.fw/'fs/nflasha15/lib'/lib)!=value:
                raise ValueError('rebuild probe for '+lib)
        if self.name=='dmacheck' or self.dma32 or self.alias:
            probe=HERE/'out/dma_watch.so'
            os.environ['R5_DMA_WATCH']=str(self.output/'dma.log')
            args+=['-plugin',str(probe)]
            meta['dma_watch']=base.run.digest(probe)
        if self.profile in ('waits','bus','display')+RESERVED:
            trace=HERE/'out/stalls.so'
            if self.name in ('l2','l3') or self.profile in OSD:
                trace=HERE/'out/loop.so'
                if os.environ.get('R5_IMAGE_TRACE')=='1' and self.profile in DIALS:
                    trace=HERE/'out/frame-observer.so'
                os.environ['R5_LOOP_LOG']=str(self.output/'loop.log')
            os.environ['R5_STALLS']=str(self.output/'stalls.tsv')
            args+=['-plugin',str(trace)]
            meta['stack_observer']=base.run.digest(trace)

if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument('name')
    ap.add_argument('profile',nargs='?')
    ap.add_argument('keys',nargs='?')
    ap.add_argument('--live',type=int,default=0,metavar='SECONDS')
    ap.add_argument('--watch-viewer',action='store_true')
    ap.add_argument('--crop',type=int,choices=(0,1,2))
    ap.add_argument('--enable-controller',action='append',choices=('wdt','ddrc','usb'),default=[])
    ap.add_argument('--init-log',action='store_true')
    ap.add_argument('--ddr-model',action='store_true')
    ap.add_argument('--port-model',action='store_true')
    ap.add_argument('--usb-tree',choices=('none','core','full'),default='core')
    argv=ap.parse_args()
    if argv.keys is not None:os.environ['R5_TAPS']=argv.keys
    camera=Peer(argv.name,argv.profile or argv.name)
    if camera.profile in OS and (argv.enable_controller or argv.ddr_model or argv.port_model):
        ap.error('the OS board already has its own controllers')
    if camera.profile in OS:camera.report_init=argv.init_log and not argv.watch_viewer
    if argv.enable_controller:
        if camera.profile not in BODY or argv.watch_viewer:ap.error('use a LIRO diagnostic boot')
        camera.controllers=tuple(dict.fromkeys(argv.enable_controller))
        camera.report_init=argv.init_log
        camera.usb=argv.usb_tree
    if argv.ddr_model:
        if 'ddrc' not in camera.controllers:ap.error('DDR controller not enabled')
        base.run.q='phase4/peer/out/qemu-r5-controllers'
    if argv.port_model:
        if not {'ddrc','usb'}<=set(camera.controllers) or camera.usb!='full' or argv.ddr_model:
            ap.error('use wdt/ddrc/usb and full USB node for the offline port model')
        base.run.q='phase4/peer/out/qemu-r5-ports'
    if argv.crop is not None:
        if camera.profile not in RECALL.values():ap.error('crop restore needs memory profile')
        camera.crop=argv.crop
    if argv.watch_viewer:
        if not argv.live:ap.error('viewer needs a timeout')
        camera.desktop()
    if argv.live:
        if camera.profile not in OSD or not 30<=argv.live<=86400:ap.error('live limit or profile')
        if (camera.output/'guest.log').exists() or 'latest' in camera.output.parts:ap.error('use a new session name')
        camera.interactive=True
        camera.limit=argv.live
    sys.exit(base.run.run('property',menu=camera))
