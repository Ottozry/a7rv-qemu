"""WSL video bridge, outside the ARM address space. No listening socket or host camera."""
from body_store import BodyPower
import struct,os,mmap,threading,select,hashlib,json
N=640*480*3
def preferences(body):
    # Scalar preferences from the already validated local BK4 copy.
    # All other data stays in the original persistence device.
    if not body:return 0,20,1,4,0,0
    if struct.unpack_from('<III',body,16)!=(819,36102,0x36260):
        raise ValueError('incompatible camera settings')
    count,first=struct.unpack_from('<HI',body,256+6*0x2cf)
    def read(index):
        if index>=count:raise ValueError('missing exposure setting')
        field,=struct.unpack_from('<I',body,0x1432+6*(first+index)+2)
        pos=field&0xffffff
        if field>>24!=1 or not 0x36260<=pos<976988:raise ValueError('invalid exposure field')
        return body[pos]
    return tuple(map(read,(0x32d,0x339,0x27d,0x50,0x1f5,0x349)))
def send(fd,data):
    buf=memoryview(data)
    while buf:
        n=os.write(fd,buf)
        if not n:raise BrokenPipeError
        buf=buf[n:]

class ImagingPower(BodyPower):
    max_gate=3
    native_widgets=False
    def __init__(self,path,output):
        super().__init__(path)
        self.output=output
        self.finished=threading.Event()
        self.lcd_tx=self.lcd_rx=0
        self.threads=[]
    def start(self,args,target):
        with os.fdopen(os.memfd_create('r5-private-cmos'),'r+b') as f:
            f.truncate(0x400000)
            self.video=mmap.mmap(f.fileno(),0x400000)
            self.board_fds=dict(getattr(self,'board_fds',{}),R5_VIEW_FD=f.fileno())
            if not self.native_widgets:
                glyphs=(self.path/'lcd.font').read_bytes()
                if len(glyphs)!=128*18*32:raise ValueError('unexpected MP font size')
                self.video[0x200000:0x200000+len(glyphs)]=glyphs
            process=super().start(args,target)
        n,=struct.unpack_from('<I',self.mem,4)
        self.optics=self.slot.with_name('lens.json')
        if n and self.optics.is_file():
            try:
                data=json.loads(self.optics.read_bytes())
                if data['body']==hashlib.sha256(self.mem[65536:65536+n]).hexdigest():
                    word=data['av_tv']
                    if type(word) is int and 0x10000<=word<=0x10c20:
                        struct.pack_into('<I',self.video,0x302010,word)
                        self.mark('virtual lens loaded')
            except (ValueError,OSError,TypeError,KeyError):
                self.mark('virtual lens defaults')
        try:
            preset=preferences(self.mem[65536:65536+n])
        except (ValueError,struct.error) as exc:
            self.mark('preview preferences '+str(exc))
            preset=preferences(None)
        self.mark('power-save '+str(preset[3]))
        struct.pack_into('<3I',self.video,0x302004,*preset[:3])
        struct.pack_into('<2I',self.video,0x302014,*preset[4:])
        struct.pack_into('<I',self.video,0x302000,0x36505246)
        for func in (self._down,self._up):
            t=threading.Thread(target=self._worker,args=(func,),daemon=True)
            self.threads.append(t)
            t.start()
        return process
    def _worker(self,func):
        try:func()
        except (ValueError,OSError) as exc:
            if not self.finished.is_set():self.mark('video '+str(exc))
    def _down(self):
        v=self.video
        prev=0
        while not self.finished.wait(.003):
            stamp,=struct.unpack_from('<I',v)
            if stamp==prev or stamp&1:continue
            head=v[:128]
            pixels=v[0x10000:0x10000+N]
            if stamp!=struct.unpack_from('<I',v)[0]:continue
            prev=stamp
            send(self.output,head)
            send(self.output,pixels)
            self.lcd_tx+=1
    def _read(self,n):
        data=bytearray()
        while len(data)<n and not self.finished.is_set():
            if not select.select([0],[],[],.12)[0]:continue
            chunk=os.read(0,n-len(data))
            if not chunk:raise BrokenPipeError('video input closed')
            data.extend(chunk)
        if len(data)!=n:raise BrokenPipeError
        return data
    def _up(self):
        v=self.video
        while not self.finished.is_set():
            packet=self._read(32)
            magic,kind,epoch,crop,iso,options,gate,count=struct.unpack('<8I',packet)
            if magic!=0x36523549 and hasattr(self,'upload_original'):
                self.upload_original(packet)
                continue
            if (magic!=0x36523549 or kind>4 or crop>1 or iso>25 or options>15 or
                    gate>self.max_gate or count not in (0,N)):raise ValueError('invalid sensor packet')
            raw=self._read(count)
            self.lcd_rx+=1
            seq=(2*self.lcd_rx)&0xffffffff
            struct.pack_into('<I',v,128,seq-1)
            v[132:160]=packet[4:]
            if count:v[0x100000:0x100000+N]=raw
            struct.pack_into('<I',v,128,seq)
    def close(self):
        self.finished.set()
        for t in self.threads:t.join(1)
        self.mark(f'preview tx={self.lcd_tx} rx={self.lcd_rx}')
        try:
            header=struct.unpack_from('<32I',self.video)
            summary=dict(tx=self.lcd_tx,rx=self.lcd_rx,frames=header[2],osd=header[3],
                         width=640,height=480,format="RGB888",ap_read=header[19],replies=header[17])
            (self.path/'preview.json').write_text(json.dumps(summary,indent=2))
        except OSError:self.mark('preview report unavailable')
        if (self.path/'committed').is_file():
            try:
                word,=struct.unpack_from('<I',self.video,0x302010)
                if (word>>16)==1 and (word&255)<=32 and ((word>>8)&255)<=12:
                    obj={'body':(self.path/'committed').read_text('ascii'),'av_tv':word}
                    tmp=self.optics.with_suffix('.tmp')
                    tmp.write_text(json.dumps(obj),encoding='ascii')
                    os.replace(tmp,self.optics)
                    self.mark('virtual lens saved')
            except OSError:self.mark('virtual lens not saved')
        os.close(self.output)
        if not any(t.is_alive() for t in self.threads):self.video.close()
        super().close()
