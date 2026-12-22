"""Dedicated WSL launcher. All output pertains to the offline QEMU guest."""
from pathlib import Path
import os,sys,struct
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root.parents[1]/'boot'))
os.environ['R5_QEMU11']='1'
import run
class Menu:
    limit=155
    def __init__(self,name):
        self.video=name in ('lcd','clock','origin')
        self.av=self.video or name in ('av','sysv','media','sp','compact','panel')
        if name not in ('survey','events','fifo','links','pe') and not self.av:raise ValueError(name)
        self.name=name
        self.output=Path('phase4/menu/runs')/name
        if (self.output/'guest.json').is_file():self.output=Path('phase4/menu/latest')/name
        profile='links' if self.av else {'fifo':'events','pe':'links'}.get(name,name)
        if name=='panel':profile='panel'
        if self.video:profile='origin' if name=='origin' else 'lcd'
        self.archive=Path('phase4/menu/build')/(profile+'.cpio')
        if self.video:
            run.q='phase4/menu/out/qemu-r5-video'
        elif name in ('fifo','links'):
            run.q='phase4/menu/out/qemu-r5-gfx'
        elif name=='panel':
            run.q='phase4/menu/out/qemu-r5-compact'
        elif name in ('sp','compact'):
            run.q='phase4/menu/out/qemu-r5-'+name
        elif name=='pe' or self.av:
            run.q='phase4/menu/out/qemu-r5-pe'
    def board(self,tree,meta):
        if self.name not in ('links','pe') and not self.av:return
        original=run.fw/'tar/0800_appli/setting/cxd90057.dtb'
        meta['stock_dtb']=run.firmware(original)
        stock=run.dt_read(original.read_bytes())
        meta['io_windows']={}
        for suffix in ('i','c','m0','m1','n'):
            node=stock['/soc/pcie_'+suffix]
            addr,length=struct.unpack_from('>QQ',node['reg'])
            if node['reg-names'].split(b'\0')[0]!=b'ctrlreg' or length!=0x380000 or addr not in (0xf7000000,0xf7400000,0xf6800000,0xf6c00000,0xf6400000):
                raise ValueError(suffix)
            meta['io_windows'][suffix]=[addr,length]
            tree['/r5-ctrl-'+suffix]={'device_type':b'iomap\0','phys':run.be(addr),'virt':run.be(0xffffffff00000000+addr),'size':run.be(length),'memtype':run.struct.pack('>I',1)}
        if self.av and self.name!='av':
            display=[('gpe0',0xf3090000,0x20000),('gpe1',0xf3190000,0x1000),('sysv',0xf3400000,0x3000)]
            if self.name!='sysv':
                # Diagnostic address coverage only. No emulated transfer or ready flag.
                display.extend([('media',0xf1050000,0x10000)])
            for key,addr,length in display:
                meta['io_windows'][key]=[addr,length]
                tree['/r5-display-'+key]={'device_type':b'iomap\0','phys':run.be(addr),'virt':run.be(0xffffffff00000000+addr),'size':run.be(length),'memtype':struct.pack('>I',1)}
    def configure(self,args,meta):
        if self.video:
            os.environ['R5_VIDEO_TRACE']=str(self.output/'video.log')
            os.environ.pop('R5_VIDEO_EXPERIMENT',None)
            if self.name=='clock':os.environ['R5_VIDEO_EXPERIMENT']='1'
            meta['period_ns']=16666667 if self.name=='clock' else 0
        if self.av:
            av=run.fw/'fs/nflasha3/av-cam.bin'
            meta['av_camera']=run.firmware(av)
            area='memrsv=0x01000000@0x401000000:ex'
            with av.open('rb') as f:entry,magic=struct.unpack('<QI',f.read(12))
            if not (area in args[args.index('-append')+1].split() and magic==0x4c49524f and
                    0xffffffc001000000<=entry<0xffffffc001000000+av.stat().st_size<=0xffffffc002000000):
                raise ValueError('unexpected LIRO image or reservation')
            args[-2:-2]=['-device',f'loader,file={av},addr=0x401000000,force-raw=on']
        if self.name in ('fifo','links','pe') or self.av:
            meta['emulator_sha256']=run.digest(Path(run.q))
            os.environ['R5_GFX_TRACE']=str(self.output/'gpe.log')
        plug=Path('phase4/menu/out/perf.so')
        os.environ['R5_GFX_PERF']=str(self.output/'counts.tsv')
        args+=['-plugin',str(plug)]
        meta['plugin']=run.digest(plug)
if __name__=='__main__':sys.exit(run.run('property',menu=Menu(sys.argv[1])))
