"""Read-only CP 4.00 center-cell audit. Uses meter_live exclusively when present.

For historical runs, project actual edge/drive events to the same coordinates.
No inference from trigger parity, neighboring slots, AP settings or screen pixels.
Example: python -B v9c/irq/meter_live.py 164 --write
"""
import argparse
from bisect import bisect_left
from collections import Counter
import json
import re

import numpy as np
from idt_trace import (PEER, ROOT, OUT, SHA, M, AE, HS, POST, STATUS,
                       capture_index, sha, verify_abi, physical, hw_check)
from sensor_input import parse_adc

SLOTS = (0x1f33f7c,0x1f347e4)
DMAS = (0x33284000,0x3328e000)
CENTER = 49*12
GATES = (0x885e78,0x885ec8,0x885ed0,0x885ed6,0x885eda,0x886984,0x886994,0x8869de)
TAGS = (0x85914a,0x85915e,0x859168,0x85916c)
DECISION = (0x86d602,0x86d6e8,0x86d51e,0x859b94,0x8552b4,0x855416,
            0x855446,0x8555ce,0x30e398,0x30e3a6,0x30e3b6,0x30e454)


def selected(m):
    p,a = m.pc,m.addr
    if m.task==HS:
        return (p in (0x776d24,0x776d30) and a==0xf359000c or
                p==0x775e90 and a in (0xf3591098,0xf359109c))
    if m.task==POST:
        return (p in (0x2e8352,0x2e8452,0x2e8476,0x2ee298) or
                p==0x2ee290 and a-0x84c in SLOTS or
                p==0x775de8 and a==STATUS or
                p in (0x5f51ec,0x5f51f4) and any(0<=a-d-CENTER<=8 for d in DMAS))
    if m.task==AE:
        return (p in GATES+DECISION+TAGS or p==0x82d426 or
                (a==0x1f0a83b and m.rw=='W') or
                p==0x5f51ec and a==0x1f10a58 or p==0x86d418 and a==0x1f0f75c or
                p==0x32b87e and a-CENTER in SLOTS or p==0x32b87a and a-CENTER-4 in SLOTS)
    return False


def parse_cp(cp):
    live = b' meter_live_' in cp
    bus, last = [],{}
    for raw in cp.splitlines():
        if live:
            if b' meter_live_' not in raw:
                continue
        elif b' edge_' not in raw and b' drive_W ' not in raw:
            continue
        v = raw.split()
        if live:
            cpu,seq=int(v[1]),int(v[10])
            if seq!=last.get(cpu,0)+1:
                raise ValueError(f'meter_live gap on CPU {cpu}, seq {seq}')
            last[cpu]=seq
        if v[2] not in (b'19d9784',b'19d9b4c',b'19d82e4'):
            continue
        m=M(int(v[7]),int(v[2],16),v[3][-1:].decode(),
            *(int(x,16) for x in v[4:7]),4 if v[3]==b'drive_W' else 1<<int(v[9]))
        if selected(m):
            bus.append(m)
    if not bus:
        raise ValueError('No CP metering observations')
    return live, sorted(bus,key=lambda m:m.us)


def unique(events,p,addr=None):
    found=[m for m in events if m.pc==p and (addr is None or m.addr==addr)]
    return found[0] if len(found)==1 else None


def trace(log, bus, live, scene, group):
    adc = parse_adc(log)
    captured, matched = capture_index(log)
    latched = group>=165 or bool(captured)
    writes, done, dup = {},{},set()
    for line in log.splitlines():
        if 'R5CP9 GRID ' not in line or 'frame=' not in line:
            continue
        v = dict(re.findall(r'(\w+)=([^ ]+)',line))
        n=int(v['frame'])
        table = writes if 'dma' in v else done
        if n in table:
            dup.add(n)
        table[n]=v
    ts=[m.us for m in bus]
    posts=[m for m in bus if m.task==POST and m.pc==0x2e8352]
    rows=[]
    retained={}
    for i,src in enumerate(posts):
        prev=posts[i-1].us if i else 0
        stop=posts[i+1].us if i+1<len(posts) else 1<<62
        before=bus[bisect_left(ts,prev):bisect_left(ts,src.us)]
        window=bus[bisect_left(ts,src.us):bisect_left(ts,stop)]
        post=[m for m in window if m.task==POST]
        dst=unique(post,0x2ee298)
        dma=src.value-0x800000000
        row={'post_us':src.us,'dma':hex(dma),'state':'unproven'}
        rows.append(row)
        if not dst or dma not in DMAS:
            retained.clear()
            continue
        slot=dst.addr-0x85c
        row['slot']=hex(slot)
        post=[m for m in post if m.us<=dst.us]
        status=unique(post,0x775de8,STATUS)
        flag=unique(post,0x2e8452)
        take=unique(post,0x2e8476)
        if not status or not flag or slot not in SLOTS or flag.value&8:
            retained.pop(slot,None)
            continue
        row['status']=status.value&65535
        ae=[m for m in window if m.task==AE and m.us>=dst.us]
        pick=unique(ae,0x82d426)
        phase=unique(ae,0x5f51ec,0x1f10a58)
        vals={m.pc:m.value for m in ae if m.pc in DECISION}
        if phase:
            row['phase']=f'{phase.value:08x}'
        gate=[m for m in ae if m.pc in GATES and m.addr==0x1f0a83b and m.rw=='R']
        tags=[m for m in ae if m.pc in TAGS]
        writes_to_gate=[m for m in ae if m.addr==0x1f0a83b and m.rw=='W']
        row['gate']=[[hex(m.pc),hex(m.addr),m.value] for m in ae if m.pc in GATES]
        row['tags']=[[hex(m.pc),hex(m.addr),m.value] for m in tags+writes_to_gate]
        if writes_to_gate:
            row['effective_gate']=writes_to_gate[-1].value
        if gate and writes_to_gate and writes_to_gate[-1].us<=gate[0].us:
            row['gate_match']=all(m.value==writes_to_gate[-1].value for m in gate)
            row['gate_state']=gate[0].value
        if [m.pc for m in tags]==list(TAGS) and writes_to_gate:
            old,new=tags[2:4]
            w=writes_to_gate[0]
            tag_bits=unique(post,0x2ee290,slot+0x84c)
            if tag_bits and not tags[0].value:
                row['slot_bits']=hex(tag_bits.value)
                row['slot_tag_match']=bool(tag_bits.rw=='W' and tag_bits.size==4 and
                    (tag_bits.value>>8)&255==new.value and (tag_bits.value>>16)&255==tags[1].value)
            row['tag_change_match']=bool(old.addr==0x1f0b150 and new.us<=w.us and
                w.pc==(0x85917a if old.value!=new.value else 0x859174) and
                w.value==int(old.value!=new.value))
        row['decision']={hex(k):v for k,v in vals.items()}
        if not pick or pick.value!=slot:
            retained.pop(slot,None)
            continue
        row['pick_us']=pick.us
        num=unique(ae,0x32b87e,slot+CENTER)
        packed=unique(ae,0x32b87a,slot+CENTER+4)
        if not num or not packed or packed.size!=8 or num.size!=2 or min(num.us,packed.us)<pick.us:
            retained.pop(slot,None)
            continue
        center=(num.value,packed.value&0xffffffff,packed.value>>32)
        row['center']=center
        cells=[m for m in post if m.pc in (0x5f51ec,0x5f51f4)]
        if row['status']==0 and not cells and not take:
            old=retained.get(slot)
            if old and old[1]==center:
                row.update(state='retained',old_frame=old[0])
        else:
            retained.pop(slot,None)
            if row['status']!=4096 or not take or take.value!=slot:
                continue
            if [(m.rw,m.addr,m.size,m.value) for m in cells]!=[
                    ('R',dma+CENTER+4*k,4,y) for k,y in enumerate(center)]:
                continue
            cmd=[m for m in before if m.task==HS and m.addr==0xf359000c]
            if [(m.pc,m.value,m.rw) for m in cmd]!=[(0x776d24,2,'W'),(0x776d30,4,'W')]:
                continue
            if live:
                header=[(m.addr,4*m.value) for m in before if m.task==HS and m.pc==0x775e90
                        and m.rw=='W' and m.us<=cmd[0].us]
                if header!=[(0xf3591098,dma-0x100),(0xf359109c,dma)]:
                    continue
            fresh=[n for n,d in writes.items() if cmd[0].us<=int(d['us'])<src.us
                   and int(d['dma'],16)==dma]
            if len(fresh)!=1:
                continue
            n=fresh[0]
            d=writes[n]
            end=done.get(n)
            q=adc.get(n)
            if (n in dup or not q or not q['valid'] or not q['staged_ok'] or not end or
                end['done']!='1' or int(end['status'],16)&65535!=4096):
                continue
            if latched:
                if not q['host_us']<=matched.get(n,-1)<=cmd[0].us:
                    continue
                row['captured_us']=matched[n]
            elif not prev<=q['host_us']<=cmd[0].us<=cmd[1].us<=int(d['us']):
                continue
            grid=physical(scene,q)
            cnt,total=grid[49]
            if center!=(cnt,total,total//cnt) or not hw_check(d,grid):
                continue
            row.update(state='fresh',frame=n,adc_us=q['host_us'],tx=int(q['tx']),
                       staged=int(q['staged']),lux_q12=q['lux_q12'],q16=q['q16'],
                       cmd_us=[m.us for m in cmd],dma_us=int(d['us']))
            retained[slot]=(n,center)
        crop=unique(ae,0x86d418,0x1f0f75c)
        row['crop']=crop.value if crop else None
        if crop:
            row['crop_us']=crop.us
        row['crop_equal']=bool(crop and crop.rw=='W' and crop.us>=max(num.us,packed.us)
                               and crop.value==center[2]>>1)
        decision=[unique(ae,p) for p in DECISION]
        first=decision[:4]
        row['measured']=bool(row['crop_equal'] and all(first) and
            [m.us for m in first]==sorted(m.us for m in first) and
            crop.us<=first[0].us and vals[0x86d51e]==vals[0x859b94])
        if row['measured']:
            row['measured_us']=first[0].us
            row['published_us']=first[3].us
        row['published']=bool(row['measured'] and all(decision) and
            [m.us for m in decision]==sorted(m.us for m in decision) and
            crop.us<=decision[0].us and vals[0x86d51e]==vals[0x859b94]==
            vals[0x8552b4]==vals[0x855416] and vals[0x8555ce]==vals[0x30e398])
        if row['published']:
            row['decision_us']=decision[-1].us
    summary=dict(source='meter_live' if live else 'legacy_projection',events=len(bus),
                 latched=latched,posts=len(posts),captures=len(captured),writes=len(writes),
                 valid_adc=sum(bool(q and q['valid'] and q['staged_ok']) for q in adc.values()),
                 gate_observed=sum('gate_match' in r for r in rows),
                 gate_match=sum(bool(r.get('gate_match')) for r in rows),
                 slot_tag_observed=sum('slot_tag_match' in r for r in rows),
                 slot_tag_match=sum(bool(r.get('slot_tag_match')) for r in rows),
                 tag_observed=sum('tag_change_match' in r for r in rows),
                 tag_match=sum(bool(r.get('tag_change_match')) for r in rows))
    summary.update(Counter(r['state'] for r in rows))
    for kind in ('fresh','retained'):
        q=[r for r in rows if r['state']==kind]
        summary[kind+'_crop']=sum(bool(r.get('crop_equal')) for r in q)
        summary[kind+'_measured']=sum(bool(r.get('measured')) for r in q)
        summary[kind+'_published']=sum(bool(r.get('published')) for r in q)
    return dict(summary=summary,rows=rows)


def review(n, *, cp_projection=None):
    run,=ROOT.glob(f'{n}-*')
    info=json.loads((run/'result.json').read_bytes())
    if info['image']!=SHA or not re.fullmatch('[0-9a-f]{64}',info['target']):
        raise ValueError('Unknown scene or CP')
    raw=(PEER/'v9c'/'stimuli'/(info['target']+'.u12')).read_bytes()
    if sha(raw)!=info['target']:
        raise ValueError('Stimulus hash mismatch')
    scene=np.frombuffer(raw,'<u2').reshape(904,1728)
    if cp_projection is not None:
        cp,cp_hash=cp_projection
    else:
        cp=(run/'cp.tsv').read_bytes()
        cp_hash=sha(cp)
    log=(run/'exceptions.log').read_bytes()
    live,bus=parse_cp(cp)
    result=trace(log.decode(errors='replace'),bus,live,scene,n)
    result.update(run=run.name,hashes={'cp.tsv':cp_hash,'exceptions.log':sha(log),
                 'target':sha(raw),'image':SHA,'observer':info.get('observer')},
                 limits='Center only. Does not prove all 99 CP reads, 63 weights, AP use or gain calibration.')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('runs',type=int,nargs='+')
    p.add_argument('--write',action='store_true')
    args=p.parse_args()
    verify_abi()
    for n in args.runs:
        result=review(n)
        print(result['run'],json.dumps(result['summary']))
        if args.write:
            (OUT/f'meter-live-{n}.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
