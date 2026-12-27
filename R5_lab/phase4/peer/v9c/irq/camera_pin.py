"""Offline checks for 4.00 CAMLV clock, paired RC and PIN metadata.

Run in phase4/peer with python -X utf8 -B v9c/irq/camera_pin.py
--write stores a review under proof/v9c/irq only. No camera or VM access.
"""
import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

from dstlv_trace import PEER, SHA, analyze, check_image, summarize

sys.path.insert(0, str(PEER / 'v9c/pair/offline'))
from traffic import decode

PROOF = PEER / 'proof/v9c/irq'
RUNS = ('130-dst-pair', '131-dst-lv-fg', '132-cdc-prc',
        '133-latched-split', '134-prc-planes')
CONFIG = (0xf49300e4, 0xf49300e8, 0xf49300ec,
          0xf4830040, 0xf4830048, 0xf48300b8, 0xf48300c4, 0xf4830010, 0xf483000c,
          0xf4840040, 0xf48400bc, 0xf4840010, 0xf484000c,
          0xf5410128, 0xf541012c, 0xf5410150, 0xf5410154, 0xf5410878, 0xf54108c8)
INPUT = {0xf4830020: 22, 0xf4840020: 23, 0xf4830028: 25}
FIELDS = {0xaf6748: 0xb2c, 0xaf6754: 0xb30}
TRACE = {0x4ae3d6, 0x4ae3e4, 0x4c6836, 0x4c6840, 0x13daca, 0x13dace, 0x13dad4,
         0x13dad6, 0x4c1eae, 0x45769c, 0x45769e, 0x66176e, 0x65ee9a, 0x65eea4}
RCHV = {0x49f8c2: 'load', 0x4b2168: 'callback', 0x49f954: 'dec', 0x49f99a: 'zero'}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(value, note):
    if not value:
        raise ValueError(note)


def camera(folder):
    transfer = []
    for line, s in enumerate((folder / 'exceptions.log').read_text(errors='replace').splitlines(), 1):
        if not s.startswith('R5CP9 DSTLV frame='):
            continue
        row = dict(re.findall(r'(\w+)=(\S+)', s))
        transfer.append({k: row.get(k) for k in
                        ('frame', 'lane', 'dst', 'cols', 'pitch', 'rows', 'in', 'sig', 'host_us')})
        transfer[-1]['line'] = line
    config = {}
    totals = {}
    captured = {}
    offset = []
    clock = []
    object_rows = []
    access = []
    callbacks = []
    reads = []
    pointers = []
    for i, line in enumerate((folder / 'cp.tsv').read_bytes().splitlines(), 1):
        r = line.split()
        if len(r) < 7:
            continue
        op = r[3].decode()
        if op == 'total':
            if int(r[4], 16) in INPUT:
                totals[r[4].decode()] = int(r[5])
            continue
        if op in ('reference', 'frame'):
            pc = int(r[4], 16)
            if pc in RCHV and len(callbacks) < 36:
                callbacks.append([i, int(r[6]), RCHV[pc], int(r[5])])
            continue
        if len(r) < 8 or not (op in ('W', 'R', 'svc') or op.endswith(('_R', '_W'))):
            continue
        pc, addr, val = (int(x, 16) for x in r[4:7])
        if op == 'W' and addr in CONFIG:
            config[hex(addr)] = [i, hex(pc), hex(val)]
            if addr == 0xf5410154 and (not offset or offset[-1][1] != val):
                offset.append([i, val, (val & 0x3ffffff) / 54])
        if op == 'R' and addr in INPUT and pc == 0x267b32:
            seq = int(r[7])
            captured.setdefault(INPUT[addr], {})[seq] = (i, val)
        if op == 'svc' and pc in FIELDS and r[2] == b'19d9bfc':
            j = addr - FIELDS[pc]
            object_rows.append((i, int(r[7]), j, pc))
        if pc in TRACE and len(access) < 40:
            access.append([i, op, hex(pc), hex(addr), hex(val)])
        if op in ('dst_R', 'pig_R'):
            reads.append((i, int(r[7]), addr, pc, op))
        if op in ('W', 'image_W') and 0xfe000000 <= val < 0xfed00000:
            pointers.append((i, int(r[0]), addr, pc, val))
    for seq, (row, cam) in sorted(captured.get(22, {}).items()):
        dummy = captured.get(25, {}).get(seq)
        if dummy is None:
            continue
        # Equal occurrence numbers are only a diagnostic for runs whose dummy
        # count follows CamV without gaps. Do not use this as IRQ attribution.
        delta = (dummy[1] - cam) & 0xffffffff
        clock.append([seq, row, dummy[0], delta, delta >> 1])
    objects = []
    first_image = next((t for t in transfer if t['host_us']), None)
    for a, b in zip(object_rows, object_rows[1:]):
        if a[3] != 0xaf6748 or b[3] != 0xaf6754 or a[2] != b[2]:
            continue
        if first_image and abs(a[1] - int(first_image['host_us'])) > 2000000:
            continue
        objects.append([a[0], b[0], a[1], hex(a[2]), hex(a[2] + 0x190), hex(a[2] + 0xc58)])
    for t in transfer:
        if not all(t[k] for k in ('dst', 'pitch', 'rows', 'cols')):
            continue
        start, pitch, rows, cols = int(t['dst'], 16), int(t['pitch']), int(t['rows']), int(t['cols'])

        def in_lane(a):
            return start <= a < start + rows * pitch and (a - start) % pitch < cols

        t['read_candidates'] = [[i, us, hex(a), hex(pc), op] for i, us, a, pc, op in reads
                                if in_lane(a) and t['host_us'] and us > int(t['host_us'])][:10]
        # Configuring another device may precede RC completion. Keep candidates
        # from the whole run but exclude both RC destination registers.
        t['mmio_pointer_candidates'] = [[i, ms, hex(addr), hex(pc), hex(v)]
                                       for i, ms, addr, pc, v in pointers
                                       if in_lane(v) and addr not in (0xf3c913a0, 0xf3d913a0)][:10]
    return dict(last_observed_writes=config, capture_reads=totals, offset_ticks_us=offset,
                equal_index_22_25=clock, callback_events=callbacks,
                j_from_paired_svc=objects[-8:], selected_pin_access=access, lanes=transfer)


def review(run):
    folder = PEER / 'v9c/runs' / run
    result = analyze(folder)
    result.update(camera(folder))
    for fn in ('exceptions.log', 'cp-bus.tsv', 'ap-bus.tsv'):
        result['sha256'][fn] = digest(folder / fn)
    messages, _ = decode(folder)
    pin = [msg for msg in messages if 0x90050004 in (msg['src'], msg['dst'])]
    result['endpoint_90050004'] = dict(
        total=len(pin), last_host_us=max((m['t'] for m in pin), default=None),
        transport_reads=sum(bool(m['read']) for m in pin),
        lengths_by_sender=dict(Counter('%x/%s' % (m['src'], m['n']) for m in pin)))
    return result


def negative_controls():
    """Remove observations from a real arm, never synthesize a success."""
    rows = []
    for i, s in enumerate((PEER / 'v9c/runs/131-dst-lv-fg/cp.tsv').read_bytes().splitlines(), 1):
        r = s.split()
        if len(r) >= 9 and r[3] in (b'image_W', b'image_R') and r[5].startswith(b'f3c9'):
            rows.append((i, int(r[7]), r[2].decode(), r[3][-1:].decode(), int(r[4], 16),
                         int(r[5], 16) - 0xf3c90000, int(r[6], 16)))
    check(summarize(rows)['ack'] == 1, '131 baseline')
    for pc in (0xb2a114, 0xb6692c, 0xb29f88, 0xb29fb8, 0xb29fbe):
        check(summarize([r for r in rows if r[4] != pc])['ack'] == 0, 'missing %x' % pc)
    return 5


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    report = dict(image_sha256=SHA, vectors=check_image(), negative_controls=negative_controls(),
                  pixel_consumption='not established', runs=[review(run) for run in RUNS])
    for entry in report['runs']:
        a = [v['arm'] for v in entry['ports'].values()]
        b = [v['ack'] for v in entry['ports'].values()]
        z = entry['sampled_reference_max'].get('disp_rchv_zero', 0)
        print(entry['run'], 'arms', a, 'ack', b, 'sampled_zero', z)
    output = PROOF / 'review.json'
    content = (json.dumps(report, indent=2, sort_keys=True) + '\n').encode()
    if args.write:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(content)
    check(output.read_bytes() == content, 'review differs')
    print('Offline checks passed, sha256', digest(output))


if __name__ == '__main__':
    main()
