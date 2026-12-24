"""Bounded ARM service context for the original ILCE-7RM5 4.00 CP.
The CP's code and data stay in the user's firmware tree. No patched instructions.
Only initialized CP device objects are carried over from the four-core board.
"""
from pathlib import Path
import hashlib, struct, sys

HERE=Path(__file__).resolve().parent
PEER=HERE.parent
if sys.platform=='win32':
    sys.path.insert(0,str(PEER.parents[1]/'stage1/_deps'))
else:
    sys.path.insert(0,str(HERE/'_linux'))
import unicorn as uc
from unicorn.arm_const import (UC_ARM_REG_R0 as R0, UC_ARM_REG_PC as PC,
    UC_ARM_REG_SP as SP, UC_ARM_REG_LR as LR, UC_ARM_REG_C1_C0_2 as CPACR,
    UC_ARM_REG_FPEXC as FPEXC, UC_CPU_ARM_CORTEX_A15)
CP_SHA='3269bf62426339791fcfbe8529698cd4accbe6c3d2ea61cd7c368a90ab7ee7c8'
BASE=0x108000
DATA=0x107f000
WORK=0x3000000
SCRATCH=0x3010000
STACK=0x301f000
STOP=0x3020000
def stock():
    return next(PEER.parents[2].glob('*_A7R5_4.00'))/'fs/nflasha8/cpapp-b.bin'

class Core:
    def __init__(self,image=None):
        data=Path(image or stock()).read_bytes()
        if hashlib.sha256(data).hexdigest()!=CP_SHA:raise ValueError('ILCE-7RM5 4.00 CP mismatch')
        if uc.__version__!='2.1.4':raise RuntimeError('Unicorn 2.1.4 required')
        u=self.cpu=uc.Uc(uc.UC_ARCH_ARM,uc.UC_MODE_ARM)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_A15)
        u.mem_map(BASE,0xbf0000-BASE,uc.UC_PROT_READ|uc.UC_PROT_EXEC)
        u.mem_map(0xbf0000,DATA-0xbf0000,uc.UC_PROT_READ)
        u.mem_map(DATA,0x2040000-DATA,uc.UC_PROT_READ|uc.UC_PROT_WRITE)
        u.mem_map(WORK,STOP-WORK,uc.UC_PROT_READ|uc.UC_PROT_WRITE)
        u.mem_map(STOP,4096,uc.UC_PROT_EXEC)
        u.mem_write(BASE,data)
        u.reg_write(CPACR,0xf<<20)
        u.reg_write(FPEXC,1<<30)
        self.state=u.context_save()
        self.blocks=[]
        self.mail=[]
        self.pending=None
        self.count=0
        u.hook_add(uc.UC_HOOK_BLOCK,self._block)
        for addr in (0x53c220,0x53bb54,0x53bd7c,0x53c31c):
            u.hook_add(uc.UC_HOOK_CODE,self._ipc,begin=addr,end=addr)
    def _ipc(self,u,address,size,user):
        """Local RTOS mail pool for secondary consumers. Never writes to AP output."""
        dest,buf,n=(u.reg_read(R0+i) for i in range(3))
        if address==0x53c220:
            if self.pending is not None or not 0<n<=4096:
                raise RuntimeError('unexpected CP pool request')
            self.pending=dest,n
            self.put(buf,'I',SCRATCH+0x1800)
            u.mem_write(SCRATCH+0x1800,bytes(n))
        elif address==0x53c31c:
            if not self.pending or self.pending[0]!=dest or buf!=SCRATCH+0x1800:
                raise RuntimeError('unexpected CP mail release')
            self.pending=None
        else:
            if not self.pending or self.pending[0]!=dest or buf!=SCRATCH+0x1800:
                raise RuntimeError('unexpected CP queue send')
            self.mail.append((dest,bytes(u.mem_read(buf,self.pending[1]))))
            if address!=0x53bd7c:self.pending=None
        u.reg_write(R0,0)
        u.reg_write(PC,u.reg_read(LR))
    def _block(self,u,pc,size,user):
        self.blocks.append(pc)
    def put(self,address,fmt,*values):
        if address<DATA:raise ValueError('read-only CP image')
        self.cpu.mem_write(address,struct.pack('<'+fmt,*values))
    def get(self,address,fmt):
        return struct.unpack('<'+fmt,self.cpu.mem_read(address,struct.calcsize('<'+fmt)))
    def call(self,entry,*args):
        u=self.cpu
        u.context_restore(self.state)
        u.reg_write(SP,STACK)
        u.reg_write(LR,STOP|1)
        for i,x in enumerate(args[:4]):u.reg_write(R0+i,x&0xffffffff)
        for i,x in enumerate(args[4:]):self.put(STACK+i*4,'I',x&0xffffffff)
        start=len(self.blocks)
        try:
            if entry==0x546c1c:
                # Once per boot, the resource manager visits all 668 bitmaps.
                u.emu_start(entry|1,STOP,timeout=2000000,count=700000)
            else:u.emu_start(entry|1,STOP,timeout=100000,count=30000)
        except uc.UcError as e:
            raise RuntimeError(f'CP {entry:x} fault at {u.reg_read(PC):x}: {e}') from e
        if u.reg_read(PC)!=STOP or self.blocks[start:start+1]!=[entry] or u.reg_read(SP)!=STACK:
            raise RuntimeError(f'CP incomplete {entry:x} at {u.reg_read(PC):x}')
        self.count+=1
        return u.reg_read(R0)
    def begin(self):
        self.blocks.clear()
        self.mail.clear()
    def trace(self):
        return ' '.join(f'{i:x}' for i in dict.fromkeys(self.blocks))
