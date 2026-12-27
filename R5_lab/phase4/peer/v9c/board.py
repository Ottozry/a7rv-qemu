"""Build the round B CP board using the frozen 11.1.2 recipe."""
from pathlib import Path
import subprocess, shlex
import sys,struct
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'v9'))
import cpboard, factory9
sys.path.insert(0,str(HERE.parent))
from v7.boot import IMAGE,SHA
from hashlib import sha256
def port_table(out):
    # +b29f32 uses the 12-byte records up to, but not including, index FD.
    d=IMAGE.read_bytes()
    if sha256(d).hexdigest()!=SHA:raise ValueError('4.00 CP required')
    bases={}
    for i in range(253):
        base,ch,kind,slot,_=struct.unpack_from('<IIBBH',d,0x1115490-0x108000+i*12)
        if not base and not ch:continue
        if base&4095 or not (0xf3400000<=base<0xf5600000) or slot>=8 or (
            ch-base not in range(0x200,0x600,128)):
            raise ValueError((i,hex(base),hex(ch),slot))
        # Entry 233 shares a status nibble despite a different channel address.
        mask,channels=bases.get(base,(0,0))
        bases[base]=(mask|(15<<(4*slot)),channels|(1<<((ch-base-512)//128)))
    assert len(bases)==62
    # Three groups of 253 channel words, indexed by b2a2ac / b2a392 / b2a58a.
    controls=struct.unpack_from('<759I',d,0x111606c-0x108000)
    if len(set(controls))!=759 or controls[231]!=0xf30030a0 or any(
            not (0xf3000000<=v<0xf3004000) or v&3 or
            v!=controls[i%253]+(i//253)*128 for i,v in enumerate(controls)):
        raise ValueError('media channel map')
    with out.open('a') as f:
        print('static const uint16_t media_offsets_b[759]={',file=f)
        for v in controls:print(f'    {v&65535:#x},',file=f)
        print('};',file=f)
        print('static const uint32_t media_bases_b[][3]={',file=f)
        for base,(mask,channels) in sorted(bases.items()):
            print(f'    {{ {base:#x}u,{mask:#x}u,{channels:#x}u }},',file=f)
        print('};',file=f)
def hdmi_table(out):
    # 4.00 HDMI register fields, first transaction 1166a9c -> 11810cc.
    d=IMAGE.read_bytes()
    masks={}
    for pos in range(0x11810cc,0x118395c,16):
        reg,mask,shift,shadow=struct.unpack_from('<4I',d,pos-0x108000)
        if not (0x100<=reg<0x8000 and 0<mask<=255 and shift<8 and
                0x11808fc<=shadow<0x11810cc):raise ValueError(hex(pos))
        masks[reg]=masks.get(reg,0)|mask
    if len(masks)!=500:raise ValueError('HDMI field map')
    with out.open('a') as f:
        print('static const uint8_t hdmitx_mask_b[32768]={',file=f)
        for reg,mask in sorted(masks.items()):print(f'    [{reg:#x}]={mask:#x},',file=f)
        print('};',file=f)
base_include=cpboard.include
def include(out):
    base_include(out)
    port_table(out)
    hdmi_table(out)
    data=factory9.factory()[0xef000:]
    groups,=struct.unpack_from('<I',data,16)
    count,first=struct.unpack_from('<HI',data,256+6*0xf9)
    assert count>0x14a
    field,=struct.unpack_from('<I',data,258+6*(groups+first+0x14a))
    pos=field&0xffffff
    size,=struct.unpack_from('<H',data,pos)
    assert field>>24==255 and size==4608
    values={}
    for op,addr,mask in struct.iter_unpack('<III',data[pos+2:pos+2+size]):
        if op!=2 or (addr>>12)!=0xf1388:continue
        reg,alias=divmod(addr&0xfff,16)
        assert (0x40<=reg<=0xbd or reg in (0xd3,0xd9)) and alias in (4,8)
        value=values.get(reg,0)
        values[reg]=(value|mask) if alias==4 else (value&~mask)
    with out.open('a') as f:
        print('static const uint32_t cp_pad_reset[256]={',file=f)
        for reg,x in sorted(values.items()):print(f'    [{reg}]={x:#x}u,',file=f)
        print('};',file=f)
if __name__=='__main__':
    flags=shlex.split(subprocess.check_output(['pkg-config','--cflags','--libs','glib-2.0'],text=True))
    dest=HERE.parent/'out/cp-watch9c.so'
    tmp=dest.with_suffix('.next')
    subprocess.run(['cc','-O2','-fPIC','-shared','-I'+str(cpboard.Q/'include/plugins'),
                    str(HERE/'watch.c'),'-o',str(tmp),*flags],check=True)
    tmp.replace(dest)
    cpboard.HERE=HERE
    cpboard.DEST=HERE.parent/'out/qemu-r5-cp9c'
    cpboard.include=include
    cpboard.build()
