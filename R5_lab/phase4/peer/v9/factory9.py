"""Read-only extraction of reset pins and CP boot parameters from stock BK4."""
from pathlib import Path
import hashlib,struct
HERE=Path(__file__).resolve().parent
PP=next(HERE.parents[3].glob('*_A7R5_4.00'))/'tar/0110_backup/SYSIPSX-DSLR/GL/CX89200_UC2.bin'
PP_SHA='0fa2005692fdc7ca76f5148696efca30559b7043f568412b9c1cec971753f335'
def factory():
    data=PP.read_bytes()
    if hashlib.sha256(data).hexdigest()!=PP_SHA:raise ValueError('expected stock 4.00 UC2 factory records')
    for off in (0,0xef000):
        assert data[off+12:off+16]==b'BK4\0'
    return data
def _extent(record):
    return sum(struct.unpack_from('<II',record,24))
def _bus_field(record,field):
    groups,=struct.unpack_from('<I',record,16)
    count,first=struct.unpack_from('<HI',record,256+6*0xfa)
    if not 0<=field<count:raise ValueError('missing boot descriptor')
    raw,=struct.unpack_from('<I',record,258+6*(groups+first+field))
    if raw>>24!=8:raise ValueError('boot descriptor width')
    return struct.unpack_from('<Q',record,raw&0xffffff)[0]
def cp_layout():
    # Stock CP +534f08 installs the *local* index first. +ba8650 discovers
    # the other record on the next 4K boundary. Preserve both payloads.
    source=factory()
    n=_extent(source)
    ap=source[:n]
    cp=source[(n+4095)&~4095:]
    if len(cp)!=_extent(cp) or cp[12:16]!=b'BK4\0':raise ValueError('CP backup extent')
    local=cp+bytes(-len(cp)%4096)+ap
    if hashlib.sha256(local).hexdigest()!='dc3aca27e430747b9edb149459eee845b16fbdff86d90948f4bb354b14451ee0':
        raise ValueError('unexpected CP view')
    # Table +cace60 maps the 0x8_00000000 window onto physical 0.
    info={hex(i):_bus_field(cp,i) for i in (0x167,0x182,0x183,0x19d,0x1a9)}
    if list(info.values())!=[0x803f80000,0x809a08e00,0x19000,0x800100000,0x804000000]:
        raise ValueError('unexpected CP DRAM layout')
    return local,info
def pins(rec):
    group_count,=struct.unpack_from('<I',rec,16)
    count,first=struct.unpack_from('<HI',rec,256+6*0xf9)
    assert group_count==819 and count>0x14a
    field,=struct.unpack_from('<I',rec,256+6*(group_count+first+0x14a)+2)
    assert field>>24==255
    start=field&0xffffff
    size,=struct.unpack_from('<H',rec,start)
    assert size==4608
    regs=[[0]*4 for _ in range(19)]
    for op,address,value in struct.iter_unpack('<III',rec[start+2:start+2+size]):
        if op!=2 or not 0xf101d000<=address<0xf1030000:continue
        bank,reg=divmod(address-0xf101d000,4096)
        if (reg&15) not in (4,8) or (reg&0xff0) not in (0,32,48,64):
            raise ValueError('unexpected GPIO operation')
        k=(0,32,48,64).index(reg&0xff0)
        if (reg&15)==4:regs[bank][k]|=value
        else:regs[bank][k]&=~value
    return regs
def initial():
    data=factory()
    ap,cp=pins(data[:0xef000]),pins(data[0xef000:])
    # Factory H/L are extracted from the output latch, control never
    # comes from an AP command, UI state or a canned message.
    assert ap[18][0]&ap[18][2]&0x300==0x300 and cp[17][1]&4
    assert cp[18][0]&cp[18][2]&12==12 and ap[17][1]&24==24
    return ap,cp
def include(dst):
    with dst.open('w') as out:
        for name,words in zip(('ap','cp'),initial()):
            print('static const uint32_t '+name+'_reset9[19][4]={',file=out)
            for row in words:print('    {'+','.join(hex(v)+'u' for v in row)+'},',file=out)
            print('};',file=out)
if __name__=='__main__':
    for title,values in zip(('AP','CP'),initial()):
        print(title,[list(map(hex,row)) for row in values[17:]])
