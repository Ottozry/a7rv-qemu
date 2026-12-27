"""Independent physical P2S -> integration -> ADC -> paired DMA evidence.
No camera application parameters are read here. Compare UI/AE separately.
Only use runs with complete wire traces and the linear sensor backend.
"""
from pathlib import Path
from collections import Counter
import json,re,argparse,sys,hashlib
import numpy as np
B=Path(__file__).resolve().parent
sys.path[:0]=[str(B),str(B/'pair/offline')]
import serial_trace,dst_flow

def parse(line):
    return dict(re.findall(r'([A-Za-z_0-9]+)=([0-9a-f]+)',line))
def expect(x,msg):
    if not x:raise ValueError(msg)
def value(r,a,mask):
    return (r[a]+256*r[a+1]) & mask

def gate(data,r):
    h,v=int(data['H']),int(data['V'])
    shr=value(r,0x16,0x3fff)
    svr=value(r,0x12,0xfff)
    spl=value(r,0x14,0xfff)
    agd=value(r,0x2e,0xfff)
    expect(agd==value(r,0x30,0xfff) and agd<4095 and not r[45]&1,'conversion')
    expect(h==525 and v==2288 and 0<shr<v//2 and 0<=spl<=svr<=15,'clock')
    lines=v//2*(1+svr-spl)-shr
    ns=(lines*h*2000+18)//36
    q=int(ns/8e6*(4095/(4095-agd))*65536+.5)
    out=dict(shr=shr,svr=svr,spl=spl,agd=agd,lines=lines,ns=ns,q16=q)
    for k,want in out.items():expect(int(data[k])==want,'gate mismatch '+k)
    return out

def inspect(run,stream=False):
    p,=(B/'runs').glob(str(int(run))+'-*')
    info=json.loads((p/'result.json').read_text())
    cfg=info['ap_boot']['optical_input']
    light=[tuple(map(int,z.split('='))) for z in cfg['steps'].split(',')]
    log=(p/'exceptions.log').read_text()
    def get(x):return [parse(line)for line in log.splitlines() if line.startswith('R5CP9 '+x+' ')]
    adc=[x for x in get('ADC')if 'lux_q12' in x and 'frame' in x]
    gates=get('GATE')
    expect(adc and len(adc)==len(gates),'no paired sensor records')
    tor={n:(t,h,d,w,s) for n,t,h,d,w,s in serial_trace.written(p)}
    # Only count complete main register bursts. Prove alignment to the
    # sensor's own skip cadence separately from the requested PIG phase.
    valid=set()
    wait=0
    for n,(t,h,d,w,s)in tor.items():
        if not all(i in w for i in range(18,24)):continue
        if wait:
            wait-=1
        else:
            valid.add(n)
            wait=value(s,18,4095)
    base=int(adc[0]['frame'])
    data=[]
    last=None
    for g,a in zip(gates,adc,strict=True):
        frame,n=int(g['frame']),int(g['tx'])
        expect(a['frame']==g['frame'] and (last is None or frame>last['frame']),'gate ordering')
        expect(n in tor and tor[n][0]<=int(g['time']),'unshifted sensor')
        if n+1 in tor:expect(tor[n+1][0]>=int(g['time']),'stale latch')
        delay=cfg.get('motion_after',0)
        tick=max(frame-base-delay,0) if delay else frame
        phase=min(tick%64,64-tick%64)
        level=next(x for k,x in reversed(light)if frame>=base+k)
        expect(int(a['lux_q12'])==level and int(a['pan'])==(0 if cfg['stationary'] else phase*5),'optics')
        if last and last['ok']:
            for k in ('tx','agd','lines','ns','q16'):expect(int(a[k])==last[k],'ADC '+k)
            expect(int(a['valid']) and int(a['staged'])==last['frame'],'invalid integration')
        else:expect(not int(a['valid']),'uninitialized exposure')
        current=dict(frame=frame,tx=n,ok=int(g['ok']),sensor_phase=n in valid,us=int(g['host_us']))
        if current['ok']:current.update(gate(g,tor[n][-1]))
        data.append(dict(input=current,adc={k:int(v) for k,v in a.items()}))
        last=current
    summary=dict(run=p.name,cp=info['executable'],optical=cfg,p2s=len(tor),
        accepted_on_serial_clock=len(valid),latched=len(gates),matched=sum(x['input']['sensor_phase'] for x in data),
        rejected=[x['input']['frame']for x in data if not x['input']['ok']],
        off_phase=[(x['input']['frame'],x['input']['tx'])for x in data if not x['input']['sensor_phase']],
        distinct_responses=len({int(q['q16'])for q in adc if int(q['valid'])}))
    if stream:
        digest=info['target']
        raw=(B/'stimuli'/(digest+'.u12')).read_bytes()
        expect(hashlib.sha256(raw).hexdigest()==digest,'input')
        target=np.frombuffer(raw,'<u2').reshape(904,1728)
        events=get('DSTLV')
        by_frame={a['frame']:a for a in adc}
        expect(len(events)>1 and len(events)%2==0,'paired DMA')
        pairs=[]
        for x,y in zip(events[::2],events[1::2]):
            expect(x['frame']==y['frame'] and x['lane']=='0' and y['lane']=='1','pair')
            a=by_frame[x['frame']]
            f=int(a['frame'])
            fifo,view=dst_flow.optical(f,target,a)
            expect(int(a['host_us'])<=int(x['host_us']) and
                   x['in']==y['in']==dst_flow.signature(fifo.tobytes()) and
                   x['sig']==dst_flow.signature(view[:,:800].tobytes()) and
                   y['sig']==dst_flow.signature(view[:,800:].tobytes()),'DMA '+str(f))
            pairs.append(dict(frame=f,tx=int(a['tx']),source=x['in'],out=[x['sig'],y['sig']],
                    addr=x['dst'],us=int(y['host_us']),mean=round(float(view.mean()),4)))
        summary['verified_dma_pairs']=len(pairs)
        summary['pairs']=pairs
    summary['series']=data
    summary['log_sha256']=hashlib.sha256((p/'exceptions.log').read_bytes()).hexdigest()
    return summary

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',type=int)
    parser.add_argument('--verify-dma',action='store_true')
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    z=inspect(args.run,args.verify_dma or args.save)
    print({k:v for k,v in z.items()if k not in ('series','pairs','cp','log_sha256')})
    if args.save:
        dest=B.parent/'proof/v9c/sensor'/(z['run']+'.json')
        dest.parent.mkdir(exist_ok=True)
        blob=json.dumps(z,indent=1)+'\n'
        if dest.exists():expect(dest.read_text()==blob,'changed record')
        else:dest.write_text(blob,encoding='ascii')
