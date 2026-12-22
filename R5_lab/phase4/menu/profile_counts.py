"""Aggregate only exported graphics symbols from matched im.elf executable maps.
A TB entry is machine-level execution evidence, not a source-level call count.
"""
from pathlib import Path
import re,struct,functools
ROOT=Path(__file__).resolve().parent
FW=ROOT.parents[2]/'固件解包_A7R5_4.00'
LIB=FW/'fs/nflasha15/lib'
@functools.lru_cache(maxsize=None)
def exports(lib):
    b=(LIB/lib).read_bytes()
    if b[:6]!=b'\x7fELF\x02\x01':raise ValueError(lib)
    sh=struct.unpack_from('<Q',b,40)[0]
    ss,sc=struct.unpack_from('<HH',b,58)
    sections=[struct.unpack_from('<IIQQQQIIQQ',b,sh+i*ss) for i in range(sc)]
    table=[]
    for s in sections:
        if s[1]!=11:continue
        base=sections[s[6]][4]
        for p in range(s[4],s[4]+s[5],s[9]):
            i,flag,_,idx,val,size=struct.unpack_from('<IBBHQQ',b,p)
            if not (i and idx and size and (flag&15)==2):continue
            name=b[base+i:b.index(b'\0',base+i)].decode()
            file_offset=val-sections[idx][3]+sections[idx][4]
            table.append((name,file_offset,size))
    return table
def count(folder,log):
    data={}
    footer=None
    with (folder/'counts.tsv').open(encoding='ascii') as f:
        for row in f:
            if row.startswith('# '):
                footer=re.fullmatch(r'# blocks=(\d+) dropped=(\d+)',row.strip())
                continue
            pc,n=row.split()
            data[int(pc,16)]=int(n)
    if not footer or int(footer[2]):raise ValueError(f'incomplete profile {folder}')
    result={'compiled':int(footer[1]),'dropped':int(footer[2]),'selected':{}}
    for lib in ('libgpe.so','libObj.so','libupdaterufp.so'):
        maps=set(re.findall(r'R5_MAP ([a-f0-9]+)-([a-f0-9]+) r-xp ([a-f0-9]+) [^\n]*?/'+re.escape(lib)+r'\b',log))
        if len(maps)!=1:continue
        low,high,off=(int(x,16) for x in maps.pop())
        active={pc-low+off:n for pc,n in data.items() if low<=pc<high}
        result[lib]={'starts':len(active),'hits':sum(active.values())}
        for name,entry,size in exports(lib):
            if not re.search('^udtr_ufp_exit$|^GpeInit$|^cgl(Wait[CS]FifoAvailableMC|InitPERegsMC|PEUnitSyncMC|InitSPCRegsMC|WaitIntrOnMC|WriteSPCReg1MC)$|^IntrWaitBitCore$|notifyDrawEv|drawFramebufferEv|mpgpe5Flush|^DrawCompGpe0_core0$',name):continue
            key=next((s for s in ('notifyDraw','drawFramebuffer','Flush') if s in name),name)
            if key in result['selected']:raise ValueError('ambiguous symbol '+key)
            result['selected'][key]={'entry':active.get(entry,0),
                'blocks':sum(v for k,v in active.items() if entry<=k<entry+size)}
    return result
