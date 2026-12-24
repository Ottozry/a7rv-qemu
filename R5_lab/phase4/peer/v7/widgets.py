"""Stock CP display widgets. Execute the original constructors, formatters,
image manager and draw dispatch. The virtual blitter receives rectangles and
RGBA4444 bitmap data only. No host fonts, strings or glyph-selection table.
"""
import hashlib, struct, zlib
from .core import R0,LR,PC,uc
from .boot import RESOURCE,RESOURCE_SHA,PAGES

ROM=0x04000000
MAP=0x04200000
ISO,AV,TV,CTX=MAP+0x10000,MAP+0x11000,MAP+0x12000,MAP+0x13000
FRAME,RECORD,SCREEN=CTX+0x100,CTX+0x200,CTX+0x300
# MP TLV ids 15,16,17 correspond to panel ids 3,4,5, respectively.
# Object, constructor, observer offset/count, view entry and AP request ring.
GROUPS=((ISO,0x61f0f2,0x67c,4,0x1673a8,0x168b0f8,0,20),
        (AV,0x61b1f6,0x63c,3,0x166534,0x1688bf8,20,12),
        (TV,0x620d32,0x7a4,3,0x167e80,0x168c438,32,20))
BLIT=0x546520
class Widgets:
    def __init__(self,task,pages):
        self.task=task
        task.begin()
        for addr,n in PAGES[3:]:
            if len(pages[addr])!=n:raise ValueError('CP MMU state')
            task.cpu.mem_write(addr,pages[addr])
        if task.get(0x19541e8,'I')[0]!=0x1a3c000:raise ValueError('CP translation table')
        raw=RESOURCE.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=RESOURCE_SHA:raise ValueError('4.00 cpImg.dat changed')
        if struct.unpack_from('<4s6I',raw)!=(b'CPIR',1,len(raw),28,20,668,20):
            raise ValueError('CPIR resource header')
        task.cpu.mem_map(ROM,0x200000,uc.UC_PROT_READ)
        task.cpu.mem_write(ROM,raw)
        task.cpu.mem_map(MAP,0x18000,uc.UC_PROT_READ|uc.UC_PROT_WRITE)
        # CpIrmInitialize maps physical 0x804000000 via the original L1 table.
        if task.call(0x546c1c,ROM,8,len(raw),0,MAP,668) or task.get(0x193ec78,'III')!=(ROM+28,MAP,668):
            raise RuntimeError('CpIrmInitialize')
        self.catalog=[]
        at=0x3460
        for idx in range(668):
            size,w,h=struct.unpack_from('<IHH',raw,28+20*idx)
            offset,upper,allocated,fmt,bw,bh,pitch,lines=task.get(MAP+40*idx+8,'4I4H')
            if ((offset,upper,bw,bh)!=(ROM+at,8,w,h) or pitch<w or lines<h
                    or not pitch*lines*2==allocated<=size):
                raise RuntimeError(f'CPIR bitmap {idx} at {offset:x}, stride {pitch}, {lines} rows')
            self.catalog.append((offset,fmt,w,h,pitch))
            at+=size
        if at!=len(raw):raise ValueError('CPIR length')
        task.put(CTX+0x14,'I',CTX)
        task.put(FRAME+8,'II',CTX+0x400,RECORD)
        task.put(FRAME+0x18,'I',1)
        task.put(SCREEN+12,'I',RECORD)
        for obj,ctor,base,n,draw,ring,pos,size in GROUPS:
            task.call(ctor,obj)
            if task.get(task.get(obj,'I')[0]+0x34,'I')[0]!=draw+1:raise ValueError('CP widget method')
            task.put(obj+base+20,f'{n}I',*([CTX]*n))
        # Observe the bitmap request *after* the firmware chooses the ID,
        # resolves the bitmap, positions it, and decides whether it is visible.
        task.cpu.hook_add(uc.UC_HOOK_CODE,self._emit,begin=BLIT,end=BLIT)
        self.boot=dict(cpImg=RESOURCE_SHA,count=len(self.catalog),blocks=len(task.blocks),
             initialize=hex(0x546c1c),mapped=hex(ROM),blitter=hex(BLIT),
             pcs={hex(x):task.blocks.count(x) for x in (0x546c1c,0x547280,0x545d88,*[g[1] for g in GROUPS])})
        if self.boot['pcs']['0x545d88']!=668:raise RuntimeError('CpIrm bitmap count')
    def _emit(self,u,pc,size,unused):
        rect=u.reg_read(R0+2)
        idx,rem=divmod(u.reg_read(R0+3)-MAP,40)
        if rem or not 0<=idx<len(self.catalog) or len(self.ops)>=24:raise ValueError('bitmap pointer')
        offset,fmt,w,h,pitch=self.catalog[idx]
        x,y,width,height=self.task.get(rect,'hhHH')
        if (fmt!=0 or (width,height)!=(w,h) or not -width<x<640 or not -height<y<480
            or w>160 or h>64 or pitch>160):
            raise RuntimeError(f'unsupported CP draw request {idx} {(x,y,width,height)}')
        # The GPE receives one complete native bitmap in its original pitch.
        data=bytes(u.mem_read(offset,2*pitch*h))
        self.ops.append((self.owner,idx,x,y,w,h,pitch,len(data)))
        self.data.append(data)
        u.reg_write(R0,0)
        u.reg_write(PC,u.reg_read(LR))
    def render(self,state,layouts,packets):
        if len(state)!=52 or len(layouts)!=264 or len(packets)!=88:raise ValueError('CP display input')
        task=self.task
        task.begin()
        self.ops=[]
        self.data=[]
        # Image status ring stores the native notification bodies and an
        # internal valid byte. The AP's complete MP controls pass unchanged.
        for address,off,size,valid in ((0x16a1514,68,4,1),(0x16a0bb4,8,12,10),(0x169fe54,28,32,26)):
            task.cpu.mem_write(address,packets[off:off+size])
            task.put(address+valid,'B',1)
        for i,(obj,ctor,base,n,draw,ring,pos,size) in enumerate(GROUPS):
            slot=layouts[88*i:88*(i+1)]
            tag,visible,x,y,w,h=struct.unpack_from('<II4H',slot)
            if (tag!=(((3+i)<<16)|1) or visible!=0x10001 or x>=640 or y>=480 or
                    (w,h)!=(18,32) or struct.unpack_from('<I',slot,24)[0]>7):
                raise ValueError('invalid live LIRO widget')
            self.owner=i
            task.cpu.mem_write(RECORD,slot)
            task.cpu.mem_write(ring,state[pos:pos+size])
            task.call(0x626c2a,obj,SCREEN)
            task.call(draw,obj,FRAME)
        if task.pending:raise RuntimeError('unreleased CP display mail')
        text=[b[2:].split(b'\0')[0].decode('ascii','replace').strip() for a,b in task.mail
              if a==0x8f013a and b[:2]==b'\t\0']
        codes=(0x626c2a,0x1673a8,0x166534,0x167e80,0x166800,0x168344,0x1675c0,0x16789c,
               0x627dec,0x547004,0x546e70,BLIT)
        block=bytearray(struct.pack('<I',len(self.ops)))
        for op,data in zip(self.ops,self.data):
            block.extend(struct.pack('<HHhhHHHH',*op))
            block.extend(data)
        if len(block)>0x20000:raise ValueError('CP bitmap DMA limit')
        return block,dict(commands=self.ops,bytes=len(block),crc=f'{zlib.crc32(block):08x}',
             mp=state.hex(),liro=[layouts[i:i+28].hex() for i in (0,88,176)],
             messages=text,blocks=len(task.blocks),pcs={hex(x):task.blocks.count(x) for x in codes},
             auto=0x16789c in task.blocks)

