"""Offline IDT grid evidence for CP 4.00, traces 157 onward.

python -X utf8 -B v9c/irq/idt_trace.py 157 159 160 --write

No guest execution or memory writes. Match on the host monotonic clock,
separate device data, CP copy and AE use. Do not infer missing rows.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
from collections import Counter, namedtuple
from pathlib import Path
import numpy as np

from dstlv_trace import PEER, SHA, IMAGE
from sensor_input import parse_adc, select_adc, readings
ROOT = PEER/'v9c'/'runs'
OUT = PEER/'proof'/'v9c'/'irq'
HS, POST, AE = 0x19d9784, 0x19d9b4c, 0x19d82e4
IDT, STATUS = 0xf3590000, 0xf35910b8
M = namedtuple('M', 'us task rw pc addr value size')
PIG = re.compile(r'PIG (start|end) level=2 frame=(\d+).*?host_us=(\d+)')
U = struct.Struct('<I').unpack_from


def sha(b):
    return hashlib.sha256(b).hexdigest()


def verify_abi():
    b = IMAGE.read_bytes()
    if sha(b) != SHA:
        raise ValueError('Expected stock CP 4.00')
    regs = {
        0xd3066c + 2*4: IDT+0x1098, 0xd3066c + 3*4: IDT+0x109c,
        0xd3055c + 5*4: STATUS, 0xd3066c + 10*4: IDT+0x155c,
        0xd3055c + 19*4: IDT+0x1578,
    }
    for a, v in regs.items():
        if U(b, a-0x108000)[0] != v:
            raise ValueError('Unexpected CP address table at %#x' % a)
    image = (IMAGE.parent.parent/'nflasha3'/'sabin'/'idt_cam.bin').read_bytes()
    if sha(image) != 'a418791bdaabde26582ff1ce3e3d2c68beb9282ba7da91d1ec14be73cd3d485b':
        raise ValueError('IDT image mismatch')
    index = U(image, 0x1c)[0]
    progs = {}
    for n, alt in ((12,0), (54,0x4c0)):
        off = U(image, index + 4*n)[0]
        addrs = [U(image, off+k)[0] for k in (0x5f4,0x620,0x644,0xd84+4*(n==54))]
        if addrs != [v+alt for v in (0x50098,0x5009c,0x500b8,0x500b8)]:
            raise ValueError('Unrecognized IDT table entry')
        progs[str(n)] = dict(offset=hex(off),scratch=[hex(v) for v in addrs])
    return dict(cp_sha256=sha(b),idt_sha256=sha(image),programs=progs)


def snapshot(path):
    b = path.read_bytes()
    if len(b) < 0x5a4:
        raise ValueError('truncated IDT capture')
    addr = int(path.stem[4:],16)
    start = addr + 0x100
    a, base, spare, u, v = struct.unpack_from('<5I', b)
    x, y = list(b[20:32]), list(b[32:42])
    windows = list(struct.iter_unpack('4B', b[0x2e:0x5e]))
    grid = b[0x100:0x5a4]
    rows = list(struct.iter_unpack('<HHII',grid))
    return dict(sha256=sha(b),addr=hex(addr),dma=hex(start),input_base=hex(base*4),
                tag=a,control=[hex(u),hex(v)],x=x,y=y,other_windows=windows,
                supported=a==1 and not spare and base*4==start-0x6000 and
                u==0x4390 and v==0x2d08 and x==list(range(12)) and y==list(range(10)),
                grid_samples=sum(t[0] for t in rows),grid_sum=sum(t[2] for t in rows),
                secondary_nonzero=sum(bool(t[3]) for t in rows),grid_sha256=sha(grid))


def parse(text):
    bus, headers, geometry = [], [], {}
    for line in text.splitlines():
        if ' edge_' in line or ' drive_W ' in line:
            v = line.split()
            if v[3]=='drive_W':
                if v[5] != 'f359000c':
                    continue
                size = 4
            elif len(v) == 11 and (v[8] in ('6','8','10','12') or v[4] in ('30e454','30e41a')):
                size = 1<<int(v[9])
            else:
                continue
            bus.append(M(int(v[7]), int(v[2],16), v[3][-1],
                         *(int(j,16) for j in v[4:7]),size))
        elif ' W ' in line and (' f359' in line or ' f3c3a0' in line):
            v = line.split()
            if v[5] in ('f3c3a018','f3c3a01c','f3c3a0cc','f3c3a0d0'):
                geometry[v[5]]=v[6]
            if v[4]=='775e90' and v[5]=='f359109c':
                headers.append(dict(ms=int(v[0]),word=v[6],dma=hex(4*int(v[6],16))))
    return sorted(bus, key=lambda m:m.us), headers, geometry


def physical(scene, adc):
    """Independent integral via NumPy reduceat on the readout, not AE data."""
    x = np.arange(12)*1568//11
    y = np.arange(10)*904//9
    c = readings(scene,adc)
    sums = np.add.reduceat(np.add.reduceat(c,y[:-1],axis=0,dtype=np.uint64),
                           x[:-1],axis=1) * 32
    counts = np.outer(np.diff(y),np.diff(x))
    return list(zip(counts.ravel().tolist(), sums.ravel().tolist()))


def fingerprint(cells):
    return sha(b''.join(struct.pack('<HI',n,s) for n,s in cells))


def segment(events, pc, addr, step, n):
    hits = [e for e in events if e.pc == pc]
    if [e.addr for e in hits] != list(range(addr, addr+n*step, step)):
        return []
    return [e.value for e in hits]


def smooth(a):
    # CP 86d79a..86d956. A missing neighbor contributes the center.
    out = []
    for j in range(7):
        for i in range(9):
            center = a[9*j+i]
            d = sum(a[9*y+x]-center
                    for y in range(max(j-1,0),min(j+2,7))
                    for x in range(max(i-1,0),min(i+2,9)))
            out.append((16*center+d)>>4)
    return out


def ae_check(evs, slot, expected, weights):
    out = {'slot':hex(slot)}
    if not evs or evs[0].value != slot:
        return out
    out['read_us'] = evs[0].us
    counts = segment(evs,0x32b87e,slot,12,99)
    pairs = segment(evs,0x32b87a,slot+4,12,99)
    cells = [(n,v & 0xffffffff) for n,v in zip(counts,pairs)]
    out['cells'] = len(cells)
    if cells:
        secondary = [p>>32 for p in pairs]
        out.update(samples=sum(counts),total=sum(s for _,s in cells),
                   secondary_nonzero=sum(v != 0 for v in secondary),
                   secondary_sha256=sha(struct.pack('<99I',*secondary)),
                   count_sum_sha256=fingerprint(cells))
        if expected:
            out['exact_cells'] = sum(i==j for i,j in zip(cells,expected))
            out['expected_sha256'] = fingerprint(expected)
            out['secondary_exact_cells'] = sum(w==s//n for (n,s),w in zip(expected,secondary))
    written = segment(evs,0x86d418,0x1f0f6e0,4,63)
    duplicate = segment(evs,0x86d41c,0x1f0f7dc,4,63)
    read = segment(evs,0x86d582,0x1f0f7dc,4,63)
    if written:
        out['cam_grid'] = {'n':len(written),'nonzero':sum(bool(v) for v in written),
                           'sha256':sha(struct.pack('<63I',*written)),
                           'both_initial_copies':written==duplicate,
                           'smoothed_read':smooth(written)==read,
                           'postprocess_sha256':sha(struct.pack('<63I',*read)) if read else None}
        if read:
            # 32a9a4 and 86cfd8..86d05c: center-weighted mean of the
            # second, smoothed copy. Independent only, no guest feedback.
            y = sum(v*w for v,w in zip(read,weights))//sum(weights)
            out['cam_grid']['weighted_mean'] = y
            out['cam_grid']['weight_check'] = any(e.pc==0x86d4c8 and e.value==y for e in evs)
        if cells:
            # 32bb2c..32bc34 can blend edge cells. Test the interior separately.
            passed, positive = 0, 0
            for j in range(1,6):
                for i in range(1,8):
                    value = secondary[11*(j+1)+i+1]>>1
                    if written[9*j+i] == value:
                        passed += 1
                        positive += int(value>0)
            out['cam_grid'].update(interior_equal_of_35=passed,
                                   interior_equal_nonzero_of_35=positive)
    for e in evs:
        if e.pc in (0x86d51e,0x86d4c2,0x86d4c8,0x859b94,0x30b09e,0x30e454,
                    0x86d602,0x86d6e8,0x8552b4,0x8552bc,0x855416,0x85541a,0x85542c,
                    0x855438,0x85543c,0x855446,0x85552c,0x8555c4,0x8555c8,0x8555ce,0x31e4cc,
                    0x30e41a,0x30e398,
                    0x30e3a6,0x30e3b6,0x30b064,0x30b07c):
            out[hex(e.pc)] = hex(e.value)
            out.setdefault('decision_events',[]).append(
                [e.us,hex(e.pc),e.rw,hex(e.addr),hex(e.value)])
    return out


def copied(post, dma):
    raw, covered = bytearray(0x4a4), bytearray(0x4a4)
    for e in post:
        if 0x5f51bc<=e.pc<0x5f5500 and e.rw=='R' and dma<=e.addr<dma+len(raw):
            i = e.addr-dma
            if e.size>8 or i+e.size>len(raw):
                continue
            b = e.value.to_bytes(e.size,'little')
            for k,t in enumerate(b,i):
                if covered[k] and raw[k]!=t:
                    return dict(conflicting_reads=True)
                covered[k], raw[k] = 1, t
    out = dict(bytes_read=sum(covered))
    if all(covered):
        cells = [(n,s) for n,_,s,_ in struct.iter_unpack('<HHII',raw)]
        secondary = [a[3] for a in struct.iter_unpack('<HHII',raw)]
        out.update(count_sum_sha256=fingerprint(cells),raw_sha256=sha(raw),
                   secondary_sha256=sha(struct.pack('<99I',*secondary)),
                   samples=sum(n for n,s in cells),total=sum(s for n,s in cells))
    return out


def hw_check(d, expected):
    if not d or not expected:
        return False
    total, hash32 = 0, 0
    for _,s in expected:
        total += s
        hash32 = (hash32*33+s)&0xffffffff
    return (int(d['n']) == sum(v[0] for v in expected) and
            int(d['total']) == total and int(d['hash'],16) == hash32)


def capture_index(text):
    """Prove one completed integration was consumed by the next IDT GO.

    Use log order for cmd=4 -> DMA -> done in one synchronous device callback.
    The plugin may observe the MMIO store after that callback returns.
    Missing, repeated or superseded data must never resurrect a prior latch.
    """
    captured, matching, dups = {}, {}, set()
    pending = armed = writing = None
    for line in text.splitlines():
        if 'R5CP9 IDT ' not in line and 'R5CP9 GRID ' not in line:
            continue
        v = dict(re.findall(r'(\w+)=([^ ]+)',line))
        if 'IDT captured ' in line:
            n = int(v['frame'])
            if n in captured:
                dups.add(n)
            captured[n] = int(v['host_us'])
            pending, armed, writing = n, None, None
        elif 'IDT superseded ' in line or v.get('cmd')=='1':
            pending = armed = writing = None
        elif v.get('cmd')=='4':
            armed = writing = None
            if pending is not None and v['ok']=='1' and v['active']=='1':
                armed = (pending,4*int(v['cfg'].split(',')[6],16))
                pending = None
        elif 'dma' in v:
            n = int(v['frame'])
            if armed==(n,int(v['dma'],16)) and captured[n]<=int(v['us']):
                writing = n
            else:
                writing = None
            pending = armed = None
        elif 'done' in v:
            n = int(v['frame'])
            if writing==n and v['done']=='1' and (int(v['status'],16)&65535)==4096:
                if n in matching:
                    dups.add(n)
                matching[n] = captured[n]
            writing = armed = None
    return captured, {n:u for n,u in matching.items() if n not in dups}


def latched_pair(cmds, measurements, matched, times, prev, end, dma):
    """Bind a completed image to exactly one subsequent CP request."""
    pair = [m for m in cmds if prev<m.us<end]
    if [(m.pc,m.value) for m in pair]!=[(0x776d24,2),(0x776d30,4)]:
        return []
    result = []
    for n,d in measurements.items():
        u = int(d['us'])
        if n not in matched or int(d['dma'],16)!=dma or not pair[0].us<=u<end:
            continue
        if matched[n]>pair[0].us:
            continue
        t = times.get(n)
        if t and (not {'start','end'}<=t.keys() or not t['start']<=matched[n]<=t['end']):
            continue
        result.append((n,t,pair))
    return result


def review(run, *, cp_projection=None):
    result = json.loads((run/'result.json').read_bytes())
    scene = None
    target = result.get('target')
    if target and re.fullmatch('[a-f0-9]{64}',target):
        path = PEER/'v9c'/'stimuli'/(target+'.u12')
        if path.exists():
            data = path.read_bytes()
            if sha(data)==target and len(data)==2*904*1728:
                scene = np.frombuffer(data,'<u2').reshape(904,1728)
    log=(run/'exceptions.log').read_bytes()
    if cp_projection is not None:
        cp,cp_hash=cp_projection
    else:
        cp=(run/'cp.tsv').read_bytes()
        cp_hash=sha(cp)
    if result.get('image') != SHA:
        raise ValueError('CP image mismatch')
    bus, headers, geometry = parse(cp.decode())
    times, measurements, done, dups = {}, {}, {}, set()
    group = int(run.name.split('-',1)[0])
    logtext = log.decode(errors='replace')
    response = parse_adc(logtext)
    captured, matched = capture_index(logtext)
    latched = group>=165 or bool(captured)
    for line in logtext.splitlines():
        m = PIG.search(line)
        if m:
            label, frame, us = m.groups()
            times.setdefault(int(frame),{})[label]=int(us)
        if ' GRID ' in line:
            d = dict(re.findall(r'(\w+)=([^ ]+)',line))
            if 'dma' in d:
                n = int(d['frame'])
                if n in measurements:
                    dups.add(n)
                measurements[n] = d
            if 'done' in d:
                done[int(d['frame'])] = d
    cmds = [e for e in bus if e.task==HS and e.addr==IDT+12 and e.rw=='W']
    src = [e for e in bus if e.task==POST and e.pc==0x2e8352]
    picks = [e for e in bus if e.task==AE and e.pc==0x82d426]
    rows = []
    start = 0xf3bcc9 - 0x108000
    weights = IMAGE.read_bytes()[start:start+63]
    for i, e in enumerate(src):
        limit = src[i+1].us if i+1<len(src) else 1<<62
        prev = src[i-1].us if i else 0
        post = [m for m in bus if e.us<=m.us<limit and m.task==POST]
        dst = next((m for m in post if m.pc==0x2ee298),None)
        if dst:
            # The next POST can poll +10b8 before its own 2e8352.
            # No access after this slot's flag commit belongs to this copy.
            post = [m for m in post if m.us<=dst.us]
        flag = next((m for m in post if m.pc==0x2e8452),None)
        status = next((m for m in post if m.pc==0x775de8 and m.addr==STATUS
                       and flag and m.us<=flag.us),None)
        take = next((m for m in post if m.pc==0x2e8476),None)
        dma = e.value - 0x800000000
        row = dict(post_us=e.us,axi=hex(e.value),dma=hex(dma),src_va=hex(e.addr),
                   status=hex(status.value) if status else None,
                   flags=hex(flag.value) if flag else None,
                   copy_dst=hex(take.value) if take else None,
                   source_copy=copied(post,dma))
        rows.append(row)
        candidates = [(n,t) for n,t in times.items() if 'start' in t and 'end' in t
                      and prev<t['end']<e.us]
        paired = []
        for n,t in candidates:
            pair = [m for m in cmds if t['start']<=m.us<=t['end']]
            if [(m.pc,m.value) for m in pair] == [(0x776d24,2),(0x776d30,4)]:
                paired.append((n,t,pair))
        expected = None
        # Later in a run PIG start/end messages can be downsampled.
        # Real ADC and GRID writes still bound an independent interval.
        # Do not fill holes in incomplete or contradictory PIG records.
        if latched:
            paired = latched_pair(cmds,measurements,matched,times,prev,e.us,dma)
        elif not candidates and group>=163:
            for n,d in measurements.items():
                u = int(d['us'])
                if n in times or not prev<u<e.us or int(d['dma'],16)!=dma:
                    continue
                a = select_adc(response,group,n,u)
                if not a or a['host_us']<prev:
                    continue
                pair=[m for m in cmds if a['host_us']<=m.us<=u]
                if [(m.pc,m.value) for m in pair]==[(0x776d24,2),(0x776d30,4)]:
                    paired.append((n,None,pair))
        if len(paired)==1:
            n,t,pair = paired[0]
            if latched:
                row['captured_us'] = matched[n]
            adc = select_adc(response,group,n,t['start'] if t else
                             matched[n] if latched else pair[0].us)
            row['adc'] = adc
            if scene is not None and adc:
                expected = physical(scene,adc)
            d, end = measurements.get(n),done.get(n)
            row.update(frame=n,pig=t,cmd_us=[m.us for m in pair],dma_log=d,
                       optical_total_and_hash=hw_check(d,expected))
            row['paired_device_completion'] = bool(
                d and end and n not in dups and int(d['dma'],16)==dma and
                ((latched and n in matched and pair[0].us<=int(d['us'])<e.us) or
                 (not latched and pair[-1].us<=int(d['us'])<e.us and
                  (t is None or int(d['us'])<=t['end']))) and end['done']=='1' and
                int(end['status'],16)&65535==4096 and status and
                status.value&65535==4096 and flag and not flag.value&8)
        if not dst:
            continue
        slot = dst.addr - 0x85c
        row.update(slot=hex(slot),slot_us=dst.us,slot_flags=hex(dst.value))
        first = next((j for j,p in enumerate(picks) if dst.us<=p.us<limit),None)
        if first is None:
            continue
        stop = picks[first+1].us if first+1<len(picks) else 1<<62
        evs = [m for m in bus if m.task==AE and picks[first].us<=m.us<stop]
        ae = ae_check(evs, slot, expected, weights)
        row['ae'] = ae
        row['cpu_copy_equal'] = bool(take and take.value==slot and
            row['source_copy'].get('bytes_read')==0x4a4 and ae.get('cells')==99 and
            row['source_copy']['count_sum_sha256']==ae['count_sum_sha256'] and
            row['source_copy']['secondary_sha256']==ae['secondary_sha256'])
        row['confirmed_grid_read'] = bool(row['cpu_copy_equal'] and
            row.get('paired_device_completion') and ae.get('exact_cells')==99 and
            row.get('optical_total_and_hash') and row.get('adc') and row['adc']['valid']
            and (row['adc'].get('legacy') or row['adc'].get('staged_ok')))
        row['confirmed_secondary_read'] = bool(row['confirmed_grid_read'] and
            ae.get('secondary_exact_cells')==99)
        crop = ae.get('cam_grid',{})
        row['confirmed_mean_to_crop'] = bool(row['confirmed_secondary_read'] and
            crop.get('both_initial_copies') and crop.get('smoothed_read') and
            crop.get('weight_check') and crop.get('interior_equal_of_35')==35 and
            crop.get('nonzero',0)>0)
        row['published'] = bool(row['confirmed_mean_to_crop'] and
            '0x86d51e' in ae and ae['0x86d51e']==ae.get('0x859b94'))
        # Only count the path with observed upstream and downstream values.
        if row['published'] and all(k in ae for k in (
                '0x86d602','0x86d6e8','0x8552b4','0x855416','0x8552bc',
                '0x85541a','0x855438','0x85543c','0x855446','0x85552c','0x8555c8')):
            y = crop['weighted_mean']
            a = int(ae['0x8552bc'],16)
            b = int(ae['0x85541a'],16)
            row['decision_read'] = (int(ae['0x86d602'],16)==y and
                ae['0x86d6e8']==ae['0x859b94']==ae['0x8552b4']==ae['0x855416'] and
                ae['0x8552bc']==ae['0x855438'] and ae['0x85541a']==ae['0x85543c'] and
                ae['0x855446']==ae['0x85552c']==ae['0x8555c8'] and
                int(ae['0x855446'],16)==(a+b)&0xffff)
        if row.get('decision_read') and all(k in ae for k in (
                '0x8555c4','0x8555ce','0x30e398','0x30e3a6','0x30e3b6',
                '0x30e41a','0x30e454')):
            events = {pc:addr for _,pc,_,addr,_ in ae['decision_events']}
            measured = int(ae['0x8555c8'],16)
            offset = int(ae['0x8555c4'],16)
            current_172 = int(ae['0x30e398'],16)
            lo, hi = int(ae['0x30e3a6'],16), int(ae['0x30e3b6'],16)
            delta = current_172 - max(lo,min(current_172,hi))
            row['decision_bounds'] = dict(source=current_172,lower=lo,upper=hi,delta=delta,
                 observed=int(ae['0x30e454'],16),src_addr=events['0x30e398'])
            row['verified_delta'] = (
                events['0x8555ce']==events['0x30e398']=='0x1f0bc7a' and
                current_172==(measured-offset)&0xffff and ae['0x8555ce']==ae['0x30e398'] and
                lo<=hi and int(ae['0x30e41a'],16)==(delta&0xffff) and
                ae['0x30e41a']==ae['0x30e454'])
    summary = dict(pig_frames=len(times),device_writes=len(measurements),
                   idt_latch=latched, captures=len(captured), consumed_captures=len(matched),
                   adc_records=len(response),
                   staged_ok=sum(bool(r and r['valid'] and r['staged_ok']) for r in response.values()),
                   adc_missing=sum('adc' in q and q['adc'] is None for q in rows),
                   adc_invalid=sum(bool(q.get('adc')) and not q['adc']['valid'] for q in rows),
                   post_slots=len(rows),commands=len(cmds),
                   paired=sum(bool(row.get('paired_device_completion')) for row in rows),
                   explicit_pig_reads=sum(bool(r.get('pig') and r.get('confirmed_grid_read')) for r in rows),
                   adc_only_reads=sum(bool(not r.get('pig') and r.get('confirmed_grid_read')) for r in rows),
                   full_grid_copy=sum(bool(row.get('cpu_copy_equal')) for row in rows),
                   exact_grid_reads=sum(bool(row.get('confirmed_grid_read')) for row in rows),
                   different_confirmed_grids=len({row['ae']['count_sum_sha256'] for row in rows
                                                  if row.get('confirmed_grid_read')}),
                   exact_secondary_reads=sum(bool(r.get('confirmed_secondary_read')) for r in rows),
                   smoothed_reads_63=sum(bool(r.get('ae',{}).get('cam_grid',{}).get('smoothed_read')) for r in rows),
                   weighted_mean_matches=sum(bool(r.get('ae',{}).get('cam_grid',{}).get('weight_check')) for r in rows),
                   verified_published_frames=[r['frame'] for r in rows if r.get('published')],
                   verified_decision_reads=[r['frame'] for r in rows if r.get('decision_read')],
                   verified_bound_delta=[r['frame'] for r in rows if r.get('verified_delta')],
                   positive_63_reads=sum(r.get('ae',{}).get('cam_grid',{}).get('nonzero',0)>0 for r in rows),
                   mean_to_verified_crop=sum(bool(r.get('confirmed_mean_to_crop')) for r in rows),
                   frames_with_pig_end=[n for n,t in times.items() if 'end' in t],
                   ae_86d51e=sorted({r['ae']['0x86d51e'] for r in rows if '0x86d51e' in r.get('ae',{})}))
    return dict(run=run.name,summary=summary,sha256={'cp.tsv':cp_hash,'exceptions.log':sha(log)},
                inputs={k:result.get(k) for k in ('image','executable','observer','target',
                    'external_exposure','service_emulator','source_archive')},geometry=geometry,
                snapshots=[snapshot(p) for p in sorted(run.glob('idt-*.bin'))],
                sampled_109c_writes=headers,rows=rows,
                limitations=['The chip statistics are an uncalibrated optical approximation.',
                    'No inference about final AE command, AP consumption, application or IRQ delivery.',
                    'Counts with omitted rows are lower bounds. A final snapshot is not a per-frame trace.'])


def main():
    p = argparse.ArgumentParser()
    p.add_argument('run',type=int,nargs='+')
    p.add_argument('--write',action='store_true')
    args = p.parse_args()
    abi = verify_abi()
    for n in args.run:
        (run,) = tuple(ROOT.glob(f'{n}-*'))
        v=review(run)
        v['abi']=abi
        print(run.name,json.dumps(v['summary']))
        if args.write:
            (OUT/f'idt-{n}.json').write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')


if __name__ == '__main__':
    main()
