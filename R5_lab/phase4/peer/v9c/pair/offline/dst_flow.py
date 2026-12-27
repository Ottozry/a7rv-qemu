"""Verify observed paired TDLLV to DSTLV diagnostic transfers; never a live control."""
import collections,hashlib,json,re
from pathlib import Path
import numpy as np
from bisect import bisect_right
def fields(s):
    return dict(re.findall(r'([a-z_0-9]+)=([^ ]+)',s))
def signature(src):
    # Vector reduction of the device's complete unsigned 32-bit stream.
    a=np.frombuffer(src,np.uint8).astype(np.uint32)
    if not a.size:return '00000000'
    k=33
    while len(a)>1:
        if len(a)&1:a=np.concatenate((np.zeros(1,np.uint32),a))
        a=a[0::2]*np.uint32(k)+a[1::2]
        k=k*k&0xffffffff
    return f'{a.item():08x}'
def optical(frame,target=None,adc=None):
    if target is not None:
        # This input has overscan for a 160-column pan. Native active
        # sample columns and a separate byte-domain FIFO cross-check.
        pan=(32-abs(frame%64-32))*5 if adc is None else int(adc['pan'])
        active=target[:,pan:pan+1568]
        if adc is not None:
            if not 0<=pan<=160:raise ValueError('optical bounds')
            energy=(active.astype(np.uint64)*int(adc['lux_q12'])+2048)>>12
            q=int(adc['q16']) if int(adc['valid']) else 0
            active=np.minimum(4095,(energy*q+32768)>>16)
        active=(active//16).astype(np.uint8)
        fifo=active[:,np.arange(3920)*2//5]
        return fifo,active
    x=(np.arange(3920,dtype='uint32')+23*frame)%4096
    y=(np.arange(904,dtype='uint32')[:,None]+3*frame)%4096
    val=96+(5*x+3*y)//16+1024*((x//64+y//32)%2)+384*((x//4+y//4)%2)
    raw=(val//16).astype('uint8')
    view=raw[:,(np.arange(1568)*2+1)*5//4]
    return raw,view
def transfer(folder,meta,events,log):
    # No guest state changes. Distinguish W1C from initial clears,
    # callbacks from pixel reads, and readback from source control.
    traces=[fields(s) for s in log.splitlines() if s.startswith('R5CP9 DSTLV frame=')]
    clk=collections.defaultdict(list)
    status=collections.defaultdict(list)
    obs=[]
    spans=[(int(q['host_us']),int(q['dst'],16),int(q['pitch']),int(q['rows']),int(q['cols'])) for q in traces]
    for v in events:
        if v[3]=='reference':clk[v[4]].append(int(v[6]))
        elif v[3] in ('image_W','image_R'):
            if not v[5].startswith(('f3c9','f3d9')):continue
            lane=int(v[5][2]=='d')
            a=int(v[5][4:],16)
            t=int(v[7])
            data=int(v[6],16)
            if a==0x2000 and v[3]=='image_W' and data&1:clk[lane].append(t)
            if a==0x1000:status[lane].append((t,v[3],v[4],data))
        elif v[3] in ('dst_R','pig_R') and v[5].startswith('fe'):
            addr=int(v[5],16)
            if any(t<int(v[7]) and 0<=addr-a<pitch*rows and (addr-a)%pitch<cols
                       for t,a,pitch,rows,cols in spans):obs.append(v)
    def next_t(seq,t):
        i=bisect_right(seq,t)
        return seq[i] if i<len(seq) else None
    pairs=[]
    for item in traces:
        lane=int(item['lane'])
        us=int(item['host_us'])
        i=bisect_right(clk[lane],us)
        start=clk[lane][i-1] if i else None
        after=clk[lane][i] if i<len(clk[lane]) else None
        ack=[]
        for t,op,pc,x in status[lane]:
            if t<=us:continue
            if after and t>=after:break
            if not ack and (op!='image_R' or x!=0x1001 or pc!='b29f88'):continue
            ack.append((t,op,pc,x))
            if op=='image_R' and x==0 and pc=='b29fbe':break
        acked=[k[3] for k in ack if k[2] in ('b29fb8','b29fbe')]==[15,4096,61440,0]
        cb=next_t(clk['4b2168'],ack[-1][0]) if acked else None
        pairs.append(dict(**item,armed=start,ack=ack,w1c=acked,subsequent_arm=after,
                next_shared_callback=cb if cb and (not after or cb<after) else None))
    summary=dict(logged_lanes=len(pairs),w1c=sum(x['w1c'] for x in pairs),
        irq_handlers=[len(clk[a]) for a in ('512248','5122f0')],
        starts=[len(clk[i]) for i in range(2)],callbacks=len(clk['4b2168']),
        dst_reads=obs[:12],logged_distinct_inputs=len(set(x['in'] for x in pairs)),
        stream=pairs,original_pixel_use='unverified')
    # Distinguish full test-signal checks from unobserved pixels. A
    # logged digest need not be the last DMA when telemetry is sparse.
    latest={}
    for a,b in zip(pairs[::2],pairs[1::2]):
        if a['frame']==b['frame'] and a['lane']=='0' and b['lane']=='1':
            latest[a['dst']]=(a,b)
    summary['banks']={}
    target=None
    if meta.get('target'):
        digest=meta['target']
        if not re.fullmatch('[a-f0-9]{64}',digest):raise ValueError('target id')
        source=folder.parents[1]/'stimuli'/(digest+'.u12')
        raw=source.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('source changed')
        target=np.frombuffer(raw,'<u2').reshape(904,1728)
        summary['irradiance_sha256']=digest
    samples={int(d['frame']):d for line in log.splitlines()
             if line.startswith('R5CP9 ADC frame=') and (d:=fields(line))}
    for addr,(a,b) in latest.items():
        if (int(b['dst'],16)-int(addr,16),a['cols'],b['cols'],a['pitch'],b['pitch'],
            a['rows'],b['rows'])!=(800,'800','768','1600','1600','904','904'):continue
        sample=samples[int(a['frame'])] if samples else None
        raw,view=optical(int(a['frame']),target,sample)
        check=dict(frame=int(a['frame']),source=signature(raw.tobytes()),
                   outputs=[signature(p.tobytes()) for p in (view[:,:800],view[:,800:])])
        check['consistent']=a['in']==b['in']==check['source'] and check['outputs']==[a['sig'],b['sig']]
        probe=next((probe for key,probe in meta.items() if key.startswith('dst_probe') and
                    probe.get('address')=='0x'+addr),None)
        if probe:
            if probe['file']!='dst-'+addr+'.bin':raise ValueError('probe path')
            buf=(folder/probe['file']).read_bytes()
            if hashlib.sha256(buf).hexdigest()!=probe['sha256']:raise ValueError('SRAM hash')
            mem=np.frombuffer(buf,np.uint8).reshape(904,1600)
            if len(clk[0])>len(traces)//2+1:
                check['later_arms_outside_log']=True
            else:
                check['matching_bytes']=int((view==mem[:,:1568]).sum())
                check['all_recorded_pixels']=bool(np.array_equal(view,mem[:,:1568]))
        summary['banks'][addr]=check
    if pairs:summary['test_pattern_last']=summary['banks'].get(pairs[-2]['dst'] if len(pairs)>1 else '',{})
    summary['complete_pairs_by_rc_counter']=sum(a[3:7]==['pig_W','49f990','1918a58','0'] for a in events)
    summary['gic_ack']={str(line):sum(x[3]=='intack' and x[5]=='f13a200c' and
                int(x[6],16)&1023==line for x in events)for line in (66,67,68,69)}
    return summary
