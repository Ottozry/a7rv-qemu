"""Bounded R5 sensor/LCD transport. All LCD pixels come out of the virtual board."""
from pathlib import Path
from collections import deque
import threading,time,zlib,struct
from typing import NamedTuple

W,H,N=640,480,640*480*3
class LCD(NamedTuple):
    at:float
    words:tuple
    rgb:bytes
    @property
    def n(self):return self.words[2]
    @property
    def serial(self):return self.words[3]
    @property
    def mode(self):return self.words[4]
    @property
    def active(self):return self.words[5]
    @property
    def exposure(self):return self.words[6:10]
    @property
    def epoch(self):return self.words[10]
    @property
    def kind(self):return self.words[11]
    @property
    def aspect(self):return (self.words[22]>>16)&15 if self.words[14]==1 else 2
    @property
    def metering(self):return (self.words[22]>>20)&15
    @property
    def auto_label(self):return bool(self.words[22]&(1<<24))

def font():
    # Glyph coverage for the CP numeric layer, never a copy of a Sony bitmap.
    from PIL import ImageFont
    import os
    path=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    path=next((path/n for n in ('ARIALNB.TTF','arialbd.ttf','segoeuib.ttf') if (path/n).exists()),None)
    result=bytearray(128*18*32)
    face=ImageFont.truetype(str(path),29) if path else ImageFont.load_default()
    for ch in '0123456789ISOAUTOF-./"':
        g=face.getmask(ch,mode='L')
        w,h=g.size
        # Keep the baseline in the 18x32 cell. The period sits on it.
        for i in range(min(32,h)):
            y=max(0,26-h)+i
            for x in range(min(w,18)):
                result[ord(ch)*18*32+y*18+x+max(0,(18-w)//2)]=g[i*w+x]
    return bytes(result)

class Stream:
    def __init__(self,folder,*,native=False,stills=False):
        self.folder=folder
        self.stills=stills
        self.original=None
        if not native:(folder/'lcd.font').write_bytes(font())
        self.error=''
        self.latest=None
        self.frames=self.bad=self.sent=0
        self.times=deque(maxlen=60)
        self.cv=threading.Condition()
        self.closed=False
        self.pending=None
        self.flags=(0,0,0,0,1,0)
        self.raw=b''
        self.generation=0
    def start(self,proc):
        self.proc=proc
        self.tx=threading.Thread(target=self._write,daemon=True)
        self.rx=threading.Thread(target=self._read,daemon=True)
        self.tx.start()
        self.rx.start()
        self.configure()
    @property
    def fps(self):
        v=tuple(self.times)
        if len(v)<2 or time.monotonic()-v[-1]>.75 or v[-1]<=v[0]:return 0.
        return (len(v)-1)/(v[-1]-v[0])
    def configure(self,*,kind=None,epoch=None,crop=None,iso=None,options=None,gate=None,rgb=None,original=None):
        with self.cv:
            prior=self.flags
            self.flags=tuple(old if new is None else new for old,new in zip(prior,(kind,epoch,crop,iso,options,gate)))
            if kind in (0,4):self.raw=b''
            if original is not None:
                if not self.stills or kind!=1 or not epoch or not rgb:raise ValueError('still input')
                self.original=(epoch,original)
            elif kind is not None and kind!=1:self.original=None
            if rgb is not None:
                if len(rgb)!=N:raise ValueError('CMOS needs exactly 640x480 RGB')
                self.raw=rgb
            if self.closed:return
            if self.flags==prior and rgb is None and (self.sent or self.pending):return
            self.pending=(self.flags,self.raw)
            self.cv.notify()
    def _write(self):
        try:
            while True:
                with self.cv:
                    self.cv.wait_for(lambda:self.closed or self.pending is not None)
                    if self.closed:break
                    params,data=self.pending
                    still,self.original=self.original,None
                    self.pending=None
                if still:
                    from v8.scene import STILL_PACKET
                    epoch,source=still
                    self.proc.stdin.write(struct.pack('<8I',STILL_PACKET,1,epoch,0,0,0,0,len(source)))
                    view=memoryview(source)
                    while view:
                        n=self.proc.stdin.write(view[:1048576])
                        if not n:raise BrokenPipeError('still input')
                        view=view[n:]
                    del source,still
                self.proc.stdin.write(struct.pack('<8I',0x36523549,*params,len(data)))
                if data:self.proc.stdin.write(data)
                self.proc.stdin.flush()
                self.sent+=1
        except (OSError,ValueError) as exc:
            if not self.closed and self.proc.poll() is None:self.error='传感器输入中断 '+str(exc)
        finally:
            try:self.proc.stdin.close()
            except (OSError,ValueError):pass
    def _read(self):
        try:
            with self.proc.stdout as f:
                while True:
                    h=f.read(128)
                    if not h:break
                    if len(h)!=128:break
                    a=struct.unpack('<32I',h)
                    if a[1]!=0x3652354f:raise ValueError('LCD stream header')
                    pixels=f.read(N)
                    if len(pixels)!=N:break
                    if zlib.crc32(pixels)!=a[31]:
                        self.bad+=1
                        continue
                    now=time.monotonic()
                    if self.times and now-self.times[-1]>.4:self.times.clear()
                    self.latest=LCD(now,a,pixels)
                    self.frames+=1
                    self.times.append(now)
        except (ValueError,OSError) as exc:self.error='显示流中断 '+str(exc)
        finally:
            with self.cv:
                self.closed=True
                self.cv.notify_all()

