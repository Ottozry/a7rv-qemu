"""4.00 CP exposure task, in an isolated ARM context.

The host supplies lens travel, actuator locks, sensor statistics and events.
The guest generates and follows its own exposure program, quantizes the
actuators, computes the manual meter and serializes all four notifications.
There is no Python implementation of the guest program-line interpolator.
"""
import hashlib, struct
from .core import Core, SCRATCH, WORK

C=0x1f0a830                    # 00834946 camera inputs
AE=0x1f0bb08                   # 00834964 AE state
AV=0x1729e6c                   # 0083495a exposure state
PROGRAM=0x196721e              # 13..25 points, 0030954e
LOW,HIGH,CHOSEN=WORK+0x200,WORK+0x240,WORK+0x280
EVENT,FRAME,STATUS,OUT=SCRATCH,SCRATCH+0x50,SCRATCH+0x100,SCRATCH+0x600
TV_OUT=SCRATCH+0x700
SLOTS=((0xd527d0,0x1579148,0x201b,20),(0xd52764,0x1579060,0x200e,40),
       (0xd52848,0x1579320,0x2036,12),(0xd527dc,0x1579190,0x201d,16))
# Derived from the 884d6e dispatcher. Context-specific frame buffers stay
# outside the CP image. CP's camera state survives across notifications.
U=tuple(WORK+0x3000+0x1000*i for i in range(13))
METER_ARGS=(C,U[0],U[1],U[2],AE,AV,U[3])
RESULT_ARGS=(0x196468a,AE,AV,0x1576f90,0x1f0fb08,0x172a734,0x1f0f6e0,
             0x172acd0,0x1f1098c,0x172aee8,C,0x1f0d2f0,0x1f0e030,0x1964692,U[10],U[11])
REQUIRED=(0xb0e026,0x851b28,0x84c30e,0x85f910,0x865438,0x85f9c4,0x33aa30,
          0x85a0a2,0x30e314,0x31a970,0x31b3ac,0x95f430,0x893636,0x892f4a,0x893f12,0x89392c)
def signed(n):
    return n-(1<<32) if n>=1<<31 else n

class Task(Core):
    def __init__(self,devices):
        super().__init__()
        for addr,n in ((0x1570000,0x3000),(0x1721000,0x1000),(0x1774000,0x4000)):
            if len(devices[addr])!=n:raise ValueError('truncated device state')
            self.cpu.mem_write(addr,devices[addr])
        for a,v in ((0x1570000,0xd39534),(0x17213e0,0xd39524),(0x1774e9c,0x1775128),
                    (0x1775128,0xdb35c0)):
            if self.get(a,'I')!=(v,):raise RuntimeError('missing original device constructor')
        for addr,expected in ((0x834946,C),(0x834964,AE),(0x83495a,AV)):
            if self.call(addr)!=expected:raise RuntimeError('wrong CP state layout')
        self.put(0x157d308,'I',C)
        self.put(0x157d3d4,'I',SCRATCH+0x3000)
        self.put(U[10],'4I',C,U[9],U[8],U[7])
        self.put(C+0x800,'I',2)
        self.put(C+0x364,'2I',1,1)
        self.put(C+0x35c,'I',1)
        self.put(C+0x234,'I',1)
        self.put(C+0x1060,'HH',400,1600)
        self.put(C+0x106a,'H',0x1800)
        self.put(C+0x810,'HHH',0x1400,0x1400,0x1800)
        self.put(0x18bedac,'II',WORK,WORK+0x80)
        self.put(WORK+0xd2,'HH',40,160)
        # 320 x 240 metering plane, distinct from the 640 x 480 display.
        for a in (0x1964c08,0x19655d0):self.put(a,'4H',0,0,319,239)
        self.put(0x196565a,'2H',319,239)
        self.put(EVENT+4,'I',FRAME)
        self.put(EVENT+16,'I',STATUS)
        self.builders=[]
        for table,template,op,size in SLOTS:
            kind,entry=self.get(table,'II')
            if kind!=op or entry&1!=1:raise ValueError('CP notify table')
            # The PCI envelope is a device property. The payload comes from
            # the firmware's actual Cons/FunctionNotify.cpp dispatcher.
            self.put(template,'II',kind<<16|6,0)
            self.builders.append((entry-1,kind,size))
        self.seq=0
    def steps(self,i,j):
        return signed(self.call(0x88805a,i,j))
    def notify(self,force):
        packets=[]
        for entry,op,n in self.builders:
            self.put(OUT,'40s',b'\xcc'*40)
            length=self.call(entry,EVENT,OUT,int(force))
            if length!=n:
                if not force and not length:
                    packets.append(b'')
                    continue
                raise RuntimeError('CP reply length %04x=%d'%(op,length))
            pkt=bytes(self.cpu.mem_read(OUT,n))
            if struct.unpack_from('<I',pkt)[0]!=op<<16|6:raise RuntimeError('CP header')
            packets.append(pkt)
        return packets
    def run(self,mode,iris,shutter,shift,iso,comp6,level):
        """The mailbox contains only requests. ISO is 0 for automatic, else
        a native index. Linear light is relative to the virtual gray card."""
        if not (1<=mode<=5 and 0<=iris<=12 and 0<=shutter<=32 and -3<=shift<=9
                and (iso==0 or 8<=iso<=41) and -30<=comp6<=30 and 1<=level<=0x100000):
            raise ValueError('invalid exposure input')
        self.begin()
        self.seq+=1
        q=self.call
        auto=not iso
        comp=0 if mode==1 else round(comp6*256/6)
        light=signed(q(0xb0e026,level,65536))
        # Sensor reference is ISO100, f/4, 1/125. Negative gain, Av and Tv
        # are unsigned, each with a 16-stop bias in the CP's Q8 units.
        desired=0x3b00+light-comp
        g=0x1000-self.steps(11,iso or 11)
        a=0x1400+self.steps(11,11+(iris if mode>=4 else 3+shift if mode==2 else 3))
        t=0x1000+self.steps(11,11+(shutter+4 if shutter else 3))
        # Virtual mechanical stops. Auto, P and A use an automatic shutter.
        # S releases the iris. In M both physical detents remain fixed.
        lo=(0x900 if auto else g,0x1400 if mode==3 else a,0x11aa if mode in (1,2,4) else t,0)
        hi=(0x1000 if auto else g,0x1800 if mode==3 else a,0x1c00 if mode in (1,2,4) else t,0)
        self.put(C+0x8e2,'H',0x1000)
        self.put(LOW,'4H',*lo)
        self.put(HIGH,'4H',*hi)
        q(0x851b28,0,C,U[1],LOW,HIGH,PROGRAM,0,0)
        points=self.get(PROGRAM,'B')[0]
        if not 1<=points<=25:raise RuntimeError('native program length')
        path_hash=hashlib.sha256(self.cpu.mem_read(PROGRAM,252)).hexdigest()[:16]
        q(0x84c30e,desired,C,PROGRAM,CHOSEN)
        selected=self.get(CHOSEN,'4H')
        if any(not x<=v<=y for x,v,y in zip(lo,selected,hi)):
            raise RuntimeError(f'CP out of lens range {lo} {selected} {hi}')
        gain,av,tv,_=selected
        # Direct outputs into the notification source slots.
        q(0x85f910,C,av,av,STATUS+0x108,1,1)
        q(0x85f9c4,C,tv,STATUS+0xda,STATUS+0xe0,TV_OUT,1,1)
        if auto:
            # 85a0a2 picks the first supported sensitivity >= the request.
            # Move the quantizer threshold by half a nominal 1/3 stop.
            actual=q(0xb0e106,max(0,0x1000-gain-42),100)
        else: actual=self.get(0xd4f828+4*iso,'I')[0]
        self.put(STATUS+0x113,'B',0xff)
        q(0x85a0a2,actual,STATUS+0x113)
        self.put(STATUS+0x10a,'4H',0,0,400,1600)
        self.put(STATUS+0xe4,'HHIHHI',1,0,4000,30,0,1)
        self.put(STATUS+0x112,'B',0)
        self.put(STATUS+0x114,'B',0)
        # The same fixed-point exposure error path used by the CP EC jobs.
        # +62 and +13e correspond to ss_ErrorObj and ss_ModulateValue.
        # The sensor reports error against the *selected* optical state.
        self.put(AE+0x62,'h',0x3b00+light-sum(selected))
        self.put(AE+0x13e,'h',-comp)
        q(0x30e314,*METER_ARGS)
        self.put(C+0xd4,'4H',*selected)
        self.put(AV+0x170,'4H',*selected)
        q(0x31a970,*RESULT_ARGS)
        # Hardware status bus transfer (same mapping as 0085ea26).
        self.cpu.mem_write(STATUS+0x115,bytes(self.cpu.mem_read(C+0x525,6)))
        self.put(FRAME,'I',(32*self.seq+3)&0xffffffff)
        packets=self.notify(True)
        if (self.pending or 0xb0de92 in self.blocks or any(a==0x8f013a for a,b in self.mail)
                or not set(REQUIRED).issubset(self.blocks)):
            raise RuntimeError('CP EC diagnostic or incomplete execution '+str([hex(i) for i in set(REQUIRED)-set(self.blocks)]))
        ap=struct.unpack_from('<H',packets[0],8)[0]
        num,den=struct.unpack_from('<HxxI',packets[1],8)
        code=packets[2][8]
        meter,scale=struct.unpack_from('<bB',packets[3],10)
        if not (400<=ap<=1600 and num==1 and 2<=den<=4000 and 8<=code<=41 and scale==1):
            raise ValueError(f'invalid CP actuator result {ap} {num} {den} {code} {meter} {scale}')
        return b''.join(packets),dict(seq=self.seq,light=light,bias=comp,target=desired,
            low=lo,high=hi,line=path_hash,points=points,selected=selected,av=ap,tv=den,iso_code=code,
            iso=self.get(0xd4f828+4*code,'I')[0],error=self.get(AV+0x132,'h')[0],mm=meter,step=scale,
            blocks=len(self.blocks),path=hashlib.sha256(struct.pack('<%dI'%len(self.blocks),*self.blocks)).hexdigest()[:16],
            pcs={hex(i):self.blocks.count(i) for i in REQUIRED},mail=[hex(i) for i,b in self.mail])

