"""Offline CP4 YDET passive trace. Run from phase4/peer.

python -X utf8 -B v9c/irq/ydet_trace.py 154 155 [--write]

Match on the shared host monotonic clock. Do not treat an unlogged load,
a valid slot, a copied header or the sum of zero bins as a light reading.
"""
from __future__ import annotations
import argparse
from collections import Counter, namedtuple
from bisect import bisect_left
import hashlib
import json
import re
import struct

from dstlv_trace import PEER, SHA, check_image

ROOT = PEER / 'v9c' / 'runs'
OUT = PEER / 'proof' / 'v9c' / 'irq'
CONTROL = (0x800,0x808,0x810,0x814,0x818,0x81c,0x820,0x824,0x828,0x830,0x838,0x83c)
ROI = (0x848,0x84c,0x850,0x854)
REG = 0xf3c3a000
SMP = 0x19d9834
HS = 0x19d9784
AE = 0x19d82e4
VD = 0x19d9a9c
RING = (0x18d25dc,0x18d2724)
AE_RING = (0x1f3769c,0x1f37f98)
READER = {0x19d833c:'CAM_FACE_SYNC',0x19d8cdc:'CAM_SR'}
M = namedtuple('M','us task rw pc va val size')
P = re.compile(r'PIG (start|end) level=2 frame=(\d+) .*? n=(\d+) .*?host_us=(\d+)')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def log_events(text):
    rows, geometry = [], set()
    for line in text.splitlines():
        if ' meter_' not in line and ' f3c3a0' not in line:
            continue
        f = line.split()
        if len(f) == 10 and f[3] in ('meter_R','meter_W'):
            rows.append(M(int(f[7]),int(f[2],16),f[3][-1],
                          *(int(v,16) for v in f[4:7]),1<<int(f[8])))
        elif len(f) >= 9 and f[3]=='W' and f[5] in ('f3c3a018','f3c3a01c','f3c3a0d0'):
            geometry.add((f[5],f[6],f[4]))
    return sorted(rows,key=lambda e:e.us),sorted(geometry)


def vector(evs, start, size, task, rw):
    """Check actual 4-byte accesses. Missing records stay missing."""
    groups = [e for e in evs if e.task==task and e.rw==rw and
              e.size==4 and start<=e.va<start+size*4]
    got = [e.va for e in groups]
    full = got==list(range(start,start+size*4,4))
    if not full:
        return {'observed_words':len(got), 'complete':False}, {}
    words = [e.val for e in groups]
    return {'observed_words':size,'complete':True,'sum':sum(words),
            'bins':{str(k):v for k,v in enumerate(words) if v},
            'sha256':digest(struct.pack('<%dI'%size,*words))}, dict(enumerate(words))


def config(rows, before):
    result = {}
    for name,ctrl,task in (('control',CONTROL,VD),('x_w_y_h',ROI,HS)):
        wr = [e for e in rows if e.rw=='W' and e.task==task and e.size==4 and
              e.va-REG in ctrl and e.us<=before][-len(ctrl):]
        if tuple(e.va-REG for e in wr)==ctrl:
            result[name]=[e.val for e in wr]
            result[name+'_last_us']=wr[-1].us
    if 'control' in result and 'x_w_y_h' in result:
        c=result['control']
        _,w,_,h=result['x_w_y_h']
        if c[:9]+c[10:]==[1,0,0,1,0,1,0,8,1,2,0] and c[9]<=7 and w and h and w%(1<<c[9])==0:
            result['single_bank_maxlog_samples']=(w>>c[9])*h
    return result


def matched_slots(evs, regs):
    """Track tagged write/read and available nonzero values independently."""
    meta={}
    for base in RING:
        put=next((e for e in evs if e.task==SMP and e.rw=='W' and e.va==base+0x140),None)
        if not put:
            continue
        get=next((e for e in evs if e.task==HS and e.rw=='R' and e.va==put.va
                  and e.us>=put.us and e.val==put.val),None)
        meta={'addr':hex(base),'raw_tag':hex(put.val),'write_us':put.us,
              'matching_read_us':get.us if get else None}
        for task,rw in ((SMP,'W'),(HS,'R')):
            words={int((e.va-base)/4):e.val for e in evs if e.task==task and e.rw==rw
                   and base<=e.va<base+160 and e.size==4}
            meta[rw+'_words']=len(words)
            if regs:
                meta[rw+'_nonzero_confirmed']=sum(v!=0 and words.get(i)==v for i,v in regs.items())
                meta[rw+'_mismatches']=sum(v!=regs.get(i) for i,v in words.items())
        break
    return meta


def inspect(run):
    raw = {f:(run/f).read_bytes() for f in ('cp.tsv','exceptions.log','result.json')}
    build=json.loads(raw['result.json'])
    if build.get('image')!=SHA:
        raise ValueError('CP image mismatch')
    rows,geometry=log_events(raw['cp.tsv'].decode('utf-8',errors='replace'))
    if not rows:
        raise ValueError('meter_R/W not observed')
    times=[e.us for e in rows]
    phases={}
    for kind,frame,n,t in P.findall(raw['exceptions.log'].decode('utf-8',errors='replace')):
        phases.setdefault((int(n),int(frame)),{})[kind]=int(t)
    reads=[e for e in rows if e.va==REG+0x700 and e.rw=='R' and e.task==SMP]
    windows=[]
    used=set()
    for (n,frame),a in sorted(phases.items()):
        if 'start' not in a or 'end' not in a or a['start']>=a['end']:
            continue
        start,end=a['start'],a['end']
        until=min((q['end'] for q in phases.values() if q.get('end',0)>end),default=times[-1]+1)
        item={'seq':n,'frame':frame,'start_us':start,'end_us':end,**config(rows,start)}
        windows.append(item)
        j=bisect_left(times,end)
        evs=rows[j:bisect_left(times,until)]
        bursts=[e for e in evs if e.va==REG+0x700 and e.rw=='R' and e.task==SMP]
        if len(bursts)!=1:
            item['burst_count']=len(bursts)
            continue
        used.add(bursts[0].us)
        evs=evs[evs.index(bursts[0]):]
        item['read_us']=evs[0].us
        last=next((e.us for e in evs if e.va==REG+0x79c and e.task==SMP and e.rw=='R'),None)
        item['read_end_us']=last
        item['reg'],values=vector(evs,REG+0x700,40,SMP,'R')
        item['slot']=matched_slots(evs,values)
        if item['reg']['complete'] and 'single_bank_maxlog_samples' in item:
            item['expected_total_matches']=item['reg']['sum']==item['single_bank_maxlog_samples']
        slot_read=item['slot'].get('matching_read_us')
        if slot_read is None:
            continue
        gate=next((e for e in evs if e.task==HS and e.rw=='W' and e.pc==0x414692
                   and e.va==0x1f6aac2 and e.us>=slot_read),None)
        if not gate:
            continue
        item['hs_gate']=gate.val
        item['hs_gate_us']=gate.us
        nonempty=next((e for e in evs if e.task==HS and e.rw=='W' and
                       e.pc==0x322780 and e.va==0x172aaa0 and e.us>=gate.us),None)
        if nonempty:
            item['hs_nonempty']=nonempty.val
            item['hs_nonempty_us']=nonempty.us
            consumer=next((e for e in evs if e.task==AE and e.rw=='R' and
                           e.pc==0x869562 and e.va==0x172a7d4 and e.us>=nonempty.us),None)
            if consumer:
                item['ae_flag']=consumer.val
                item['ae_flag_us']=consumer.us
                for pc in (0x86964c,0x869654):
                    e=next((e for e in evs if e.task==AE and e.pc==pc and e.rw=='R'
                            and e.us>=consumer.us),None)
                    if e: item['ae_'+hex(pc)]=e.val
    downstream=Counter()
    for e in rows:
        if e.rw!='R' or e.task not in READER:
            continue
        for base in AE_RING:
            off=e.va-base
            if 0x554<=off<0x5d4 or off in (0x712,0x714):
                lane='remapped_words' if off<0x5d4 else hex(off)
                downstream[(READER[e.task],lane,'nonzero' if e.val else 'zero')]+=1
    counts={'pig_pairs':len(windows),'smp_bursts':len(reads),
            'unlinked_bursts':len(reads)-len(used),
            'complete40':sum(x.get('reg',{}).get('complete',False) for x in windows),
            'hs_gate_seen':sum('hs_gate' in x for x in windows),
            'hs_update_enabled':sum(x.get('hs_gate')==1 for x in windows),
            'hs_nonempty_seen':sum('hs_nonempty' in x for x in windows),
            'hs_nonempty':sum(x.get('hs_nonempty')==1 for x in windows),
            'ae_flag_seen':sum('ae_flag' in x for x in windows),
            'ae_nonempty_flag':sum(x.get('ae_flag')==1 for x in windows),
            'known_expected':sum('expected_total_matches' in x for x in windows),
            'expected_totals':sum(x.get('expected_total_matches',False) for x in windows)}
    return {'run':run.name, 'hashes':{k:digest(v) for k,v in raw.items()},
            'build':{k:build.get(k) for k in ('image','executable','observer',
                                               'external_exposure','service_emulator')},
            'limits':'Observed records only. PIG end to next PIG end, last window to trace end. '
                     'Sampling can miss zero words. AE flag movement alone does not prove exposure control.',
            'active_geometry_log':geometry,'counts':counts,'frames':windows,
            'observed_consumer_reads':{' '.join(k):v for k,v in sorted(downstream.items())}}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs',nargs='+',type=int)
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    check_image()
    for num in args.runs:
        run,=ROOT.glob(f'{num}-*')
        report=inspect(run)
        print(run.name,json.dumps(report['counts']))
        if args.write:
            (OUT/f'ydet-{num}.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
