"""Audit stock 4.00 CPIR -> GPE0 -> VFXMIX A -> VPH i5 -> LCD words.

Reads CPIR and archived traces only. Compares opaque samples directly in an
existing RGB888 receipt. No replay, composition, drawing or guest execution.
Queued commands alone and sampled hashes are deliberately weaker evidence.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import re
from struct import unpack_from

from audit import PEER, lines, load_run

BASE = 0x09179000
CPIR_SHA = '3b1ecf5bd0ee8359eb9c592a2802967b8f3427b89e1715fb286c82cb8071b098'
BUF = 0x3d2a1000
SIZE = 640*480*2
FIELDS = re.compile(r'(\w+)=([-a-fA-F0-9x,]+)')
FULL = re.compile(r'0b12e000,([a-f0-9]{8}),decaface,0b13e000,01df027f,decaface')
# Index meanings established by comparing the original CPIR alpha masks.
# Slot 57 is the original "1/" bitmap. Digits 0..9 are CPIR 68..77
# or 110..119. The fourth digit at x=141 distinguishes 2500 from 250.
TV_X = (57, 87, 105, 123, 141, 159, 177)


def denominator(ids):
    if len(ids)<2 or ids[0] not in (210,209):
        return None
    base=68 if ids[0]==210 else 110
    if ids[1]==base or any(not base<=i<base+10 for i in ids[1:]):
        return None
    digits=''.join(str(i-base) for i in ids[1:])
    return '1/'+digits+(' highlighted' if ids[0]==209 else '')


def stock():
    path = next(PEER.parents[2].glob('*_A7R5_4.00/fs/nflasha8/cpImg.dat'))
    data = path.read_bytes()
    if sha256(data).hexdigest() != CPIR_SHA:
        raise ValueError('unexpected CPIR version')
    head = unpack_from('<4s6I', data)
    if head != (b'CPIR', 1, len(data), 28, 20, 668, 20):
        raise ValueError('unexpected CPIR table')
    offset = (28+668*20+31) & -32
    index = {}
    for i in range(668):
        length, w, h, fmt = unpack_from('<IHHI', data, 28+i*20)
        if not length or offset + length > len(data):
            raise ValueError('bad CPIR entry')
        index[BASE+offset] = (i, w, h, length, fmt)
        offset += length
    if offset != len(data) or min(index) != 0x917c460 or BASE+offset != 0x9321980:
        raise ValueError('bad CPIR range')
    return data, index


def point_check(data, tile, rgb):
    """Compare only fully opaque source pixels. Use measured 640x480 mode."""
    x, y, width, height, pitch, src = (tile[k] for k in ('x','y','w','h','pitch','src'))
    # Check every mapped panel coordinate, including repeated taps.
    xx = [(j, (2*j+1)*640//2048-x) for j in range(1024) if
          x <= (2*j+1)*640//2048 < x+width]
    verified = different = 0
    for j in range(682):
        sy = (2*j+1)*480//1364-y
        if not 0 <= sy < height:
            continue
        for col, sx in xx:
            word, = unpack_from('<H', data, src-BASE+(sy*pitch+sx)*2)
            if word & 15 != 15:
                continue
            k = (1024*j+col)*3
            verified += 1
            if any(rgb[k+c] != ((word >> (12-c*4)) & 15)*17 for c in range(3)):
                different += 1
    return verified, different


def label(tiles):
    slots = {t['x']:t for t in tiles}
    def ids(xs):
        return tuple(slots[x]['id'] for x in xs if x in slots)
    tv = ids(TV_X)
    if (tuple(x for x in TV_X if x in slots)!=TV_X[:len(tv)] or
            any(slots[x]['y']!=438 for x in TV_X if x in slots)):
        tv = ()
    return dict(tv=denominator(tv), tv_ids=tv, av_ids=ids((199, 217, 229)),
                iso_ids=ids((441, 494)))


def capture(entry, index):
    src, dst = int(entry['src'], 16), int(entry['dst'], 16)
    if src not in index or entry['op'] != '3':
        return None
    i, w, h, length, fmt = index[src]
    pitch, out_pitch = map(int, entry['pitch'].split(','))
    slot, offset = divmod(dst-BUF, SIZE)
    y, x = divmod(offset//2, 640)
    if (entry['rc'] != '0' or fmt != 0 or length != 2*pitch*h or
            entry['area'] != f'{w}x{h}' or pitch < w or out_pitch != 640 or
            entry['mode'] != '1' or entry['fac'] != '5040501' or not 0 <= slot < 6 or
            offset % 2 or x+w>640 or y+h>480):
        return None
    return dict(id=i, x=x, y=y, w=w, h=h, pitch=pitch, src=src, buffer=BUF+slot*SIZE,
                draw=int(entry['draw']), ns=int(entry['time']))


def param_trace(folder):
    rows, last, writers = [], {}, {}
    for line in lines(folder/'cp.tsv'):
        v = line.split()
        if len(v) != 11 or v[3] != 'view':
            continue
        pc, value = v[4], int(v[6], 16)
        if v[10]=='W':
            # Qualify 62cfde/u32 only, not zero-fill at boot or a broad
            # memcpy that happens to contain the same byte value.
            if pc=='62cfde' and v[9]=='4':
                writers[v[5]] = (value, int(v[7]), v[2])
            else:
                writers.pop(v[5], None)
            continue
        if last.get(pc) == value:
            continue
        last[pc] = value
        e = dict(via='CP_view', us=int(v[7]), tcb=v[2], pc=pc, va=v[5], value=value)
        if pc in ('6212ce','6212e6') and v[5] in writers:
            written, us, tcb = writers[v[5]]
            if written==value and us <= e['us']:
                e['prior_write'] = dict(pc='62cfde', us=us, tcb=tcb)
        rows.append(e)
    for line in lines(folder/'osal.tsv'):
        v = line.split()
        if len(v) < 8:
            continue
        if v[2:4] == ['free','80830450'] and v[6:8] == ['90030001','00000001'] and len(v)>8:
            via, pair = 'AP_free_80830450', v[8]
        elif v[2:5] == ['consume','200e','200e0006']:
            via, pair = 'AP_consume_200e0006', v[6]
        else:
            continue
        rows.append(dict(via=via, us=int(v[0]), packed=pair,
                         numerator=int(pair,16)&65535, denominator=int(pair,16)>>16))
    return sorted(rows, key=lambda row:row['us'])


def verify(folder):
    data, index = stock()
    pending, summary, scans, mix, rows, events = {}, Counter(), {}, None, [], []
    for line in lines(folder/'exceptions.log'):
        if line.startswith('R5CP9 GPE0 list='):
            # The draw logger samples non-CPIR operations. A full-surface
            # clear or AP blit may be logged as a list alone.
            for addr in FULL.findall(line):
                pending.pop(int(addr, 16), None)
            continue
        if not line.startswith(('R5CP9 GPE0 draw=', 'R5CP9 VFXMIX done unit=0 ',
                                'R5CP9 SCAN i=5 ', 'R5CP9 LCD field=')):
            continue
        d = dict(FIELDS.findall(line))
        if 'draw' in d:
            dst = int(d['dst'], 16)
            base = BUF + (dst-BUF)//SIZE*SIZE
            tile = capture(d, index)
            if not tile:
                pending.pop(base, None)
                continue
            batch = pending.get(base, [])
            if not batch or tile['draw'] != batch[-1]['draw']+1 or tile['x'] == 441:
                batch = pending[base] = []
            batch.append(tile)
            summary[str(tile['id'])] += 1
        elif 'a' in d:
            mix = None
            a, b, out = d['hash'].split(',')
            if a != out or b != 'bae41dc5' or d['dst'] != 'fe8f2000':
                continue
            batch = pending.get(int(d['a'], 16), [])
            if batch and all(int(d['time'])>=t['ns'] for t in batch):
                mix = (d, batch[:], out)
                # Evaluate after the complete batch at the mixer. An
                # intermediate digit is not a completed shutter value.
                lab=label(batch)
                if lab['tv'] and (not events or events[-1]['tv']!=lab['tv']):
                    events.append(dict(draw=batch[-1]['draw'], ns=batch[-1]['ns'], **lab))
        elif 'i' in d:
            if (mix and mix[2] == d['hash'] and d['src'] == mix[0]['dst'] and
                    int(d['time'])>=int(mix[0]['time'])):
                scans[d['field']] = (d, mix)
        elif d['field'] in scans:
            s, (m, batch, hv) = scans[d['field']]
            if d['r5'] != hv or s['time'] != d['time'] or s['n'] != d['n'] or d['open']=='0':
                continue
            row = dict(field=int(d['field']), lcd=int(d['n']), host_us=int(d['host_us']),
                       live=int(d['live']), open=int(d['open']), r5=hv, rgb=d['rgb'],
                       mix=int(m['n']), mix_us=int(m['host']), draw=[t['draw'] for t in batch],
                       buffer=m['a'], proof='trace_candidate', **label(batch))
            path = folder/f"lcd-{int(d['n']):06d}.bin"
            if d['saved']=='1' and path.is_file():
                raw = path.read_bytes()
                if len(raw) != 1024*682*3:
                    raise ValueError('wrong LCD extent')
                counts = [point_check(data, t, raw) for t in batch]
                tv_samples = [c for c,t in zip(counts,batch)
                              if row['tv'] and t['x'] in TV_X and t['y']==438]
                row.update(lcd_file=path.name, lcd_sha256=sha256(raw).hexdigest(),
                           opaque_checked=sum(n for n,_ in counts),
                           opaque_different=sum(n for _,n in counts),
                           tv_opaque_checked=sum(n for n,_ in tv_samples),
                           tv_opaque_different=sum(n for _,n in tv_samples))
                row['proof'] = ('opaque_match' if all(n and not diff for n,diff in counts)
                                else 'sample_mismatch')
            rows.append(row)
    return dict(run=folder.name, cpir_sha256=CPIR_SHA, tiles=dict(summary), labels=events,
                sources={k:sha256((folder/k).read_bytes()).hexdigest() for k in
                         ('exceptions.log','cp.tsv','osal.tsv','result.json')},
                fields=rows, parameters=param_trace(folder))


def main():
    ap = ArgumentParser(description=__doc__)
    ap.add_argument('--json', action='store_true')
    ap.add_argument('groups', nargs='+')
    args = ap.parse_args()
    for group in args.groups:
        doc = verify(load_run(group))
        if args.json:
            print(json.dumps(doc, sort_keys=True, separators=(',',':')))
        else:
            print(doc['run'], 'draw changes', [(t['draw'],t['tv']) for t in doc['labels']])
            for f in doc['fields']:
                if f['tv'] and (f['proof']!='trace_candidate' or f['lcd']<=40):
                    print('  n',f['lcd'],'Tv',f['tv'],'A',f['buffer'],'i5',f['r5'],
                          f['proof'],'opaque compared',f.get('opaque_checked'),'differ',f.get('opaque_different'))
            for p in doc['parameters']:
                print(' ',p)


if __name__ == '__main__':
    main()
