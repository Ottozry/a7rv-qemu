"""Offline ILCE-7RM5 4.00 VPH field audit. Reads one archived boot per row.

No image generation or firmware execution. No carry-forward of missing plane
receipts. FNV candidates from archived AP layers are weaker than retained
scan bytes. Even a pair of planes does not establish final LCD output.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
import json
import re
from struct import pack

from audit import ALPHA, lines, load_run, packet

SCAN = re.compile(r'R5CP9 SCAN i=([45]) n=(\d+) rev=(\d+) field=(\d+) src=(\w+) '
                  r'bytes=(\d+) pitch=(\d+) rows=(\d+) hash=(\w+) time=(\d+) host_us=(\d+)')
REGS = (0x706c, 0x7070, 0x7074, 0xe118, 0xe11c, 0xe200, 0xe204, 0xe208,
        0xe220, 0xe224, 0xe228, 0xe22c, 0xe230, 0xe234, 0xe238, 0xc028, 0xc02c)
SITES = {
    '6b1308': 'pin_send', '6b0ada': 'yc_pin_manager', '1f6f9c': 'yc_1000_0102',
    '6a8584': 'dev_pin_send', '1f5c3c': 'update_yuv_pin_handler',
    '6aa278': 'update_yuv_pin', '6b6180': 'field_6c18', '6b61a0': 'field_6c20',
    '6a7ef0': 'redisplay_no_pair', '6a7eca': 'redisplay_first_present',
    '6ab15e': 'update_yuv_call', '1f1a28': 'update_yuv', 'b80e06': 'vph_send_22',
    '526818': 'vph_cmd_20', '52689e': 'vph_cmd_22', '526e8c': 'no_yuv',
    '526e78': 'yuv_unmute_path', 'b8270c': 'yuv_continue', 'b9c210': 'yuv_arm_return',
    'b98c26': 'osd_arm_return', '546c1c': 'cpirm_init', '546c7a': 'cpir_bad_magic',
    '546cb0': 'cpir_magic_ok', '546dba': 'cpir_bitmap_ok', '547004': 'get_image_size',
    '54704e': 'cpirm_uninitialized', '546e70': 'bitmap_lookup',
    '1673a8': 'iso_view', '166534': 'av_view', '167e80': 'tv_view', '168344': 'tv_format',
}


def fnv(buf):
    value = 2166136261
    for byte in buf:
        value = ((value ^ byte) * 16777619) & 0xffffffff
    return f'{value:08x}'


def cleared_dst(word):
    """Model only op03 fac=05040501 onto cleared RGBA4444 (gfx/pixels.h).
    This is a comparison against an archived AP payload, never a data source.
    """
    a = word & 15
    value = a
    for k in (4, 8, 12):
        rgb = ((word >> k) & 15) * 17
        value |= (((rgb * a * 17 + 127) // 255) >> 4) << k
    return value


def compare_payloads(folder):
    # Translate by byte pair to preserve integer rounding at the 4-bit boundary.
    table = [pack('<H', cleared_dst(w)) for w in range(65536)]
    result = defaultdict(list)
    for src in sorted(folder.glob('layer-*.bin')):
        info, data = packet(src.read_bytes())
        p = b''.join(table[a + b*256] for a, b in zip(data[::2], data[1::2]))
        result[fnv(p)].append(dict(name=src.name, serial=info['serial'],
                                    pixel_sha256=info['pixel_sha256'],
                                    expected_premult_sha256=sha256(p).hexdigest(),
                                    alpha=alpha_stats(data)))
    return dict(result)


def alpha_stats(data):
    if len(data) != 640*480*2:
        raise ValueError('wrong i5 buffer size')
    low = data[::2]
    center = b''.join(low[640*y+100:640*y+540] for y in range(100, 350))
    return dict(center_alpha_nonzero=center.translate(ALPHA).count(1),
                opaque=sum((b & 15) == 15 for b in low))


def dimensions(packed):
    return [packed & 0xfff, (packed >> 16) & 0x7ff]


def active(packed, plus):
    # b9f342..b9f36c: right = left+w-2, bottom = top+h-1.
    return (packed >> 16) - (packed & 0xffff) + plus


def geometry(r):
    if set(REGS) - set(r):
        return dict(complete=False, missing=[f'{k:x}' for k in REGS if k not in r])
    video = dimensions(r[0xe220])
    osd = [r[0xe228] & 0xfff, r[0xe22c] & 0x7ff]
    out = dimensions(r[0xe230])
    panel = dimensions(r[0xe234])
    visible = [active(r[0x706c], 2), active(r[0x7070], 1)]
    step = [(r[k] >> 3) & 0x1ffff for k in (0xe118, 0xe11c)]
    expected = [((n-1)*8192)//(m-1) if m > 1 else None for n, m in zip(video, out)]
    match = (panel == out == visible == [1024, 682] and r[0x7074] == r[0x7070] and
             video == [r[0xc028], r[0xc02c]] == [1568, 904] and osd == [640, 480]
             and not (r[0xe224] or r[0xe238] or r[0xe228] >> 16)
             and step == expected == [0x3104, 0x2a6e])
    return dict(complete=True, mode_match=match, i4=video, i5=osd, out=out,
                panel=panel, visible=visible, step_q13=step, endpoint_step_q13=expected,
                observed={f'{k:04x}':f'{r[k]:08x}' for k in REGS})


def load_trace(folder):
    writes, first = [], {}
    for line in lines(folder/'blocks.tsv'):
        x = line.split()
        if len(x) == 4 and x[3] in SITES:
            first.setdefault(x[3], dict(ms=int(x[0]), cpu=int(x[1]), tcb=x[2]))
    for line in lines(folder/'cp.tsv'):
        x = line.split()
        if len(x) == 6 and x[3] == 'block' and x[4] in first:
            first[x[4]]['total'] = int(x[5])
        if len(x) < 9 or x[3] != 'image_W' or not x[5].startswith('f42a'):
            continue
        offset = int(x[5][4:], 16)
        if offset in REGS:
            writes.append((int(x[7]), offset, int(x[6], 16)))
    return sorted(writes, key=lambda x: x[0]), {k+'_'+SITES[k]:v for k, v in first.items()}


def receipts(folder):
    fields = defaultdict(dict)
    last = Counter()
    for line in lines(folder/'exceptions.log'):
        m = SCAN.search(line)
        if not m:
            continue
        i, n, revision, field = map(int, m.group(1, 2, 3, 4))
        tag = 'i'+str(i)
        if tag in fields[field]:
            raise ValueError('multiple scans for the same port and field')
        fields[field][tag] = dict(n=n, rev=revision, src=m[5], width=int(m[6]),
                                  pitch=int(m[7]), rows=int(m[8]), hash=m[9],
                                  ns=int(m[10]), host_us=int(m[11]))
        last[tag] = max(last[tag], revision)
    return fields, last


def scan(folder):
    fields, last = receipts(folder)
    writes, sites = load_trace(folder)
    sources = {k:sha256((folder/k).read_bytes()).hexdigest()
               for k in ('cp.tsv', 'blocks.tsv', 'exceptions.log', 'actions.tsv', 'result.json')}
    data = json.loads((folder/'result.json').read_text(encoding='utf8'))
    build = {k:data.get(k) for k in ('executable', 'observer', 'external_exposure',
                                      'service_emulator')}
    layers = compare_payloads(folder) if fields else {}
    saved, modes, rows = {}, [], []
    j, regs = 0, {}
    for field, row in sorted(fields.items()):
        start = min(t['host_us'] for t in row.values())
        while j < len(writes) and writes[j][0] <= start:
            _, off, value = writes[j]
            regs[off] = value
            j += 1
        mode = geometry(regs)
        if mode not in modes:
            modes.append(mode)
        for tag, t in row.items():
            rev = t['rev']
            if rev > 6 and rev != last[tag]:
                continue  # only first six revisions and rolling latest retained
            filename = f"scan-{tag[1]}-{rev if rev<=6 else 0:03d}.bin"
            path = folder/filename
            if not path.is_file():
                continue
            if filename not in saved:
                buf = path.read_bytes()
                if len(buf) != t['width']*t['rows']:
                    raise ValueError(filename+' inconsistent extent')
                saved[filename] = dict(fnv32=fnv(buf), sha256=sha256(buf).hexdigest(),
                                       all_zero=not any(buf), bytes=len(buf))
                if tag == 'i5':
                    saved[filename]['alpha'] = alpha_stats(buf)
            if saved[filename]['fnv32'] != t['hash']:
                raise ValueError(filename+' differs from SCAN receipt')
            t['retained'] = filename
        if 'i5' in row:
            osd = row['i5']
            candidates = layers.get(osd['hash'], [])
            if 'retained' in osd:
                proof = saved[osd['retained']]
                osd['alpha'] = proof['alpha']
                osd['alpha_source'] = 'scan_file'
                osd['matching_premult_sha256'] = [x['name'] for x in candidates
                    if x['expected_premult_sha256'] == proof['sha256']]
            elif len(candidates) == 1:
                osd['alpha'] = candidates[0]['alpha']
                osd['alpha_source'] = 'ap_premult_fnv_candidate'
        row['field'] = field
        row['mode'] = modes.index(mode)
        rows.append(row)
    return dict(run=folder.name, build=build, sources=sources, first=sites, modes=modes,
                fields=rows, retained=saved, ap_premult_candidates=layers)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('groups', nargs='+')
    p.add_argument('--json', action='store_true')
    args = p.parse_args()
    for group in args.groups:
        doc = scan(load_run(group))
        if args.json:
            print(json.dumps(doc, sort_keys=True, separators=(',', ':')))
            continue
        print(doc['run'], 'logged fields', len(doc['fields']), 'files', len(doc['retained']))
        for i, m in enumerate(doc['modes']):
            print('  mode', i, 'matched', m.get('mode_match'), 'panel', m.get('panel'),
                  'Q13', m.get('step_q13'))
        for f in doc['fields']:
            if 'i4' in f:
                o = f.get('i5', {})
                print('  field', f['field'], 'mode', f['mode'], f['i4']['hash'], o.get('hash'),
                      o.get('alpha_source'), o.get('alpha', {}).get('center_alpha_nonzero'))


if __name__ == '__main__':
    main()
