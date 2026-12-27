"""Finite hardware test. Observe completed PCI writes, drive switches only.
The optional contact script is a sequence of visible-page checkpoints.
No desktop or firmware APIs, camera service, guest memory or board socket.
"""
import hashlib,os,time
from pathlib import Path
import liro

# Reviewed 4.00 English factory pages in camera.Guide('en', True).
# Optional post-setup test only on a known shooting screen.
SETUP=list(zip('eexeeueedeee',(
    '03a7afcbe431280b','c749c58d40c9077d','f016230512caa1d8',
    'dbae1809732f895f','bdd9bfbca0a743b3','83989832afd70565',
    '157a9bd067e3d26c','28728a42a718cb72','e34ee093c4d11196',
    '20125814c1e67679','817511a39d223a42','7c06ba3274ca2d1f'),strict=True))
IDLE=('6bcf74abbc15eaec','36348dcce859bfa8','05b6837337f11dc0','24105d9dd96d879c')
# Measured stock M layers with S1/S2 idle, 136-shutter-idle.
M_VIEW=('38f634e64298bc2c','633deb892754e318','7c5764de51c7d736',
        '5dadc3e74ea8f21c','78fd2fdb442214b0')  # stock M, 159 after the dial
MENU_TV=('d2620553f85935b8','909619cb12febef7','79c6426a372f0829','db967d39e2c31078',
         '22f966b41886dc93')  # 160, original Shutter Speed 1/320
class Desk:
    def __init__(self,tmp,dest,guide,menu=False,manual_dial=False,front=False):
        self.tmp,self.dest=tmp,dest
        dest.mkdir(parents=True)
        self.key=dest/'switch.in'
        self.key.touch(exist_ok=False)
        self.table=dest/'actions.tsv'
        self.table.write_text('host_us\tevent\tdata\tframe\n')
        self.health=dest/'health.tsv'
        self.health.write_text('host_us\telapsed_s\tirq0\tirq1\tirq2\tirq3\tap_log_bytes\tframes_seen\tframe\n')
        self.sample=-5
        self.captured={}
        self.code=self.prev=''
        self.offset=0
        self.since=self.last=0
        self.previous_button=None
        self.serial=0
        self.sink_stamp=None
        self.panels=0
        self.tour=None
        self.busy=0
        self.steps=list(SETUP) if guide else []
        self.menu=menu or front
        self.front=front
        self.manual_dial=manual_dial
        self.check=list('+-><m') if guide and self.menu else []
        if guide and manual_dial:self.check=list('5]]' + ('mm' if self.menu else ''))
        if guide and manual_dial and front:self.check=list('5]mm')
        self.path=tmp/'frames/dma.r5'
    def log(self,evt,data):
        with self.table.open('a')as h:
            print(time.monotonic_ns()//1000,evt,data,self.code,sep='\t',file=h)
    def publish(self):
        # LCD sink only. AP layers are partial RGBA4444 control surfaces
        # and are deliberately never a replacement for missing video.
        source=self.tmp/'lcd-000000.bin'
        temp=self.dest/'.panel.new'
        try:
            with source.open('rb')as f:
                stat=os.fstat(f.fileno())
                stamp=stat.st_ino,stat.st_mtime_ns
                if stamp==self.sink_stamp:return
                data=f.read(1024*682*3+1)
            if len(data)!=1024*682*3:return
            temp.write_bytes(data)
            os.replace(temp,self.dest/'panel.rgb')
            self.panels+=1
            self.sink_stamp=stamp
        except FileNotFoundError:
            return
        except PermissionError:
            # A Windows reader may still hold the previous file. Keep the
            # old complete scan and retry the newest sink on the next poll.
            self.busy+=1
    def stopped(self):
        return (self.dest/'stop.in').is_file()
    def button(self,ch,src,ts):
        if self.front and ch in 'mp':file='contacts.in'
        elif ch in 'euldr' or (self.menu and ch=='m'):file='keys.in'
        elif ch in 'x+-><15[]':file='contacts.in'
        else:return
        with (self.tmp/file).open('ab')as f:f.write(ch.encode('ascii'))
        self.last=ts
        self.previous_button=ch
        self.log(src,ch)
    def poll(self):
        ts=time.monotonic()
        if not self.path.is_file():return
        st=self.path.stat()
        if self.serial!=st.st_mtime_ns:
            self.serial=st.st_mtime_ns
            packet=self.path.read_bytes()
            pixels=liro.layer(packet)
            code=hashlib.sha256(pixels).hexdigest()
            if code!=self.code:
                self.code=code
                self.since=ts
                if code not in self.captured and len(self.captured)<128:
                    f=self.tmp/('layer-%03d.bin'%len(self.captured))
                    f.write_bytes(packet)
                    self.captured[code]=f.name
                new=self.dest/'.display.new'
                new.write_bytes(pixels)
                os.replace(new,self.dest/'screen.r5')
                self.log('frame',self.captured.get(code,'-'))
        # Factory setup is gated by each expected completed DMA instead
        # of a long fixed pause. Keep the CP contact release window for
        # x. A missing/wrong screen never triggers a key or a retry.
        gap=1.45 if self.previous_button=='x' or not self.steps else 1.00
        if self.previous_button=='5':gap=3.2
        if self.previous_button==']':gap=2.15
        if ts-self.last<gap:return
        if self.key.stat().st_size>self.offset:
            with self.key.open('rb')as f:
                f.seek(self.offset);item=f.read(1)
            if not item:return
            self.steps.clear()
            self.check.clear()
            if self.tour:
                self.log('guide_manual',self.tour.index)
                self.tour=None
            self.offset+=1
            self.button(item.decode('ascii',errors='replace'),'switch',ts)
        elif self.tour and not self.steps:
            self.tour.poll(self,ts)
        elif self.front and self.check==[']','m','m'] and (
             not (self.tmp/'osal.tsv').is_file() or
             b' req3003_exit ' not in (self.tmp/'osal.tsv').read_bytes().replace(b'# match req3003_exit ',b'')):
            return
        elif self.front and self.check==['m','m'] and not (self.tmp/'scan-4-004.bin').is_file():
            # Wait for three changes on the actual scanout. This gates
            # the operator's test only. No write back into either guest.
            return
        elif self.steps and ts-self.since>=.43 and self.code.startswith(self.steps[0][1]):
            self.button(self.steps.pop(0)[0],'setup',ts)
        elif self.manual_dial and self.previous_button=='m' and self.check==['m']:
            if self.code.startswith(MENU_TV):self.button(self.check.pop(0),'test',ts)
        elif (not self.steps and self.manual_dial and self.check and
              (self.code.startswith(IDLE+M_VIEW) or self.code.startswith('efd8f5eb633f7b3e'))):
            self.button(self.check.pop(0),'test',ts)
        elif not self.steps and self.check and self.code.startswith(IDLE) and ts-self.last>=3.6:
            self.button(self.check.pop(0),'test',ts)
    def observe(self,sample,log_bytes):
        if sample['t']-self.sample<5:return
        self.sample=sample['t']
        with self.health.open('a')as h:
            print(time.monotonic_ns()//1000,self.sample,*sample['irq'],log_bytes,
                  len(self.captured),self.code[:16],sep='\t',file=h)
    def done(self):
        for f in (self.table,self.key,self.health):
            (self.tmp/f.name).write_bytes(f.read_bytes())
