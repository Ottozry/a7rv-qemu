"""Offline single-boot VDF GetYuvReadStart and PINMEM audit for 4.00.

The producer UID is shared. Preserve task, origin, sender, time and BB packet
address separately. Only pair a sampled sender to a BB receipt when there is
exactly one observed preceding candidate since the previous receipt. The
1f7504 list is a prefix ending at YcStateInfo if present. Never infer a
missing record from the last captured picture or an OSD notification.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack_from
import sys

from audit import PEER, lines, load_run
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'pair'/'offline'))
import traffic

CP_SHA = '3269bf62426339791fcfbe8529698cd4accbe6c3d2ea61cd7c368a90ab7ee7c8'
DEVICES = {'19d7aa4':'panel','19d79f4':'evf','19d7a4c':'hdmi'}
ORIGINS = {'19d9bfc':'CAM_VD_SEQUENCE', '19d9a9c':'CAM_VD_DRIVE'}
NAMES = {
    '0': ('ImageSizeInfo', 0xcd3e14, 0x65ee48, 0x2000),
    '1': ('YcStateInfo', 0xcd4028, 0x65fa56, 0x2201),
    '2': ('ImageOutTimInfo', 0xcd3ddc, 0x65ed14, 0x2102),
    '4': ('FaceInfo', 0xcd3ca8, 0x65e578, 0x2104),
    '5': ('CameraInfo', 0xcd3be4, 0x65e1ca, 0x2105),
    '6': ('MovieQualityInfo', 0xcd3e84, 0x65f1da, 0x2106),
    '12': ('FocusInfo', 0xcd3cc4, 0x65e60e, 0x2112),
}
MARKS = set('4c00d8 4c0164 4c0168 4ae6ea 4ae73e 4b3ad4 4b3fe0 13da18 13da36 '
            '4c1e8c 4c26f4 4c27b2 45769c 1f6f9c 1f745c 1f74f2 1f751c 1f71bc '
            '6a7e6e 6aa7bc 69ca90 69cb20 6a3980 6b5f4a 69cb9a'.split())


def check_types():
    rom = next(PEER.parents[2].glob('*_A7R5_4.00/fs/nflasha8/cpapp-b.bin')).read_bytes()
    if sha256(rom).hexdigest() != CP_SHA:
        raise ValueError('requires original CP image 4.00')
    def read(a, fmt='<I'):
        return unpack_from(fmt, rom, a-0x108000)[0]
    for wire, (name, vt, pc, op) in NAMES.items():
        a = read(read(vt+4)+4)-0x108000
        claimed = rom[a:rom.index(b'\0',a)].decode('ascii')
        if not claimed.endswith('C_DataflowInfra_Entry_'+name) or read(pc,'<H')!=op:
            raise ValueError('unexpected class or constructor for '+wire)
    if not rom.startswith(b'FW: SendFaceFocusData:',0x4c282c-0x108000):
        raise ValueError('unexpected SendFaceFocusData')
    return {k:v[0] for k,v in NAMES.items()}


def verify(folder):
    first, sender, pending, packets, recent = {}, {}, [], [], {}
    events, pins, records, traces, endpoints = [], [], [], [], []
    lane, optional, updates = [], [], []
    for line in lines(folder/'blocks.tsv'):
        v = line.split()
        if len(v)==4 and v[3] in MARKS:
            first.setdefault(v[3], dict(ms=int(v[0]),tcb=v[2]))
    for line in lines(folder/'cp.tsv'):
        v = line.split()
        if len(v)==6 and v[3]=='block' and v[4] in first:
            first[v[4]]['total']=int(v[5])
        if len(v)<9 or v[3] not in ('edge_W','edge_R','pig_R','pig_W','vdf','yuv'):
            continue
        ms, cpu, tcb, what, pc, va, val = v[:7]
        us = int(v[7])
        if ((what.startswith('edge_') and v[8]=='1') or (what=='vdf' and pc in {
            '69cb3a','69cb42','6b5f46','6b5f50','6a7e8c','6aa7f6'})):
            dest = optional if what=='vdf' else events
            dest.append(dict(us=us,pc=pc,tcb=tcb,va=va,val=val))
        if (what.startswith('edge_') and va=='192b300' and tcb=='19d9bfc' and
                pc in ('afddd8','13da3a','4c0156','4c2182')):
            lane.append(dict(us=us,pc=pc,val=val))
        if tcb in ORIGINS and what in ('pig_R','pig_W'):
            if pc=='661760':
                sender[tcb]=val
            elif pc=='66176e' and val=='9284074a':
                pending.append(dict(us=us,tcb=tcb,task=ORIGINS[tcb],
                                    sender=sender.get(tcb),target=val))
            elif pc=='13dace' and va=='165db90':
                pins.append(dict(us=us,addr=val))
        if tcb=='19d7264' and pc=='677b38' and what=='pig_W':
            row = dict(bb_us=us,packet=val)
            if len(pending)==1 and pending[0]['us']<=us:
                row['sender_candidate']=pending[0]
            pending.clear()
            packets.append(row)
            recent[val]=row
        if tcb=='19d7afc':
            if pc=='1f7006' and what=='yuv':
                records.append(dict(id=val,us=us,prefix=[],prefix_until_type2=[]))
            if not records:
                continue
            rec = records[-1]
            if pc=='1f74d0' and what=='pig_R' and 'packet' not in rec:
                ptr=f'{int(va,16)-0x10:x}'
                rec['packet']=ptr
                old = recent.get(ptr)
                if old and old['bb_us']<=us:
                    rec['bb_us']=old['bb_us']
            if pc=='1f7504' and what=='pig_R':
                rec['prefix'].append(val)
            if pc=='1f74d4' and what=='pig_R':
                rec['prefix_until_type2'].append(val)
            if pc in ('1f7462','1f74f6','1f7520') and what=='pig_W':
                rec[{'1f7462':'type0','1f74f6':'type2','1f7520':'type1'}[pc]]=val
        if tcb in DEVICES and pc=='6a8618' and what=='yuv':
            traces.append(dict(us=us,device=DEVICES[tcb],addr=val))
        if tcb in DEVICES and pc=='6aa458' and what=='yuv':
            updates.append(dict(us=us,device=DEVICES[tcb],addr=val))
        if tcb=='19d799c' and pc=='1f9062' and what=='pig_R':
            endpoints.append(dict(us=us,dest=val))
    # An incomplete prefix can result from the global sampled logger reaching
    # its cap. Preserve it explicitly rather than classifying it as empty.
    # Some builds have both probes on one instruction. Keep a single
    # source for each PC, not one request per logger invocation.
    edge_pcs = {x['pc'] for x in events}
    events.extend(x for x in optional if x['pc'] not in edge_pcs)
    events.sort(key=lambda e:e['us'])
    summary = Counter(','.join(r['prefix']) if r['prefix'] else 'unsampled' for r in records)
    meta = json.loads((folder/'result.json').read_text(encoding='utf8'))
    reqs=read_starts(events,lane,traces,updates)
    if reqs:
        correlate(folder,reqs)
    return dict(run=folder.name,cp_sha256=CP_SHA,classes=check_types(),first=first,
        sources={k:sha256((folder/k).read_bytes()).hexdigest() for k in
                 ('cp.tsv','blocks.tsv','result.json','osal.tsv','ap-bus.tsv','cp-bus.tsv')},
        build={k:meta.get(k) for k in ('executable','observer','external_exposure','service_emulator')},
        events=events,outputs=pins,packets=packets,records=records,summary=dict(summary),
        yc_reads=traces,endpoints=endpoints,lane=lane,
        requests=reqs)


def read_starts(events, lane, traces, updates=()):
    """Bound each original command by the next. Never infer an ACK from an arm."""
    starts = [e['us'] for e in events if e['pc']=='69cb3a' and e['val']=='f03b2001']
    rows=[]
    for begin,end in zip(starts,starts[1:]+[1<<63]):
        block=[e for e in events if begin<=e['us']<end]
        observed={}
        for tcb,name in DEVICES.items():
            def after(pc,val,lo,addr=None):
                return next((e for e in block if e['tcb']==tcb and e['pc']==pc and
                             e['val']==val and lo<=e['us'] and (not addr or addr==e['va'])),None)
            arm=after('6b5f50','1',begin)
            rd=arm and after('6b5f46','1',arm['us'],arm['va'])
            clear=rd and after('6b5f50','0',rd['us'],rd['va'])
            emit=clear and (after('6aa7f6','9059000e',clear['us']) or
                            after('6a7e8c','9059000e',clear['us']))
            update=rd and next((x for x in reversed(updates) if x['device']==name
                                and arm['us']<=x['us']<=rd['us']),None)
            observed[name]=dict(armed_at=arm and arm['us'],checked_at=rd and rd['us'],
                cleared_at=clear and clear['us'],address=arm and arm['va'],
                update_before_check=update,notification=emit and emit['us'],
                last_yc_before=next((e for e in reversed(traces)
                                     if e['device']==name and e['us']<begin),None),
                first_yc_after=next((e for e in traces
                                     if e['device']==name and begin<=e['us']<end),None))
        status=[e for e in lane if e['pc']=='4c0156' and begin<=e['us']<end]
        rows.append(dict(command_us=begin,devices=observed,
            last_check_before=next((e for e in reversed(lane)
                                   if e['pc']=='4c0156' and e['us']<begin),None),
            sequence_checks=dict(Counter(e['val'] for e in status)),
            reply_branch_us=[e['us'] for e in block if e['pc']=='69cba6']))
    return rows


def correlate(folder, reqs):
    """One bounded cross-board transaction per request, if observed."""
    msgs,_=traffic.decode(folder)
    q=[m for m in msgs if m['side']=='ap' and m['dst']==0x92840747 and
       m['n']==8 and m['data'].startswith('0d204101') and
       m['rc']==0 and m['ret']>=m['read']>=m['t']]
    events=[v for s in lines(folder/'osal.tsv') if len(v:=s.split())>=11 and
            v[2]=='free' and v[6:8]==['92840747','1141200d'] and v[10]=='1']
    start=0
    for req in reqs:
        current=[m for m in q if start<=m['read']<=req['command_us']]
        start=req['command_us']+1
        if len(current)!=1:
            continue
        a=current[0]
        end=next((m['t'] for m in q if m['src']==a['src'] and m['t']>a['t']),1<<63)
        rpc=req['rpc']=dict(ap_queue=f"{a['src']:08x}",ap_seq=a['seq'],
                            ap_send=a['t'],cp_read=a['read'],return_us=a['ret'])
        replies=[m for m in msgs if m['side']=='cp' and m['src']==a['dst'] and
                 m['dst']==a['src'] and m['ptr']!=a['ptr'] and
                 m['n']==12 and m['data'].startswith('0d204111') and m['rc']==0 and
                 end>m['ret']>=m['read']>=m['t']>=start]
        if len(replies)!=1:
            continue
        b=replies[0]
        rpc.update(cp_seq=b['seq'],cp_send=b['t'],ap_read=b['read'],reply_return=b['ret'])
        free=[v for v in events if b['read']<=int(v[0])<end and v[3]==rpc['ap_queue']]
        if len(free)==1:
            rpc.update(ap_free=int(free[0][0]),caller=free[0][9])


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--json',action='store_true')
    p.add_argument('groups',nargs='+')
    args=p.parse_args()
    for group in args.groups:
        doc=verify(load_run(group))
        if args.json:
            print(json.dumps(doc,sort_keys=True,separators=(',',':')))
            continue
        print(doc['run'],'writepin',len(doc['outputs']),'prefix samples',doc['summary'])
        for e in doc['events']:
            if e['pc'] in ('6b5f50','69cb3a','69cba6','6aa7c0','6a7e72'):
                print('  request/flag',e)
        for name in DEVICES.values():
            rows=[r for r in doc['yc_reads'] if r['device']==name]
            if rows: print('  latest sampled YC',rows[-1])
        print('  reply branches',sorted(set(doc['first']) & {'6a7e6e','6aa7bc'}))
        for req in doc['requests']:
            print('  after',req['command_us'],'sequence checks',req['sequence_checks'],
                  'cleared',[k for k,v in req['devices'].items() if v['cleared_at']],
                  'reply branch',req['reply_branch_us'])


if __name__=='__main__':
    main()
