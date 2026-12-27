"""Offline board evidence. CPU4 is the ARM local to ZPD, never a fifth RTOS core.
Match separate clock domains by transaction order, never by subtraction.
"""
from collections import Counter
from functools import lru_cache
import re,hashlib,struct
from pathlib import Path

@lru_cache(maxsize=256)
def optical_test(frame,start,bytes_per_line,rows):
    # Independent implementation. Reject malformed traces before iteration.
    if bytes_per_line%2 or not 0<bytes_per_line*rows<=0x100000:
        raise ValueError('ZPD extent')
    span=bytearray()
    tag=0
    for y in range(rows):
        b=(32*y+3*frame)%4096
        for x in range(bytes_per_line//2):
            a=(start+x+23*frame)%4096
            v=96+(5*a+3*b)//16+1024*((a//64+b//32)%2)+384*((a//4+b//4)%2)
            tag=(tag*33+v)&0xffffffff
            if (y==0 and x<8) or (y==rows-1 and x>=bytes_per_line//2-8):
                span.extend(struct.pack('<H',v))
    return '%08x'%tag,bytes(span)

def readback(memory,addr,n):
    for item in memory.values():
        for label,line in re.findall(r'([0-9a-f]+): ([^\r\n]+)',item):
            if int(label,16)==addr:
                return b''.join(struct.pack('<I',int(i,16))for i in re.findall('0x([0-9a-f]+)',line))[:n]
    return None
def aux_scan(events,meta,data):
    aux=[a for a in events if a[3].startswith('aux_')]
    loc=data[0x107f000-0x108000:0x1091470-0x108000]
    snap=meta.get('local_copy',{})
    digest=lambda b:hashlib.sha256(b).hexdigest()
    # ldr r0, [pc, #e4] at local 11c. BSS starts at the same
    # address as the last word of the boot copy and IRQ 0's callback.
    bss=struct.unpack_from('<I',loc,0x208)[0]
    callback=struct.unpack_from('<I',loc,0x14a0)[0]
    assert (bss,callback)==(0x1246c,0x1384)
    exact=snap.get('digest')==digest(loc)
    configured=snap.get('digest')==digest(loc[:bss]+struct.pack('<I',callback))
    if configured and snap.get('before_bss') and snap['before_bss']!=digest(loc[:bss]):
        raise ValueError('local ARM text')
    def counter(k,addr):
        return dict(Counter(a[6]for a in events if a[3]==k and a[5]==addr))
    return dict(image_bytes=len(loc),original_sha256=digest(loc),image_at_stop=snap.get('digest'),
        unchanged=exact,only_vector0_changed_to_1384=configured,before_bss_verified=exact or configured,
        power_writes=[a[2:8] for a in events if a[3]=='host_W' and a[5] in ('f1388034','f1388338')],
        first_blocks=[a[4] for a in aux if a[3]=='aux_pc'][:12],
        wfi=any(a[3:5]==['aux_pc','89bc']for a in aux),
        local_iar=counter('aux_R','f13b200c'),rtos_iar=counter('intack','f13a200c'),
        local_to_rtos=counter('aux_W','f13a1f00'),rtos_to_local=counter('host_W','f13b1f00'),
        shared_job_writes=[a[2:8]for a in events if a[3]=='host_W' and a[5]=='f8100084'][:64],
        dma_cmd=counter('aux_W','f13a8d04'),dma_status=counter('aux_R','f13a8100'),
        read_samples=[a[3:8] for a in aux if a[3]=='aux_R' and a[8]=='2'][:12],
        dispatch=[a[4:8] for a in events if a[3]=='drive_R' and a[4] in
                   ('4b1ce2','4b1ce8','4b1cea','4b1cec')][-8:])

def scan(label,events,log,meta,image):
    """Frame parameters are acquired before the pre-start strobe. Resolve
    only the prefix with both the actual device record and a matching
    request. Never count a repeated enable as a frame or as consumption."""
    aux=aux_scan(events,meta,image) if int(label.split('-')[0])>=118 else {}
    starts=[]
    reg={}
    legacy=label.startswith('116-')
    commands=('W',) if legacy else ('zpd_W',)
    for i,q in enumerate(events):
        if q[3] in commands:
            reg[q[5]]=int(q[6],16)
            if q[4:6]==['753c38','f5800c10'] and q[6]=='1':
                words=['f5800298','f58002a0','f58002a4','f58002a8','f58002ac','f5800f04']
                if any(x not in reg for x in words):continue
                hi,lo,width,pad,last,start=(reg[x]for x in words)
                starts.append((i,dict(tcb=q[2],cp_arm_us=int(q[7]) if not legacy else None,
                    base=(hi<<24)+lo,width=width,pad=pad,rows=last+1,offset=start&16383)))
    end_re=r'ZPD end frame=(\d+) addr=(\w+) line=(\d+) rows=(\d+) skip=(\d+) sig=(\w+) n=(\d+) time=(\d+)'
    ends=re.findall(end_re,log)
    rows=[]
    mem=meta.get('memory',{})
    for frame,addr,width,count,pad,sig,n,tick in ends:
        index=int(n)-1
        if index>=len(starts) or index>=24:break
        # n>24 is sparse. Only use the dense prefix for correlation.
        a,req=starts[index]
        z=starts[index+1][0] if index+1<len(starts) else len(events)
        if (req['base'],req['width'],req['rows'],req['pad'])!=(int(addr,16),int(width),int(count),int(pad)):
            break
        token,span=optical_test(int(frame),req['offset'],int(width),int(count))
        if token!=sig:raise ValueError(label+' moving target fingerprint '+n)
        q=events[a:z]
        def at(op,pc,addr):
            return [v for v in q if v[3]==op and v[4:6]==[pc,addr]]
        ack=at('svc' if legacy else 'zpd_W','751324','f5800904')
        cb=at('zpd_R','257f84','16bb0b0')
        li=at('aux_R','111f8','f13b200c')
        status=at('aux_R','11b18','f5800000')
        clear=at('aux_W','11b08','f5800000')
        job=at('aux_R','5214','f8100084')
        def when(items,mask=0):
            return next((int(v[7])for v in items if int(v[6],16)&mask==mask),None)
        # Keep an explicit distinction between a descriptor fetch and a
        # load from the actual image. DMA requires its own proof.
        def samples(op):
            return [v[4:8]for v in q if v[3]==op and req['base']<=int(v[5],16)<
                    req['base']+req['width']*req['rows']+req['pad']*(req['rows']-1)][:6]
        r=dict(**req,transfer=int(n),frame=int(frame),guest_end_ns=int(tick),bytes=int(width)*int(count),
               sig=sig,independent_match=True,cp_start_ack_us=when(ack,1),cp_end_ack_us=when(ack,16),
               cp_end_callback=cb[0][6]if cb else None,aux_irq32_us=when([v for v in li if v[6]=='20']),
               aux_status_us=when(status,16),aux_clear_us=when(clear,16),
               aux_job_read_us=when(job),aux_job_word=job[0][6] if job else None,
               cp_pixel_reads=samples('zpd_R'),aux_pixel_reads=samples('aux_R'),
               next_arm_us=starts[index+1][1]['cp_arm_us'] if index+1<len(starts)else None)
        if index==len(starts)-1 and len(ends)==len(starts):
            base=req['base']
            end=base+req['width']*req['rows']+req['pad']*(req['rows']-1)
            first=readback(mem,base,16);last=readback(mem,end-16,16)
            r.update(edge_bytes_match=(first+last==span)if first and last else None,
                     before_zero=readback(mem,base-16,16)==bytes(16),
                     after_zero=readback(mem,end,16)==bytes(16))
        rows.append(r)
    return dict(auxiliary=aux,requests_with_geometry=len(starts),ends_logged=len(ends),
        last_count=int(ends[-1][6]) if ends else 0,dense_verified=len(rows),
        distinct_signatures=len({row['sig']for row in rows}),
        first_aux_off=next((v['aux_job_read_us'] for v in rows if v['aux_job_word'] is not None and
                         not int(v['aux_job_word'],16)&1),None),
        transfers=rows)
