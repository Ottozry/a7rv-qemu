"""Reproduce the constant-offset evidence for cam-params.inc offline.
Candidate selectors are bounded to disassembled driver routines. A matching
literal says nothing about the output of a processing stage. No VM access.
"""
from pathlib import Path
import re,sys
PEER=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(PEER),str(PEER/'v7/_deps')]
import capstone
from v7.boot import IMAGE
T=capstone.Cs(capstone.CS_ARCH_ARM,capstone.CS_MODE_THUMB)
d=IMAGE.read_bytes()
def rd(a,n):return d[a-0x108000:a-0x108000+n]
def imregs(a,b):
    """Local constant index reaching a word access, including lr/ip.
    Discard overwritten registers and restart after control transfers.
    """
    from collections import defaultdict
    seen=defaultdict(list)
    addr=a
    while addr<b:
        prior={}
        for p,l,k,s in T.disasm_lite(rd(addr,b-addr),addr):
            addr=p+l
            if k.startswith(('str','ldr')) and '[' in s:
                u=s.split('[')[1].split(']')[0].split(', ')
                if len(u)==2 and u[1] in prior:
                    v,x=prior[u[1]]
                    if p-x<=96 and v>=0x1000 and not v%4:
                        seen[v&0xff00].append((v,p,k))
            if k in ('bx','pop','blx','bl','b','b.w','push'):
                prior={}
            elif k in ('movw','mov.w') and '#0x' in s:
                key,_,v=s.partition(', #')
                if v:prior[key]=(int(v,0),p)
            elif not k.startswith(('str','cmp','tst','bne','beq','cb','it')):
                prior.pop(s.split(',')[0],None)
        addr+=2
    return seen

def registers():
    selectors={}
    for a,b,lo,hi in [(0x7592a0,0x761e80,0x4000,0x6c00),
                      (0x758c38,0x7592a0,0x6600,0x6700),
                      (0x259250,0x25934a,0x4000,0x6700),
                      (0x25e5cc,0x25e62c,0x4000,0x4100)]:
        for page,reg in imregs(a,b).items():
            if lo<=page<hi:
                for offset,pc,op in reg:
                    selectors.setdefault(offset,[]).append((pc,op))
    return selectors
# Low two bits of each destination carry flags, keyed by pipeline stage.
def check_scatter():
    import struct
    layouts=[(1,0xd11ea4,49),
             (1,0xd1202c,28),
             (2,0xd1209c,19),
             (2,0xd1213c,25),
             (2,0xd12204,23),
             (2,0x25db9c,7),
             (2,0xd122bc,39),
             (3,0xd123f4,23),
             (3,0xd124ac,21),
             (3,0xd12554,18),
             (3,0x25dc08,6),
             (3,0xd125e4,45)]
    declared=set()
    for stage,ea,n in layouts:
        for v, in struct.iter_unpack('<I',rd(ea,4*n)):
            if v>0xffff:raise ValueError(hex(v))
            declared.add((stage<<16)|(v&~3))
    source=(PEER/'v9c/cam-scatter.inc').read_text()
    compiled={int(a,16)+4*i for a,v in re.findall(r'case 0x(.....): return \(UINT64_C\(0x(\w+)\)',source)
              for i in range(64) if int(v,16)&(1<<i)}
    if compiled!=declared:
        raise ValueError(sorted(map(hex,compiled.symmetric_difference(declared))))
    print(len(compiled),'distinct register destinations from',len(layouts),'CP scatter tables')

def pipeline():
    # Stage-specific only. Exclude AA command/result registers and the
    # dither pairs owned by seed.inc. Reject unknown pages by default.
    pages={}
    regions=((2,0x754200,0x755900,{0x7000,0x8300,0x8400,0xc000}),
             (2,0x763f50,0x764cee,{0xd800,0xd900,0xda00,0xdc00}),
             (3,0x755800,0x758c38,set(range(0xa000,0xaf00,256))|{0xba00,0xbb00,0xbc00}),
             (3,0x761efa,0x763f50,{0x7000,0x7100,0x7200,0x7300,0x7400,0x7800,0x9000}),
             (3,0x764cce,0x766040,{0x8800,0x8900}))
    for stage,a,b,valid in regions:
        for page,regs in imregs(a,b).items():
            if page not in valid:continue
            for off,pc,op in regs:
                if stage==3 and (off==0xab04 or 0xab80<=off<=0xaba4 or
                    any(off==s or off==s+4 for s in (0x7480,0x90d0,0xabe0,0xbbe4,0xbba4,0xaeb4))):
                    continue
                pages.setdefault((stage<<16)|off,[]).append((pc,op))
    return pages

def check_pipeline():
    sel=pipeline()
    source=(PEER/'v9c/cam-pipeline.inc').read_text()
    compiled={int(a,16)+4*i for a,v in re.findall(r'case 0x(.....): return \(UINT64_C\(0x(\w+)\)',source)
              for i in range(64) if int(v,16)&(1<<i)}
    if compiled!=set(sel):
        raise ValueError(sorted(map(hex,compiled.symmetric_difference(sel))))
    print(len(compiled),'selected stage 2/3 parameters across',len(set(x>>8 for x in compiled)),'pages')

if __name__=='__main__':
    check_pipeline()
    check_scatter()
    candidates=registers()
    source=(PEER/'v9c/cam-params.inc').read_text()
    compiled={int(a,16)+4*i for a,v in re.findall(r'case 0x(....): return \(UINT64_C\(0x(\w+)\)',source)
              for i in range(64) if int(v,16)&(1<<i)}
    if compiled!=set(candidates):
        raise ValueError(sorted(map(hex,compiled.symmetric_difference(candidates))))
    print(len(compiled),'constant register offsets in',len(set(k>>8 for k in compiled)),'pages')
    if '--list' in sys.argv:
        for k in sorted(candidates):print(hex(k),*[f'{op}@{pc:x}'for pc,op in candidates[k]])
