"""Offline Sony 4.00 CP TDLLV / RC / DSTLV -> VPH R4 byte evidence.

Run from phase4/peer with python -X utf8 -B v9c/irq/scan_link.py N [--write].
Only inspect archived runs. The pre-DST initial scan, repeated scans and
same-address publications are not distinct observed finished images.
"""
from pathlib import Path
from collections import Counter, defaultdict
from bisect import bisect_left, bisect_right
import argparse
import hashlib
import json
import re
import sys

import numpy as np
from dstlv_trace import PEER, SHA, check_image
from panel_trace import FIELDS
from sensor_input import parse_adc, select_adc

sys.path.insert(0, str(PEER / 'v9c/pair/offline'))
from dst_flow import optical, signature, fields

OUT = PEER / 'proof/v9c/irq'
ROWS = 904
WIDTH = 1568
PITCH = 1600
R4 = 0xf42a1400
CTRL = {0xf3c80200: 0x40803, 0xf3c80300: 0x1803, 0xf3c80380: 0x21803,
        0xf3c91200: 0x1803, 0xf3c91380: 3, 0xf3d91200: 0x1803, 0xf3d91380: 3}
LANES = (0xf3c90000, 0xf3d90000)
TAGS = ('13dace', '6b1068', '6b61ac', '6a23d2', '5268c8')
NAMES = {'13dace':'sync_addr', '6b1068':'pin_addr', '6b61ac':'dev_addr',
         '6a23d2':'yuv_addr', '5268c8':'vph_addr'}
IRQ = ((66, '512248'), (68, '5122f0'))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stamp(data):
    h = 2166136261
    for b in data:
        h = ((h ^ b) * 16777619) & 0xffffffff
    return '%08x' % h


def at_last(events, t):
    i = bisect_right(events, t, key=lambda e: e['us'])
    return events[i-1] if i else None


def window(events, start, end):
    i = bisect_left(events, start, key=lambda e: e['us'])
    j = bisect_left(events, end, key=lambda e: e['us'])
    return events[i:j]


def surface(axi):
    """Decode only the observed live SRAM aliases or full CP-local DDR slots."""
    if axi in (0x3fe1ef000,0x3fe9e9000):
        return axi-0x300000000
    pool,stride=0x3e2bd200,0x2aa000
    if pool<=axi<=0x40000000-PITCH*ROWS and (axi-pool)%stride==0:
        return axi
    return None


def index(folder, *, tap=None, digest=None):
    """Retain file line and host microseconds. Stop at first logged abort."""
    events = defaultdict(list)
    active = {}
    configs = defaultdict(dict)
    fault = None
    sample_seq={'image_W':0,'image_R':0}
    with (folder/'cp.tsv').open('rb') as f:
        for line, raw in enumerate(f, 1):
            if digest is not None:
                digest.update(raw)
            if fault:
                continue
            if tap is not None:
                tap(raw)
            text=raw.decode('ascii')
            row = text.split()
            if len(row) < 7:
                continue
            ms, cpu, tcb, op, pc, addr, val = row[:7]
            if op == 'exception' and addr in ('128190', '12818c'):
                fault = dict(line=line, ms=int(ms), pc=pc, tcb=tcb)
                continue
            if op == 'reference':
                if pc in ('512248','5122f0','4b2168','49f954','49f99a'):
                    events[pc].append(dict(us=int(val), line=line, tcb=tcb))
                continue
            if len(row) < 8 or op not in ('pig_W','image_W','image_R','intack'):
                continue
            a, v, t = int(addr,16), int(val,16), int(row[7])
            ev = dict(line=line, us=t, tcb=tcb)
            if op in sample_seq and len(row)>=9:
                seq=int(row[8])
                if seq!=sample_seq[op]+1:
                    # The long-run sampler records isolated powers of two
                    # after the contiguous interval. Never use fragments
                    # to infer a complete later descriptor.
                    events[op+'_gap'].append(dict(ev,seq=seq))
                    continue
                sample_seq[op]=seq
                events[op+'_through'][:]=[dict(ev,seq=seq)]
            if op == 'intack' and a in (0xf13a200c,0xf13a2010) and v & 1023 in (66,68):
                key = ('iar' if a == 0xf13a200c else 'eoi') + str(v & 1023)
                events[key].append(dict(ev,cpu=int(cpu)))
            if op == 'pig_W':
                if pc in TAGS:
                    events[pc].append(dict(ev,image=v))
                spec = FIELDS.get(int(pc,16))
                if spec:
                    off, name = spec
                    key = (tcb, a-off)
                    if not off:
                        active[key] = dict(ev,record=hex(a))
                    if key in active:
                        rec = active[key]
                        rec[name] = v
                        if all(k in rec for _,k in FIELDS.values()):
                            rec['end_line'] = line
                            events['metadata'].append(active.pop(key))
                if pc=='49f990' and a==0x1918a58 and tcb=='19da0cc':
                    events['rc_counter'].append(dict(ev,remaining=v))
                continue
            if a in (0xf3c91000,0xf3d91000) and pc in ('b29f88','b29fb8','b29fbe'):
                events[a].append(dict(ev,pc=pc,val=v,op=op))
            if op != 'image_W':
                continue
            if a in (0xf3c92000,0xf3d92000) and v & 1:
                events[a].append(dict(ev,pc=pc,val=v))
            port = a & ~127
            if port not in CTRL and port != R4:
                continue
            if pc=='b29e42' and a==port+0x24:
                configs[port] = {}
            configs[port][a-port] = (v,pc,line)
            if a!=port or not v&1:
                continue
            regs = configs[port]
            reg = lambda off: regs.get(off,(None,))[0]
            fifo = port not in (0xf3c91380,0xf3d91380,R4)
            low_pc = 'b29e50' if fifo else 'b29e58'
            ok = all(regs.get(off, (None,None))[1]==src for off,src in
                     ((0x18,'b29e5e'),(0x20,low_pc),(0x24,'b29e42'),
                      (0x28,'b2a074'),(0x2c,'b2a078')))
            geom = dict(bytes=reg(0x24),skip=reg(0x28),last=reg(0x2c))
            # The SRAM alias has a high AXI prefix. The second local DDR
            # pool, used on longer runs, is already a physical address.
            axi = (reg(0x18)<<24)+reg(0x20) if ok else None
            image=axi
            if not fifo and axi is not None:
                offset=800 if port==0xf3d91380 else 0
                base=surface(axi-offset)
                image=None if base is None else base+offset
            events[port].append(dict(ev,pc=pc,ctrl=v,image=image,axi=axi,
                                      programmed=ok,**geom))
    for rows in events.values():
        rows.sort(key=lambda e:e['us'])
    return events, fault


def messages(log):
    dst, scans = [], []
    for line, text in enumerate(log.splitlines(),1):
        if text.startswith('R5CP9 DSTLV frame='):
            dest = dst
        elif text.startswith('R5CP9 SCAN i=4 '):
            dest = scans
        else:
            continue
        row = fields(text)
        dest.append(dict(row,us=int(row['host_us']),line=line))
    return dst, scans

def check_port(ev, ctrl, img, width, skip, tcb):
    return bool(ev and ev['pc']=='b2a114' and ev['programmed'] and ev['image']==img and
                ev['tcb']==tcb and ev['ctrl']==ctrl and ev['bytes']==width and
                ev['skip']==skip and ev['last']==ROWS-1)


def finished(dst, events):
    """Pair records per device invocation. Keep incomplete/missing evidence visible."""
    grouped = defaultdict(list)
    for row in dst:
        grouped[row['n']].append(row)
    result = []
    prev = 0
    for key, rows in grouped.items():
        if len(rows)!=2 or [r['lane'] for r in rows]!=['0','1']:
            raise ValueError('incomplete DSTLV execution n='+key)
        a,b = rows
        first, end = a['us'],b['us']
        addr = int(a['dst'],16)
        if not prev<first<=end or not all(a[k]==b[k] for k in ('time','frame','in')):
            raise ValueError('ambiguous DSTLV timing n='+key)
        ok = int(b['dst'],16)==addr+800
        ok &= [a['slice'],b['slice']]==['0,2680','1320,2600']
        for r, cols in zip(rows,(800,768)):
            ok &= (r['status'],r['mask'],r['pitch'],r['rows'],r['cols'])==(
                '1001','f00f','1600','904',str(cols))
        f = dict(seq=int(key),frame=int(a['frame']),image=addr,us=end,
                 log_lines=[a['line'],b['line']],time_ns=int(a['time']),
                 source=a['in'],sig=[a['sig'],b['sig']],geometry=ok)
        req = {}
        for (port,ctrl),width in zip(CTRL.items(),(3920,2680,2600,2680,800,2600,768)):
            launches = window(events[port],prev,first)
            out = port in (0xf3c91380,0xf3d91380)
            slot = (addr+(800 if width==768 else 0)) if out else 0
            req['%x'%port] = launches[0]['line'] if len(launches)==1 and check_port(
                launches[0],ctrl,slot,width,PITCH-width if out else 0,'19d988c') else None
        fired = []
        for base in LANES:
            launches = window(events[base+0x2000],prev,first)
            row = launches[0] if len(launches)==1 else {}
            fired.append(row.get('us',0))
            req['%x'%(base+0x2000)] = row.get('line') if (row.get('pc')=='b6692c'
                and row.get('tcb')=='19d988c') else None
        f.update(start_us=max(fired), request_lines=req, request=all(req.values()))
        result.append(f)
        prev=end
    points = events[0xf3c80200]
    for f in result:
        start=f['us']
        nxt = next((r for r in points if r['us']>start),None)
        stop=nxt['us'] if nxt else 1<<63
        f['next_tdl_line']=nxt['line'] if nxt else None
        irqs=[]
        for bank,(irq,pc) in zip(LANES,IRQ):
            ack=window(events['iar'+str(irq)],start,stop)
            end=window(events['eoi'+str(irq)],start,stop)
            enter=window(events[pc],start,stop)
            status=window(events[bank+0x1000],start,stop)
            ok=False
            if len(ack)==len(enter)==len(end)==1 and ack[0]['cpu']==end[0]['cpu']:
                lo, mid, hi = (g[0]['line'] for g in (ack,enter,end))
                inside=[q for q in status if mid<q['line']<hi]
                seq=[(q['op'],q['pc'],q['val']) for q in inside]
                expect=[('image_R','b29f88',0x1001),('image_W','b29fb8',15),
                        ('image_R','b29fbe',0x1000),('image_W','b29fb8',0xf000),
                        ('image_R','b29fbe',0)]
                ok=lo<mid<hi and seq in (expect,[expect[0]]+expect)
            irqs.append(dict(irq=irq,w1c_in_isr=ok,
                lines=[[q['line'] for q in z] for z in (ack,enter,status,end)]))
        f['irq']=irqs
        rc = {k:[q for q in window(events[k],start,stop) if q['tcb']=='19da0cc']
              for k in ('4b2168','49f954','rc_counter','49f99a')}
        f['callback_lines']={k:[q['line'] for q in v] for k,v in rc.items()}
        f['rc_done_us']=rc['49f99a'][0]['us'] if len(rc['49f99a'])==1 else None
        cb = sorted((q['line'],k) for k,v in rc.items() for q in v)
        f['rc_complete']=(all(i['w1c_in_isr'] for i in irqs) and
            [q['remaining'] for q in rc['rc_counter']]==[1,0] and
            [k for line,k in cb]==['4b2168','49f954','rc_counter']*2+['49f99a'] and
            min(i['lines'][3][0] for i in irqs)<cb[0][0] and
            max(i['lines'][3][0] for i in irqs)<cb[3][0])
    return result


def publications(events):
    paths = []
    previous = 0
    for arm in events[R4]:
        image=arm['image']
        meta=[q for q in window(events['metadata'],previous,arm['us'])
              if q['image']==image and q['tcb']=='19d9bfc' and
              [q[k] for k in ('width','height','pitch','yc','wordlen')]==[WIDTH,ROWS,PITCH,4,1]]
        item=dict(arm,arm_ok=check_port(arm,3,image,WIDTH,PITCH-WIDTH,'19da17c') and
                  arm.get('axi') is not None and surface(arm['axi']) is not None)
        chain={}
        if len(meta)==1:
            item['record']=meta[0]['record']
            item['handle']=meta[0]['image_handle']
            lo=meta[0]['us']
            for pc,tcb in zip(TAGS,('19d9bfc','19d7afc','19d7aa4','19d7aa4','19da17c')):
                candidates=[q for q in window(events[pc],lo,arm['us'])
                            if q['tcb']==tcb and q['image']==image]
                if not candidates:
                    break
                chain[NAMES[pc]]=candidates[0]['line']
                lo=candidates[0]['us']
        item.update(path=chain,observed_path=len(chain)==len(TAGS))
        paths.append(item)
        previous=arm['us']
    return paths

def matched_files(folder,scans):
    """File 000 holds the last change after 006. Later equal scans do not rewrite it."""
    revs={}
    for s in scans:
        r=int(s['rev'])
        if r in revs:
            if s['hash']!=revs[r]['hash']:
                raise ValueError('inconsistent SCAN revision')
            continue
        if r!=len(revs)+1:
            raise ValueError('missing SCAN change')
        revs[r]=s
    names={int(s['n']):'scan-4-%03d.bin'%(r if r<=6 else 0)
           for r,s in revs.items() if r<=6 or r==len(revs)}
    found={p.name for p in folder.glob('scan-4-*.bin')}
    if found!=set(names.values()):
        raise ValueError('unmatched SCAN files: '+str(found^set(names.values())))
    return names


def correlate(folder,scans,transactions,paths,events,target,adc,group):
    names=matched_files(folder,scans)
    reads=[]
    prior_scan=0
    for s in scans:
        t, image, n, field=s['us'],int(s['src'],16),int(s['n']),int(s['field'])
        q=dict(us=t, line=s['line'], n=n, rev=int(s['rev']), field=field, src=s['src'],
               time_ns=int(s['time']), stamp=s['hash'], file=names.get(n))
        reads.append(q)
        if [int(s[k]) for k in ('bytes','pitch','rows')]!=[WIDTH,PITCH,ROWS]:
            raise ValueError('unknown SCAN geometry')
        arm=at_last(paths,t-1)
        if arm is not None and arm['image']==image and arm['us']>prior_scan:
            q['arm_line']=arm['line']
            q['arm_ok']=arm['arm_ok']
            q['observed_path']=arm['observed_path']
        # The device consumes the one-shot R4 enable. A later unsampled
        # request may use the same image but cannot reuse this arm.
        prior_scan=t
        next_arm=next((z for z in paths if z['us']>t),None)
        next_start=next((z for z in events[0xf3c80200] if z['us']>t),None)
        q['next_r4_line']=next_arm['line'] if next_arm and next_arm['arm_ok'] else None
        q['next_tdl_line']=next_start['line'] if next_start and next_start['pc']=='b2a114' else None
        prior=at_last([d for d in transactions if d['image']==image],t-1)
        if prior:
            q['frame']=prior['frame']
            q['dma_age_us']=t-prior['us']
            q['device_age_ns']=q['time_ns']-prior['time_ns']
        if not q['file']:
            q['result']='scan_not_retained'
            continue
        raw=(folder/q['file']).read_bytes()
        q['sha256']=sha(raw)
        if len(raw)!=WIDTH*ROWS or stamp(raw)!=s['hash']:
            raise ValueError('raw length or SCAN stamp mismatch: '+q['file'])
        q['nonzero_bytes']=int(np.count_nonzero(np.frombuffer(raw,'u1')))
        if not prior:
            q['result']='no_prior_completed_same_bank'
            continue
        if q['device_age_ns']<=0:
            q['result']='clock_order_unresolved'
            continue
        if group>=163 or adc:
            reading=select_adc(adc,group,prior['frame'],prior['us'])
            q['adc']=reading
            if target is None or not reading or not reading['valid'] or not reading.get('staged_ok'):
                q['result']='no_verified_sensor_gate'
                continue
            fifo,view=optical(prior['frame'],target,reading)
        else:
            fifo,view=optical(prior['frame'],target)
        sample=np.frombuffer(raw,'u1').reshape(ROWS,WIDTH)
        q['input_matches']=prior['source']==signature(fifo.tobytes())
        q['lanes']=[]
        for i,(lo,hi) in enumerate(((0,800),(800,WIDTH))):
            got=sample[:,lo:hi]
            expected=view[:,lo:hi]
            hits=int(np.count_nonzero(got==expected))
            sig=signature(got.tobytes())
            q['lanes'].append(dict(bytes=got.size, matching_bytes=hits,
                dst_sig=prior['sig'][i],scan_sig=sig,ok=sig==prior['sig'][i] and hits==got.size))
        q['paired_bytes']=bool(q['input_matches'] and prior['geometry'] and
                               all(lane['ok'] for lane in q['lanes']))
        if q.get('arm_ok'):
            q['arm_us']=arm['us']
            q['armed_before_completion']=arm['us']<prior['us']<t
        # Keep the historical strict chain separate from byte equality.
        # Pre-armed VPH may consume the whole image, but the address then
        # cannot have been published as a result of this DST completion.
        valid=(q['paired_bytes'] and prior['request'] and q.get('arm_ok',False) and
               prior['us']<arm['us']<t)
        q['result']='verified_read' if valid else 'partial_or_mismatch'
        q['sequence']=bool(valid and prior['rc_complete'] and prior['rc_done_us']<arm['us']
                           and q.get('observed_path') and q['next_r4_line'] and q['next_tdl_line'])
    return reads


def audit(n, *, tap=None):
    folder,=list((PEER/'v9c/runs').glob('%d-*'%n))
    info=json.loads((folder/'result.json').read_bytes())
    hashes={p:sha((folder/p).read_bytes()) for p in ('result.json','exceptions.log')}
    target=None
    digest=info.get('target')
    if digest:
        if not re.fullmatch('[0-9a-f]{64}',digest):
            raise ValueError('invalid source id')
        data=(folder.parents[1]/'stimuli'/(digest+'.u12')).read_bytes()
        if sha(data)!=digest:
            raise ValueError('source digest')
        target=np.frombuffer(data,'<u2').reshape(ROWS,1728)
    cp_hasher=hashlib.sha256()
    events,fault=index(folder,tap=tap,digest=cp_hasher)
    hashes['cp.tsv']=cp_hasher.hexdigest()
    log=(folder/'exceptions.log').read_text(errors='replace')
    dst,scans=messages(log)
    transactions=finished(dst,events)
    paths=publications(events)
    reads=correlate(folder,scans,transactions,paths,events,target,parse_adc(log),n)
    valid=[r for r in reads if r['result']=='verified_read']
    seq=[r for r in valid if r['sequence']]
    summary=dict(dual_dst=len(transactions),
        contiguous={k:events[k+'_through'] for k in ('image_R','image_W')},
        sparse_only={k:len(events[k+'_gap']) for k in ('image_R','image_W')},
        paired_irq_w1c=sum(
        all(q['w1c_in_isr'] for q in f['irq']) for f in transactions),
        observed_rc_sequences=sum(q['rc_complete'] for q in transactions),
        r4_arms=len(paths), observed_address_paths=sum(a['observed_path'] for a in paths),
        logged_scans=len(reads), files=sum(bool(r['file']) for r in reads),
        paired_bytes=[r['frame'] for r in reads if r.get('paired_bytes')],
        armed_before_completion=[r['frame'] for r in reads if r.get('armed_before_completion')],
        verified_frames=[r['frame'] for r in valid],distinct_images=len({r['sha256'] for r in valid}),
        with_path_and_subsequent_requests=[r['frame'] for r in seq])
    return dict(run=folder.name,inputs=hashes,target=digest,CP_image=SHA,
                executable=info.get('executable'),first_abort=fault,summary=summary,
                dst=transactions,arms=paths,scans=reads)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('number',type=int,nargs='+')
    parser.add_argument('--write',action='store_true')
    args=parser.parse_args()
    check_image()
    for n in args.number:
        report=audit(n)
        if args.write:
            (OUT/('scan-%d.json'%n)).write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',
                                               encoding='utf-8')
        print(report['run'],json.dumps(report['summary'],separators=(',',':')))


if __name__=='__main__':
    main()
