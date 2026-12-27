"""Offline assertions for the 4.00 AppFw Tv, ISO and synchronous request paths.

Decodes the local AArch64 ELF. Does not run guest instructions, write
guest state or generate commands. Relative locations are module offsets.
"""
import json
import mmap
from pathlib import Path
import struct

HERE=Path(__file__).resolve().parent


def require(cond, msg):
    if not cond:
        raise ValueError(msg)


def signed(n, bits):
    sign=1<<(bits-1)
    return (n^sign)-sign


def review(data):
    require(data[:6] == b'\x7fELF\x02\x01', 'ELF64 LE required')
    pos=struct.unpack_from('<Q',data,40)[0]
    size,n,names=struct.unpack_from('<HHH',data,58)
    sections=[struct.unpack_from('<II4QII2Q',data,pos+size*k) for k in range(n)]
    def string(p):
        end=data.find(b'\0',p,p+1024)
        require(end>p,'bad string')
        return data[p:end].decode('ascii')
    sec={string(sections[names][4]+s[0]):s for s in sections if s[0]}
    def addr(a):
        for key in ('.text','.rodata'):
            s=sec[key]
            if s[3] <= a < s[3]+s[5]:
                return s[4]+a-s[3]
        raise ValueError(hex(a))
    def word(a):
        return struct.unpack_from('<I',data,addr(a))[0]
    def branch(pc):
        op=word(pc)
        require(op>>26 in (5,37),f'expected B or BL at {pc:x}')
        return pc+signed(op&0x3ffffff,26)*4
    def link(pc, expected):
        require(branch(pc)==expected, f'changed call at {pc:x}')
    def symbol(pc):
        slot=(branch(pc)-sec['.plt'][3]-32)//16
        require(0<=slot<sec['.rela.plt'][5]//24,'bad PLT entry')
        ndx=struct.unpack_from('<I',data,sec['.rela.plt'][4]+slot*24+12)[0]
        name=struct.unpack_from('<I',data,sec['.dynsym'][4]+ndx*24)[0]
        return string(sec['.dynstr'][4]+name)
    def literal(pc,adds):
        op=word(pc)
        require((op&0x9f000000)==0x90000000,hex(pc))
        page=signed(((op>>5)&0x7ffff)<<2 | ((op>>29)&3),21)
        val=(pc & ~4095)+(page<<12)
        for i in adds:
            q=word(i)
            require((q&0xff800000)==0x91000000 and (q&31)==(op&31)
                    and ((q>>5)&31)==(op&31),hex(i))
            val+=((q>>10)&4095)<<(12*((q>>22)&1))
        return val

    for pc,dest in (
        (0x1b709c4,0x1b70214),(0x1b7027c,0x2775248),(0x27752b0,0x2774ff8),
        (0x2775088,0x28a3d18),(0x319171c,0x28a3d18),
        (0x34ab8f4,0x3508cbc),(0x3508ce4,0x3561fe4),(0x3562058,0x355882c),
        (0x33d69a8,0x35072bc),(0x35072e4,0x3565468),(0x35654cc,0x355882c),
        (0x35589cc,0x17fc5d4),(0x3558a00,0x352bdb0),(0x352bdd4,0x3180ea4),
        (0x3558a2c,0x17fc630),(0x318b068,0x28add30),(0x318a810,0x28add30),
        (0x348e458,0x3508b3c),(0x3508b64,0x35626b4),(0x3562738,0x3551344),
        (0x355a00c,0x3551344),(0x3551388,0x354c1c0),(0x3562768,0x355882c),
        (0x348e490,0x35044cc),(0x35044f4,0x35281a8),(0x355bbe4,0x355882c)):
        link(pc,dest)
    checks={0x17fc5e8:"pthread_mutex_lock",0x35589d8:"osal_snd_msg",
            0x3180efc:"_M_futex_wait_until",0x3558a24:"osal_free_msg",
            0x17fc640:"pthread_mutex_unlock",0x3692598:"vsnprintf"}
    for pc,name in checks.items():
        require(name in symbol(pc),f'changed import {name}')
    lock=literal(0x35589c0,[0x35589c4])
    require(lock == 0x89bccb8,'unexpected mutex')
    for pc,op in ((0x3565490,0x3003),(0x3562008,0x401c),(0x35626e8,0x4029),
                  (0x3558d14,0x4029)):
        require((word(pc)&0xffffffe0) == (0x52800000|(op<<5)),hex(pc))
    require(word(0x35589f8)==0xb4000196,'expected conditional reply wait')
    label=string(addr(literal(0x33d69ac,[0x33d69b4])))
    require(label=='EV CamReady','unexpected ready marker')
    for pc,insn in ((0x3191724,0xb9001a60),(0x34ab8a4,0xb9401801),
                    (0x3562014,0x3900a3a1),(0x318b070,0xb9002a60),
                    (0x348e3f4,0xb9402a60),(0x355138c,0x39002260)):
        require(word(pc)==insn,f'field layout changed at {pc:x}')
    iso_field=literal(0x28add30,[0x28add34,0x28add38,0x28add3c])
    table=literal(0x354c1c8,[0x354c1cc])
    require(iso_field==0x7effa98+0x205b8,'unexpected ISO model offset')
    values=[]
    for i in range(42):
        p=0x354c1e0+4*signed(data[addr(table+i)],8)
        op=word(p)
        require((op&0xffe0001f)==0x52800000 and word(p+4)==0xd65f03c0,
                'ISO conversion is no longer a constant return')
        values.append((op>>5)&65535)
    require(values==[0,*range(7,48)],'unexpected ISO index map')
    # The optional BB update uses the same ISO field as the CP message.
    # It loads the sequence object at +0x28 and indexes a 41-entry table
    # by (model index - 1), with an out-of-range default of zero.
    for pc,op in ((0x348e480,0xb9402a60),(0x35281c0,0x51000400),
                  (0x35281c4,0x7100a01f),(0x3528234,0x52800001)):
        require(word(pc)==op,'ISO numeric path changed')
    iso_numeric=literal(0x35281e8,[0x35281ec])
    rates=[0,*struct.unpack_from('<41I',data,addr(iso_numeric))]
    require(rates[5]==100 and all(a<b for a,b in zip(rates,rates[1:])),'unexpected rates')
    # Actual CP feedback is separate from the command builder. Check all
    # 41 fixed ISO codes against the incoming conversion's own switch.
    link(0x3556a30,0x3550804)
    link(0x35552f0,0x3549afc)
    for pc,op in ((0x3549b0c,0x79401000),(0x3549b18,0xb9400e81),
                  (0x3550808,0x51001c82),(0x355080c,0x7100a05f),
                  (0x3556a20,0x39402660),(0x3556a28,0x39402260),
                  (0x355081c,0x38624800),(0x3550820,0x10000062),
                  (0x3550824,0x8b208840),(0x3550828,0xd61f0000),
                  (0x355083c,0xb9000420),(0x3550840,0x52800020)):
        require(word(pc)==op,'feedback field layout changed')
    incoming=literal(0x3550814,[0x3550818])
    for i in range(41):
        pc=0x355082c+4*signed(data[addr(incoming+i)],8)
        require(word(pc)==0x52800000|((i+1)<<5),'changed ISO feedback index')
        if i>1:
            link(pc+4,0x355083c)
    require(rates[26]==12800,'changed model rate')
    return dict(version='4.00',shared_mutex=hex(lock),calls=['3003','401c','4028','4029'],
                sync_functions=list(checks.values())[:5],after_3003_trace=label,
                iso_model=hex(iso_field),iso_lut=hex(table),iso_codes=values,
                iso_numeric=hex(iso_numeric),iso_values=rates,iso_feedback_lut=hex(incoming),
                limit='Static call paths only. No claim of runtime parameter application.')


if __name__=='__main__':
    fw=next(HERE.parents[4].glob('*_A7R5_4.00'))
    with (fw/'fs/nflasha15/lib/appFw.so').open('rb') as f, mmap.mmap(
            f.fileno(),0,access=mmap.ACCESS_READ) as data:
        print(json.dumps(review(data),indent=2))
