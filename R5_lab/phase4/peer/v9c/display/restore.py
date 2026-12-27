"""Offline 4.00 single-boot screen / dynamic scene recovery audit.

Reads original logs and retained DSI RGB only. Strict witnesses require
three changing capture requests on each side of the physical MENU exchange.
An unchanged repeated scan can bridge adjacent captures at a lower frame
rate. It never counts as another capture or a substitute for a missing LCD.
No guest execution or screen reconstruction. This is one display test, not
a complete L4 decision. Unknown tap modes or missing witnesses fail closed.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

import numpy as np

from audit import load_run, lines
from scan import fnv, geometry, load_trace
import readstart
import phase
import power_menu
import refresh

V9C = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V9C/'pair'/'offline'))
import dst_flow
import traffic

EMPTY = {'182651c5','00000000'}
SCREEN = ['scr0132_0001 -> rep_menu', 'rep_menu -> scr7001_1003',
          'scr7001_1003 -> rep_shooting', 'rep_shooting -> scr0132_0001']
TAPS = (((np.arange(160,525)*0x15370+32768)>>16)[:,None],
        ((np.arange(186,838)*0x18820+32768)>>16)[None,:])


def key_path(folder):
    pages = [s.split('open screen:',1)[1].strip() for s in lines(folder/'ap.log')
             if 'open screen:' in s]
    actions = [a for s in lines(folder/'actions.tsv') if len(a:=s.split())>=4 and
               a[1] in ('test','switch')]
    indices = [i for i,a in enumerate(actions) if a[2]=='m']
    starts = [int(actions[i][0]) for i in indices]
    power = None
    paths = [k for k in range(len(pages)) if pages[k:k+4]==SCREEN]
    if len(indices)==2 and indices[1]>indices[0]+1:
        # A longer excursion is allowed only with the exact OEM sequence,
        # its physical inputs, and the completed AP layers before each step.
        path=[k for k in range(len(pages)) if pages[k:k+2]==SCREEN[:2]]
        seg=pages[path[0]:path[0]+len(power_menu.ROUTE)] if len(path)==1 else []
        power=power_menu.audit(folder,actions[indices[0]:indices[1]+1],seg)
        paths=path if power['checked'] and not paths else []
    rows = [v for s in lines(folder/'osal.tsv') if len(v:=s.split())>=8 and (
            v[2:4]==['input','1ab'] or v[2:4]==['menu','open'] or
            (v[2:4]==['free','807a0020'] and v[6:8]==['00410025','000001ab']) or
            (v[2]=='ui' and v[4] in ('00000013','0201000f')))]
    msgs,_ = traffic.decode(folder) if starts else ([],{})
    packets = [q for q in msgs if q['side']=='cp' and q['src']==0x00410025 and
            q['dst']==0x807a0020 and q['n']==20 and q['rc']==0 and
            q['ret']>=q['read']>=q['t'] and len(q['data'])>=24 and
            q['data'].startswith('ab01000000000000')]
    down = [q for q in packets if q['data'][16:24]=='01000000']
    out=[]
    # Each down is independently bounded by the next CP down. No use
    # of the next host click as an upper bound: the input is queued.
    for i,q in enumerate(down):
        if i>=len(starts) or q['t']<starts[i]:
            continue
        end = down[i+1]['t'] if i+1<len(down) else 1<<63
        window = [v for v in rows if q['read']<=int(v[0])<end]
        step = dict(click=starts[i],seq=q['seq'],down=q['t'],read=q['read'],ret=q['ret'])
        t = q['read']
        for name,keys in (('free',['free','807a0020']), ('input',['input','1ab','0','1','0']),
                          ('key',['ui','key','00000013','1','0']),
                          ('map',['ui','map','0201000f']),('route',['ui','route','0201000f']),
                          ('handler',['ui','handler','0201000f']),
                          ('result',['ui','result','0201000f'])):
            v=next((v for v in window if v[2:2+len(keys)]==keys and t<=int(v[0])),None)
            if not v:
                break
            t = step[name] = int(v[0])
            if name=='result':
                step.update(consumed=v[7]=='1',context=v[6])
        if step.get('consumed'):
            step['target354']=next((int(v[0]) for v in window
                if v[2:6]==['menu','open','1b70fa0','354'] and
                step['handler']<=int(v[0])<=step['result']),None)
            up=next((a for a in packets if q['t']<a['t']<end and a['data'][16:24]=='00000000'),None)
            if up:
                step['release_seq']=up['seq']
                step['release_key']=next((int(v[0]) for v in window
                    if v[2:7]==['ui','key','00000013','0','1'] and int(v[0])>=up['read']),None)
        out.append(step)
    pair=(len(starts)==len(down)==len(out)==2 and len(paths)==1 and
          bool(out[0].get('target354')) and bool(out[0].get('release_key')) and
          out[1].get('consumed',False) and not out[1].get('target354') and
          out[1].get('context')=='2d6')
    result=dict(clicks=starts,presses=out,menu_pages=paths,tail=pages[-5:],round_trip=pair)
    if power is not None:
        result['power_menu']=power
    return result


def receipts(log):
    lcd,scan={},{}
    on=False
    last_field=0
    for line_no,line in enumerate(log.splitlines(),1):
        if line.startswith('R5CP9 DSI packet='):
            d=dst_flow.fields(line)
            on=d['on']==d['awake']=='1'
        if line.startswith(('R5CP9 SCAN i=','R5CP9 LCD field=')):
            d=dst_flow.fields(line)
            field=int(d['field'])
            if 'i' in d:
                k=(field,d['i'])
                if k in scan:
                    raise ValueError('duplicate VPH field')
                scan[k]=d
                continue
            if not on or field<=last_field or int(d['n'])!=len(lcd)+1:
                raise ValueError('DSI state or LCD order')
            last_field=field
            if not 0<=int(d['open'])<=1024*682:
                raise ValueError('invalid LCD coverage')
            row=dict(n=int(d['n']),field=field,us=int(d['host_us']),ns=int(d['time']),
                     line=line_no,open=int(d['open']),live=int(d['live']),
                     r4=d['r4'],r5=d['r5'],rgb=d['rgb'],saved=int(d['saved']))
            for plane in ('4','5'):
                rec=scan.get((field,plane))
                if not rec:
                    continue
                if (rec['hash']!=d['r'+plane] or int(rec['host_us'])>row['us']
                        or rec['time']!=d['time']):
                    raise ValueError('VPH / DSI timing or value mismatch')
                row['i'+plane]=dict(src=rec['src'],us=int(rec['host_us']),
                                      rev=int(rec['rev']),n=int(rec['n']))
            lcd[row['n']]=row
    return list(lcd.values())


def adc_index(log,required=False):
    """Index actual optical ADC events, not the independent button ADC.

    A sample's settings were staged on a prior readout. Skipped frames
    are legal. Never substitute the same frame's newly programmed gate.
    """
    samples,gates={},{}
    keys='frame tx staged valid lines ns agd q16 lux_q12 pan time host_us'.split()
    for s in log.splitlines():
        if s.startswith('R5CP9 GATE frame='):
            item=dst_flow.fields(s)
            frame=int(item['frame'])
            if frame in gates:
                raise ValueError('duplicate gate')
            gates[frame]=item
        if not s.startswith('R5CP9 ADC frame='):
            continue
        item=dst_flow.fields(s)
        if not all(k in item for k in keys):
            raise ValueError('incomplete ADC observation')
        adc={k:int(item[k]) for k in keys}
        frame=adc['frame']
        if (frame in samples or min(adc.values())<0 or adc['valid']>1 or
                adc['pan']>160 or adc['lux_q12']>16384 or adc['q16']>0xffffffff):
            raise ValueError('ambiguous or invalid ADC observation')
        if adc['valid']:
            if not (0<adc['staged']<frame and adc['tx'] and adc['q16'] and
                    adc['ns'] and adc['lines'] and adc['agd']<4095):
                raise ValueError('invalid integration')
            gate=gates.get(adc['staged'])
            if not gate or gate['ok']!='1' or any(int(gate[k])!=adc[k]
                    for k in ('tx','lines','ns','agd','q16')) or any(
                    int(gate[k])>adc[k] for k in ('time','host_us')):
                raise ValueError('missing or inconsistent staged gate')
        samples[frame]=adc
    if required or gates or samples:
        for s in log.splitlines():
            if not s.startswith('R5CP9 DSTLV frame='):
                continue
            item=dst_flow.fields(s)
            adc=samples.get(int(item['frame']))
            if not adc or any(adc[k]>int(item[k]) for k in ('time','host_us')):
                raise ValueError('DMA without preceding ADC observation')
    return samples


def adc_code(incident,adc):
    """Independent 12-bit check. Only the ADC output saturates."""
    if not adc['valid']:
        return np.zeros_like(incident,dtype=np.uint16)
    energy=(incident.astype(np.uint64)*adc['lux_q12']+2048)>>12
    return np.minimum(4095,(energy*adc['q16']+32768)>>16).astype(np.uint16)


def _fnv32(buf):
    value=2166136261
    for b in buf:
        value=((value^b)*16777619)&0xffffffff
    return value


def long_hash():
    """Use the same recurrence, optionally JIT compiled off the guest."""
    try:
        from numba import njit
    except ImportError:
        return fnv
    compiled=njit(cache=False)(_fnv32)
    def fingerprint(buf):
        return f'{compiled(buf):08x}'
    for test in (b'',bytes(range(256)),b'RGB888'*4097):
        if fingerprint(test)!=fnv(test):
            raise ValueError('FNV self-check')
    return fingerprint


def check_pair(a,b,target,adc=None,hash_bytes=fnv):
    frame=int(a['frame'])
    raw,view=dst_flow.optical(frame,target,adc)
    if adc is not None:
        if frame!=adc['frame']:
            raise ValueError('wrong ADC frame')
        checked=adc_code(target[TAPS[0],TAPS[1]+adc['pan']],adc)>>4
        if not np.array_equal(checked,view[TAPS]):
            raise ValueError('ADC sample conversion disagrees')
    legal=(a['frame']==b['frame'] and a['n']==b['n'] and
           a['lane']=='0' and b['lane']=='1' and
           int(b['dst'],16)==int(a['dst'],16)+800 and
           a['cols']=='800' and b['cols']=='768' and
           a['pitch']==b['pitch']=='1600' and a['rows']==b['rows']=='904' and
           a['in']==b['in']==dst_flow.signature(raw.tobytes()) and
           [a['sig'],b['sig']]==[dst_flow.signature(x.tobytes()) for x in
                                 (view[:,:800],view[:,800:])])
    acked = all(x['armed'] and x['armed']<=int(x['host_us']) and x['w1c']
                and x['ack'] and x['ack'][-1][0]>=int(x['host_us']) for x in (a,b))
    edge = max(x['ack'][-1][0] for x in (a,b)) if acked else None
    out=dict(frame=frame,dst=a['dst'],request=[a['armed'],b['armed']],
                done=[int(a['host_us']),int(b['host_us'])],ack_us=edge,
                rearm=[a['subsequent_arm'],b['subsequent_arm']],
                verified_payload=legal,input=a['in'],signature=[a['sig'],b['sig']],
                i4_hash=hash_bytes(view.tobytes()))
    if adc is not None:
        out['adc']=adc
    return out,view

def scenes(folder, meta, log, lcd, limits=None, full=False):
    id=meta.get('target')
    if not lcd or not id:
        return []
    if not re.fullmatch(r'[0-9a-f]{64}',id):
        raise ValueError('bad optical id')
    raw=(V9C/'stimuli'/(id+'.u12')).read_bytes()
    if sha256(raw).hexdigest()!=id:
        raise ValueError('changed optical target')
    target=np.frombuffer(raw,'<u2').reshape(904,1728)
    if target.max()>4095:
        raise ValueError('out of range optical values')
    ev=(s.split() for s in lines(folder/'cp.tsv') if ' image_' in s or ' reference ' in s)
    group=re.match(r'^(\d+)-',folder.name)
    samples=adc_index(log,required=bool(group and int(group[1])>=163))
    streams=dst_flow.transfer(folder,meta,ev,log)['stream']
    writes,_=load_trace(folder)
    hash_bytes=long_hash() if full else fnv
    limits=limits or {}
    write_end=limits.get('image_W',1<<63)
    ack_end=min(limits.get('image_R',1<<63),write_end)
    j=0
    regs={}
    cache={}
    last_key=None
    for f in lcd:
        if not f['live']:
            continue
        while j<len(writes) and writes[j][0]<=f.get('i4',{}).get('us',f['us']):
            _,addr,val=writes[j]
            regs[addr]=val
            j+=1
        f['mode']=geometry(regs).get('mode_match',False)
        fn=folder/f"lcd-{f['n']:06d}.bin"
        if not f['saved'] and f is lcd[-1]:
            fn=folder/'lcd-000000.bin'
        center=None
        if (f['saved'] or f is lcd[-1]) and fn.is_file():
            blob=fn.read_bytes()
            if len(blob)!=1024*682*3 or hash_bytes(blob)!=f['rgb']:
                raise ValueError(fn.name+' RGB mismatch')
            center=np.frombuffer(blob,np.uint8).reshape(682,1024,3)[160:525,186:838]
            f.update(file=fn.name,sha256=sha256(blob).hexdigest(),
                     center=sha256(center.tobytes()).hexdigest(),
                     center_mean=round(float(center.mean()),6))
        if not full and (center is None or not f['open']):
            continue
        if not f['mode'] or 'i4' not in f or f['r4'] in EMPTY:
            continue
        addr,t=f['i4']['src'],f['i4']['us']
        # Last logged write to each of the two lanes. No look-through of
        # a mismatched, partial or stale pair to a more convenient source.
        pair=[next((z for z in reversed(streams) if int(z['dst'],16)==address and
                    int(z['host_us'])<=t),None) for address in (int(addr,16),int(addr,16)+800)]
        if not all(pair):
            continue
        a,b=pair
        key=(a['n'],b['n'],addr)
        if key!=last_key:
            # Bound memory independently of the length of the run.
            p,view=check_pair(a,b,target,samples.get(int(a['frame'])),hash_bytes)
            if max(p['done'])>=write_end:
                p.update(request=[None,None],rearm=[None,None],descriptor_sampled_out=True)
            if max(p['done'])>=ack_end or (p['ack_us'] or 0)>=ack_end:
                p.update(ack_us=None,ack_sampled_out=True)
            cache[key]=p
            last_key=key
        f['source_frame']=p['frame']
        payload=bool(('adc' not in p or p['adc']['valid']) and p['verified_payload'] and
                     max(p['done'])<=t and p['i4_hash']==f['r4'])
        if full:
            f['scan_match']=payload
        if center is None or not f['open']:
            continue
        diff=int(np.count_nonzero(np.any(center!=view[TAPS][...,None],axis=2)))
        f['center_different']=diff
        f['scene']=bool(payload and p['ack_us'] and p['ack_us']<=t and not diff)
        f['request']=p['request']
        f['rearm']=p['rearm']
        f['input']=p['input']
    return list(cache.values())


def moving(rows, since=0):
    chain=[]
    last=None
    for x in rows:
        if last and (last['field']+2!=x['field'] or last['n']+1!=x['n']):
            chain=[]
        last=x
        # A second identical panel frame may have a sampled-out VPH
        # receipt. Its retained pixels and reported R4 hash still have
        # to match the last full observation. It is never a new witness.
        if (chain and x.get('live') and x.get('mode') and x.get('open')
                and x['r4']==chain[-1]['r4'] and x.get('center')==chain[-1]['center']
                and ('i4' not in x or (x.get('scene') and
                     x['source_frame']==chain[-1]['source_frame']))):
            continue
        if not x.get('scene') or min(x['request'])<=since:
            chain=[]
            continue
        if chain and (x['source_frame']<=chain[-1]['source_frame'] or
                      x['request']!=chain[-1]['rearm']):
            chain=[]
        chain.append(x)
        chain=chain[-3:]
        if all(len({p[k] for p in chain})==3 for k in ('r4','center','input')):
            return [p['n'] for p in chain]
    return []


def verdict(keys,lcd):
    r=dict(button_page_roundtrip=bool(keys['round_trip']),lcd_menu=[],lcd_return=None,
           dynamic_witness=moving(lcd),before=[],after=[],recovered=False)
    if not r['button_page_roundtrip']:
        return r
    first,second=keys['presses']
    t0,t1=first['result'],second['result']
    before=[f for f in lcd if f['us']<first['click']]
    r['before']=moving(before)
    r['lcd_menu']=[f['n'] for f in lcd if t0<=f['us']<t1 and f['live'] and
                    f.get('mode') and 'i5' in f and not f['open'] and 'sha256' in f]
    if not r['lcd_menu']:
        return r
    after=[f for f in lcd if f['us']>=t1]
    r['lcd_return']=next((f['n'] for f in after if f.get('mode') and
                           f['live'] and 'i5' in f and f['open'] and 'sha256' in f),None)
    r['after']=moving(after,since=t1)
    r['after_distinct_r4']=len({f['r4'] for f in after if f['live'] and
                                f['open'] and f['r4'] not in EMPTY})
    r['after_distinct_center']=len({f['center'] for f in after if 'center' in f and f['open']})
    visible=[f for f in after if r['lcd_return'] and f['n']>=r['lcd_return']
             and f['live'] and f['open']]
    r['blank_after']=[f['n'] for f in visible if f['r4'] in EMPTY]
    fresh=[f for f in visible if f.get('scene')]
    r['out_of_order_after']=[y['n'] for x,y in zip(fresh,fresh[1:])
                             if x['source_frame']>y['source_frame']]
    r['recovered']=bool(r['before'] and r['lcd_return'] and r['after'] and
                        r['lcd_return']<=r['after'][0] and
                        not r['blank_after'] and not r['out_of_order_after'])
    return r


def verify(folder,timing=None):
    log=(folder/'exceptions.log').read_text(encoding='utf8',errors='replace')
    meta=json.loads((folder/'result.json').read_text(encoding='utf8'))
    keys=key_path(folder)
    lcd=receipts(log)
    timing=timing if timing is not None else phase.verify(folder)
    full=bool('power_menu' in keys or meta.get('requested_seconds',0)>=600)
    pairs=scenes(folder,meta,log,lcd,timing['limits_us'],full)
    if 'power_menu' in keys:
        power_menu.panel_matches(folder,keys['power_menu'],lcd)
    result=verdict(keys,lcd)
    checks=readstart.verify(folder)
    observed={x['field'] for x in timing['scans'] if x['matches']}
    retained={x['n'] for x in lcd if x['field'] in observed}
    required=set(result['before']+result['after'])
    strict=(meta.get('external_exposure') is False and meta.get('service_emulator') is False)
    output=dict(run=folder.name,build={k:meta.get(k) for k in
             ('observer','executable','harness','target','service_emulator','external_exposure')},
             sources={k:sha256((folder/k).read_bytes()).hexdigest() for k in
                      ('actions.tsv','ap.log','osal.tsv','cp.tsv','blocks.tsv',
                       'ap-bus.tsv','cp-bus.tsv','exceptions.log','result.json')},
             keys=keys,requests=checks['requests'],pairs=pairs,
             sample_box_xyxy=[186,160,838,525],lcd=[f for f in lcd if f['live']],
             result=result,strict_switches=strict,timing=timing['summary'],
             display_witness=bool(strict and result['recovered'] and required<=retained))
    if full:
        output['refresh']=refresh.verify(meta,adc_index(log,required=True),lcd,result,timing,pairs)
    return output


def main():
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('groups',nargs='+')
    ap.add_argument('--json',action='store_true')
    args=ap.parse_args()
    for g in args.groups:
        doc=verify(load_run(g))
        if args.json:
            print(json.dumps(doc,sort_keys=True,separators=(',',':')))
            continue
        print(doc['run'],'display_witness',doc['display_witness'],doc['result'])
        if 'refresh' in doc:
            print('  sustained',doc['refresh']['rolling_span_600'],doc['refresh']['overall'])
            print('  post-menu',doc['refresh']['after_menu'])
        print('  retained scene matches [(LCD, source)]',
            [(x['n'],x['source_frame']) for x in doc['lcd'] if x.get('scene')])
        for r in doc['requests']:
            print('  GetYuvReadStart',r['command_us'],'lane checks',r['sequence_checks'],
                  'reply branches',r['reply_branch_us'])


if __name__=='__main__':
    main()

