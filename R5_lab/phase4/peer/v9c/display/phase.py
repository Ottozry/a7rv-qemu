"""Offline CP 4.00 VPH R4 arm and scanout phase audit.

Captures the bank selected by the guest. A later write to the same bank
does not prove the earlier scan requested that write. Compare only active
DST requests with observed completion. Host microseconds correlate CPU and
device records. Timing differences use only QEMU virtual nanoseconds.
"""
from argparse import ArgumentParser
from bisect import bisect_right
from collections import Counter
from hashlib import sha256
import json
import re

from audit import lines, load_run

REGS = {'f54101b8','f54101bc','f54109a0','f54109a4','f5410188','f541018c',
        'f5410940','f5410944','f5411010','f5411404','f42a7028','f42a702c',
        'f42a7050','f42a7070','f42a7074','f42a01e0','f4850048'}
FIELDS = re.compile(r'(\w+)=([a-zA-Z0-9]+)')


def physical(bank, low):
    if bank>0x3ff or low>=1<<24:
        raise ValueError('invalid bus address')
    addr=(bank<<24)+low
    if 0x3fe000000<=addr<0x3fe500000 or 0x3fe800000<=addr<0x3fed00000:
        addr-=0x300000000
    return f'{addr:x}'


def mode(registers):
    if REGS-set(registers):
        return dict(missing=sorted(REGS-set(registers)))
    def reg(a):
        return int(registers[a]['v'],16)
    period=(reg('f54109a0')&0x3ffffff)+1
    delay=reg('f54101bc')&0x3fffff
    mix=reg('f541018c')&0x3fffff
    width=reg('f42a7028')+1
    lines_per_field=reg('f42a702c')
    stop=(reg('f42a7070')>>16)+1
    ok=(reg('f54101b8')==reg('f5410188')==1 and
        reg('f54109a0')==reg('f5410940')==0x800dbf23 and
        reg('f54109a4')==reg('f5410944')==1 and
        reg('f54101bc')==delay and reg('f541018c')==mix and
        2*period==reg('f5411010')+1 and reg('f5411404')&4 and
        width*lines_per_field==period and reg('f42a7050')==reg('f42a01e0')==
        width+(lines_per_field<<16) and reg('f42a7070')==reg('f42a7074') and
        reg('f4850048')==24 and 0<stop<=lines_per_field)
    return dict(cold_mode=ok,total=[width,lines_per_field],ticks_54mhz=period,
        panel_offset_ns=round(delay*1000/54),mix_offset_ns=round(mix*1000/54),
        # Proposed endpoints, not measurements or a re-render.
        last_active_line_end_ns=round((delay+stop*width)*1000/54),
        second_panel_edge_ns=round((period+delay)*1000/54))


def verify(folder):
    regs, descriptor, arms, dst, compare={}, {}, [], [[],[]], {}
    limits={}
    for s in lines(folder/'cp.tsv'):
        # pair/build.py records every image transaction through 125000,
        # then sparse powers of two. The final full sample is not a
        # sticky descriptor for all further transfers to the same bank.
        if ' image_' in s and s.rstrip().endswith(' 125000'):
            x=s.split()
            if len(x)==9 and x[3] in ('image_W','image_R'):
                limits[x[3]]=int(x[7])
        if not any(k in s for k in (' f541',' f42a',' f4850048 ',' f3c92000 ',
                                     ' f3d92000 ',' block ')):
            continue
        x=s.split()
        if len(x)==6 and x[3]=='block' and x[4] in ('ba2186','ba24c8','532320','532376','532384'):
            compare[x[4]]=int(x[5])
        if len(x)<8:
            continue
        ms,cpu,tcb,op,pc,a,v=x[:7]
        if a in REGS and op in ('W','image_W'):
            regs[a]=dict(ms=int(ms),pc=pc,v=v)
        if op!='image_W':
            continue
        us=int(x[7])
        if us>=limits.get('image_W',1<<63):
            continue
        if a in ('f3c92000','f3d92000') and int(v,16)&1:
            dst[int(a[2]=='d')].append(us)
        if not a.startswith('f42a14') or int(a[-2:],16)>=128:
            continue
        offset=int(a[-2:],16)
        descriptor[offset]=int(v,16)
        if offset==0 and int(v,16)&1:
            needed={0x18,0x20,0x24,0x28,0x2c}
            if needed-set(descriptor):
                continue
            d=descriptor
            arms.append(dict(us=us,pc=pc,tcb=tcb,src=physical(d[24],d[32]),
                         width=d[36],pitch=d[36]+d[40],rows=d[44]+1,ctrl=d[0]))
        elif not offset and pc=='b2a1bc' and arms:
            arms[-1].setdefault('cancel_us',us)
    arm_times=[x['us'] for x in arms]
    scans,writes,blocked=[],{},[]
    latches,faults={},[]
    epoch=None
    for line_no,s in enumerate(lines(folder/'exceptions.log'),1):
        if s.startswith('R5CP9 VPH latch field='):
            v=dict(FIELDS.findall(s))
            field=int(v['field'])
            if field in latches:
                raise ValueError('duplicate VPH latch')
            latches[field]=dict(line=line_no,lanes=int(v['lanes'],16),
                                ns=int(v['time']),delay_ns=int(v['delay']))
        if s.startswith(('R5CP9 VPH canceled ','R5CP9 VPH rollover ')):
            faults.append(dict(line=line_no,message=s.strip()))
        if s.startswith('R5CP9 MTG frame='):
            v=dict(FIELDS.findall(s))
            if v['frame']=='1' and 'f5411010' in regs:
                epoch=int(v['guest_ns'])-round((int(regs['f5411010']['v'],16)+1)*1000/108)
        if s.startswith('R5CP9 SCAN blocked i=4'):
            blocked.append(dict(line=line_no,message=s.strip()))
        if s.startswith('R5CP9 DSTLV frame='):
            v=dict(FIELDS.findall(s))
            addr=hex(int(v['dst'],16)-800*int(v['lane']))[2:]
            us=int(v['host_us'])
            times=dst[int(v['lane'])]
            i=bisect_right(times,us)
            writes.setdefault((int(v['frame']),addr,v['n']),{})[v['lane']]=dict(
                ns=int(v['time']),us=us,arm=times[i-1] if i and
                us<limits.get('image_W',1<<63) else None)
        if s.startswith('R5CP9 SCAN i=4 '):
            v=dict(FIELDS.findall(s))
            us=int(v['host_us'])
            i=bisect_right(arm_times,us)
            covered=us<limits.get('image_W',1<<63)
            a=arms[i-1] if i and covered else {}
            record=dict(line=line_no,field=int(v['field']),ns=int(v['time']),us=us,
                   src=v['src'],hash=v['hash'],arm=a)
            if record['field'] in latches:
                latch=latches[record['field']]
                record['latch']=latch
                record['latch_ok']=bool(latch['lanes']&1 and
                    latch['ns']+latch['delay_ns']==record['ns'])
            record['matches']=(a.get('src')==v['src'] and a.get('pc')=='b2a114'
                and a.get('ctrl')==3 and a.get('cancel_us',1<<63)>us and
                [a.get(k) for k in ('width','pitch','rows')]==
                [int(v[k]) for k in ('bytes','pitch','rows')])
            if not covered:
                record.update(matches=None,descriptor_sampled_out=True)
            if epoch is not None:
                elapsed=record['ns']-epoch
                record['phase_ns']=elapsed-round(record['field']*
                    (int(regs['f5411010']['v'],16)+1)*1000/108)
            scans.append(record)
    streams=[]
    for (frame,addr,n),pair in writes.items():
        if len(pair)!=2:
            continue
        streams.append(dict(frame=frame,addr=addr,n=n,
            arms=[pair[k]['arm'] for k in ('0','1')],
            ns=max(v['ns'] for v in pair.values())))
    for event in scans:
        bank=[p for p in streams if p['addr']==event['src']]
        prior=next((w for w in reversed(bank) if w['ns']<=event['ns']),None)
        after=next((w for w in bank if w['ns']>event['ns']),None)
        if prior:
            event['last_frame']=prior['frame']
            event['age_ns']=event['ns']-prior['ns']
        if after and all(t and t<event['us'] for t in after['arms']):
            event['in_flight']=after
            event['lead_ns']=after['ns']-event['ns']
    lead=[f['lead_ns'] for f in scans if 'lead_ns' in f]
    meta=json.loads((folder/'result.json').read_text(encoding='utf8'))
    ordered=[s for s in scans if 'last_frame' in s]
    ordering=dict(observed=len(ordered),unique=len({s['last_frame'] for s in ordered}),
                  regressions=[b['field'] for a,b in zip(ordered,ordered[1:])
                               if b['last_frame']<a['last_frame']],
                  latched=sum('latch' in s for s in scans),
                  latch_errors=[s['field'] for s in scans if s.get('latch_ok') is False],
                  faults=faults)
    return dict(run=folder.name,executable=meta['executable'],observer=meta['observer'],
          sources={k:sha256((folder/k).read_bytes()).hexdigest() for k in
                   ('cp.tsv','exceptions.log','result.json')},
          registers=regs,mode=mode(regs),blocks=compare,scans=scans,blocked=blocked,ordering=ordering,
          limits_us=limits,
          summary=dict(fields=len(scans),matched=sum(x['matches'] is True for x in scans),
                zero=sum(x['hash']=='182651c5' for x in scans),blocked=len(blocked),
                reads_before_same_bank_completion=len(lead),
                lead_range_ns=[min(lead),max(lead)] if lead else [],
                distinct=len({x['hash'] for x in scans if x['hash']!='182651c5'}),
                addresses=dict(Counter(f['src'] for f in scans))))


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('groups',nargs='+')
    p.add_argument('--json',action='store_true')
    args=p.parse_args()
    for group in args.groups:
        d=verify(load_run(group))
        if args.json:
            print(json.dumps(d,sort_keys=True,separators=(',',':')))
        else:
            print(d['run'],d['summary'])
            print('  timing',d['mode'])
            print('  ordering',d['ordering'])
            print('  affected fields',[x['field'] for x in d['scans'] if 'in_flight' in x])


if __name__=='__main__':
    main()

