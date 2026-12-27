"""Reconstruct CLV transfers from unmodified guest writes and IRQ readback.
Device log time is deliberately split into virtual nanoseconds and host us.
Call this control progress, not proof that a consumer processed pixels.
"""
from collections import Counter
from functools import lru_cache
import re,hashlib
from zpd_flow import readback


@lru_cache(maxsize=128)
def optical(frame, w, h, crop, cols, rows):
    if not (0 < cols <= crop <= w <= 8192 and 0 < rows <= h <= 4096 and cols*rows<=1048576):
        return None
    phase = 23*frame
    xs = [((w-crop)//2 + x*crop//cols + phase) % 4096 for x in range(cols)]
    buf = bytearray()
    sig = 0
    for j in range(rows):
        y = (j*h//rows + 3*frame) % 4096
        for x in xs:
            v = 96+(5*x+3*y)//16+1024*((x//64+y//32)%2)+384*((x//4+y//4)%2)
            buf.append(v//16)
            sig = (33*sig+v//16) % 4294967296
    return f'{sig:08x}',bytes(buf)


def signature(buf):
    value=0
    for b in buf:value=(value*33+b)&0xffffffff
    return f'{value:08x}'


def scan(events, log, meta, folder=None):
    ports=[0xf3c11400,0xf3c11480,0xf3c22200,0xf3c22400,0xf3c32200,0xf3c32480]
    ctl, requests, reads, refresh = {}, [], [], []
    ack, markers, clears, status = [], [], [], []
    for v in events:
        event=v[3]
        if event not in ('image_W','image_R','intack','pig_R','pig_W'):continue
        pc=v[4]
        addr=int(v[5],16)
        val=int(v[6],16)
        us=int(v[7])
        if event=='image_W':
            ctl[addr]=val
            if pc=='751382' and addr in (0xf3c10068,0xf3c20068,0xf3c30068):
                clears.append((us,addr,val))
            if pc=='b2a114' and addr==ports[1] and val&1:
                s=ports[-1]
                q=0xf3c32300
                def reg(off):return ctl.get(s+off,0)
                requests.append(dict(us=us,tcb=v[2],masks=[hex(ctl.get(a,0)) for a in ports],
                         reference=hex((ctl.get(q+24,0)<<24)+ctl.get(q+32,0)) if ctl.get(q,0)&1 else None,
                         reference_pitch=ctl.get(q+36,0)+ctl.get(q+40,0),
                         axi=hex((reg(24)<<24)+reg(32)),cols=reg(36),gap=reg(40),rows=reg(44)+1,
                         width=ctl.get(ports[0]+36,0),height=ctl.get(ports[0]+44,0)+1,
                         crop=ctl.get(ports[3]+36,0)))
        elif event=='image_R' and pc=='b2a184' and addr==ports[0]:
            status.append((us,val&1))
        elif event=='pig_R' and 0xfe000000<=addr<0xfed00000:
            reads.append((us,pc,addr,val,v[2]))
        elif event=='intack' and addr==0xf13a200c and val==52:
            ack.append(us)
        elif event=='pig_W':
            if (pc,addr) in [('af8624',0x192a43c),('afe3c0',0x165e71c),('4a243a',0x192a450)]:
                markers.append((us,pc,val))
            if pc in ('4a241a','af8682') and val:
                refresh.append((us,pc))
    packets={}
    data={}
    for line in log.splitlines():
        if line.startswith('R5CP9 PFR data '):
            a=dict(re.findall(r'(\w+)=(\w+)',line))
            data[int(a['n'])]=a
            continue
        m=re.match(r'R5CP9 PIG (start|end) level=(\d+) ',line)
        if not m:continue
        a=dict(re.findall(r'(\w+)=(\w+)',line))
        packets.setdefault(int(a['n']),[]).append((m[1],int(m[2]),a))
    evidence=[]
    pending=[]
    latest={}
    for n,g in packets.items():
        complete=len(g)==6 and [(kind,k) for kind,k,_ in g]==[(e,k) for e in ('start','end') for k in range(3)]
        if not complete:
            pending.append(dict(n=n,levels=[(i,j) for i,j,_ in g],payload=data.get(n)))
            if not data.get(n) or not any(i=='end' for i,j,_ in g):continue
        a,b=g[0][2],g[-1][2]
        t=int(a['host_us'])
        end=int(b['host_us'])
        req=next((i for i in reversed(requests) if i['us']<=t),None)
        if not req:continue
        other=next((i['us'] for i in requests if i['us']>t),None)
        cutoff=other or 1<<62
        physical=int(b['addr'],16)
        width,height,stride=int(b['width']),int(b['height']),int(b['pitch'])
        geometry=(int(req['axi'],16)-physical==0x300000000 and
                  (req['cols'],req['rows'],req['gap'])==(width,height,stride-width))
        sample=optical(int(a['frame']),req['width'],req['height'],req['crop'],width,height) if geometry else None
        payload=data.get(n)
        source_ok=None
        source_req=None
        if sample and payload:
            src=int(payload['src'],16)
            if src:
                prev=latest.get(src)
                source_ok=bool(prev and req['reference']==hex(0x300000000+src) and
                        int(payload['pitch'])==req['reference_pitch']==prev[2] and
                        prev[3]<req['us'] and len(prev[0])==len(sample[1]) and
                        signature(prev[0])==payload['read'] and sample[0]==payload['raw'])
                if source_ok:
                    source_req=prev[1]
                    buf=bytes((3*x+y+2)//4 for x,y in zip(sample[1],prev[0]))
                    sample=signature(buf),buf
                    source_ok=sample[0]==payload['write']==b['sig'] and sample[0]!=payload['raw']
                else:
                    sample=None
        if sample and sample[0]==b['sig']:latest[physical]=(sample[1],n,stride,end)
        else:latest.pop(physical,None)
        if not complete:continue
        seq=[(pc,v,u) for u,pc,v in markers if req['us']<=u<cutoff]
        def mark(tag):return next(((v,u) for p,v,u in seq if p==tag),(None,None))
        command,cmd_us=mark('af8624')
        reply,cb_us=mark('afe3c0')
        observed,check_us=mark('4a243a')
        match=(command is not None and command==reply and observed==(command+1)&0xffffff
               and cmd_us<=t<=cb_us<=check_us)
        passes=sum(t<=u<cutoff for u in ack)
        handled=[(hex(addr),hex(flag)) for u,addr,flag in clears if t<=u<cutoff]
        errors=[(u,pc) for u,pc in refresh if t<=u<cutoff]
        accesses=[(u,pc,hex(addr),hex(v),task) for u,pc,addr,v,task in reads
                  if end<=u<cutoff and physical<=addr<physical+height*stride]
        tail=physical+(height-1)*stride+width-16
        peek=meta.get('memory',{})
        edge=None
        if sample and not other:
            start_bytes=readback(peek,physical,16)
            last_bytes=readback(peek,tail,16)
            if start_bytes and last_bytes:edge=start_bytes+last_bytes==sample[1][:16]+sample[1][-16:]
        evidence.append(dict(n=n,frame=int(a['frame']),request=req,host_start_us=t,host_end_us=end,
                    virt_ns=int(b['time'])-int(a['time']),device_signature=b['sig'],dst=hex(physical),
                    geometry=geometry,independent_match=bool(sample and sample[0]==b['sig']),
                    edge_readback=edge,payload=payload,source_request_n=source_req,reference_match=source_ok,
                    gic52=passes,w1c=handled,vfc=[command,reply,observed],
                    frame_control_consumed=match,callback_us=cb_us,check_us=check_us,
                    next_request_us=other,recovery=errors,observed_pixel_loads=accesses[:4]))
    memory=[]
    for key,probe in meta.get('clv_probes',{}).items():
        addr=int(key,16)
        if folder is None:continue
        name='clv-%x.bin'%addr
        if name!=probe['file']:raise ValueError('unexpected probe file')
        buf=(folder/name).read_bytes()
        if len(buf)!=392*226 or hashlib.sha256(buf).hexdigest()!=probe['sha256']:
            raise ValueError('CLV SRAM probe changed')
        last=latest.get(addr)
        memory.append(dict(addr=key,bytes=len(buf),sha256=probe['sha256'],signature=signature(buf),
                           last_observed_request=last[1] if last else None,
                           full_match=last[0]==buf if last else None))
    return dict(requests=len(requests),device_log_limited=True,complete_logged=len(evidence),
                probes=memory,partial=pending,tdllv=[v for v in log.splitlines()
                    if v.startswith('R5CP9 TDLLV ')][:32],
                distinct_tags=len({i['device_signature'] for i in evidence}),
                independently_verified=sum(i['independent_match'] for i in evidence),
                verified_feedback=sum(i['reference_match'] is True for i in evidence),
                control_matches=sum(i['frame_control_consumed'] for i in evidence),
                gic52=len(ack),w1c=Counter(hex(i[1]) for i in clears),
                reconfiguration_busy=sum(flag for _,flag in status),
                refresh_sources=Counter(pc for _,pc in refresh),
                sram_load_sites=Counter(i[1] for i in reads),events=evidence)
