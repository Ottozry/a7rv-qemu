"""Only count writes visible at the hardware boundary. A control bit
assertion alone cannot establish a transfer, a completion or a frame.
Time in host monotonic microseconds. CP plugin introduced in run B92.
"""
from collections import Counter,defaultdict

def descriptor(words):
    # b29e40..b29e62 stores the split address, b2aa8a..b2aab4
    # validates low + line_bytes + (high << 24). A nonzero mode can
    # bypass both address registers. Do not reinterpret those as DMA 0.
    ctl=words[0]
    mode=(4 if ctl&4096 else 3) if ctl&2048 else 0
    info=dict(mode=mode,word24=words.get(9),word2c=words.get(11))
    if mode or 6 not in words or 8 not in words:return info
    a=(words[6]<<24)+words[8]
    info['image_bus']=hex(a)
    # 0xcad0e0..0xcad15f image-bus to CP apertures. Record a
    # candidate start only. Neither mapping nor arming proves transfer.
    for bus,base,n in ((0,0,0x80000000),(0x100000000,0x80000000,0x7e000000),
                        (0x3fe000000,0xfe000000,0x500000),(0x3fe800000,0xfe800000,0x500000)):
        if bus<=a<bus+n:
            info['cp_aperture']=hex(base+a-bus)
            break
    return info

def image_ports(events):
    io=Counter()
    reg=defaultdict(dict)
    samples=[]
    touches=Counter()
    for a in events:
        if a[3] not in ('image_R','image_W'):continue
        op=a[3][-1]
        pc,va,v=map(lambda i:int(i,16),a[4:7])
        ts,seq=map(int,a[7:9])
        io[op]=seq
        if op!='W':continue
        b,off=divmod(va,65536)
        origin=0x1200 if b in (0xf341,0xf351,0xf3c1,0xf434) else 0x2200
        if b==0xf358 and off<0x400:origin=0x200
        if not (origin<=off<origin+8*128) or b==0xf348:continue
        base=va&~127
        ch=hex(base)
        word=(va-base)//4
        d=reg[ch]
        prev=d.get(word,0)
        d[word]=v
        if word==1 and v&0x40000000:
            d[0]=d.get(0,0)&~1
        if word==0 and v&1:
            taps='reassert' if prev&1 else 'enable'
            touches[ch+'/'+taps]+=1
            if len(samples)<64:
                samples.append(dict(host_us=ts,control=ch,edge=taps,from_pc=hex(pc),
                                    descriptor=descriptor(d),
                                    cpu=int(a[1]),tcb=a[2],registers={hex(k*4):hex(x) for k,x in d.items()}))
    return dict(trace_last_index=dict(io),trace_limited=any(i>=125000 for i in io.values()),
                observed_configured_channels=sorted(reg),enable_write_counts=dict(touches),
                first_enable_writes=samples)
