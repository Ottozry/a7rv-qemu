"""Offline ILCE-7RM5 FRONT serial, lens detection and camera gate observations.

Read only the archived files, the CP image and two stock BK4 hardware keys.
This tool never talks to a guest and never generates a peripheral response.
Run in phase4/peer with python -X utf8 -B v9c/irq/lens_front.py [145 146 ...].
"""
import argparse
import binascii
import hashlib
import json
import re
import struct
import sys
from collections import Counter, defaultdict

from dstlv_trace import BASE, IMAGE, PEER, SHA

sys.path.insert(0, str(PEER / 'v9'))
from factory9 import cp_layout

OUT = PEER / 'proof/v9c/irq/lens.json'
RUNS = (145, 146, 147)
TASKS = {74: 'CAM_CAIF', 107: 'CAM_LIF', 145: 'CAM_HS', 151: 'CAM_INIT',
         156: 'CAM_VD_POST', 240: 'FRONT'}
BLOCKS = {
    0x3f1f30: 'register_power_notify', 0x3f1f60: 'notify_registration_error',
    0x3f1f66: 'after_registration', 0x3f1d28: 'lif_notify',
    0x3f1d60: 'lif_first_notify', 0x3f29a8: 'lif_wait',
    0x3f29b8: 'lif_increment_wait', 0x3f29d8: 'lif_wait_expired',
    0x3f2ace: 'lif_wait_released', 0x3f2b6e: 'lif_open_mount',
    0x3f2ae6: 'lif_detected', 0xa66382: 'lif_detect_false',
    0xa66390: 'lif_detect_candidate', 0xa678aa: 'lif_no_lens_state_test',
    0xa678be: 'lif_no_lens_accepted', 0x3e9844: 'lif_attached_gate',
    0x3e9848: 'lif_alternative_gate', 0x339460: 'mode_test',
    0x339d54: 'mode_store', 0x339d58: 'mode_alternate',
    0x22a9fe: 'initial_rx_sent', 0x711b5c: 'caif_submit_halves',
    0x711bec: 'caif_finished', 0x711e76: 'caif_copy_rx',
    0x572dbe: 'front_rx_256', 0x572f2a: 'front_tx_256',
    0xbd79a6: 'front_boot', 0xbd79b4: 'front_boot_ok',
    0xbd6f9a: 'crc0_error', 0xbd6ff6: 'crc1_error',
    0xbd701e: 'first_header_20', 0xbd7026: 'second_header_60',
    0xbd79ce: 'front_running', 0xbd73b2: 'front_full_scan',
    0xbcecaa: 'read_power_status', 0xbcecbe: 'store_power_status',
    0xbcecd8: 'decode_power_bits', 0xbcedc4: 'publish_check',
    0xbcedea: 'valid_power', 0xbcee18: 'subscriber_check',
    0xbcef18: 'publish_power', 0xbcef9e: 'published',
    0xbced14: 'echo_power', 0xbced5a: 'compose_echo',
    0x3f4b58: 'power_command', 0xbcd0ba: 'power_command_decoded',
    0x22ad3e: 'power_on', 0x22ad40: 'power_command_pending',
    0x711c4a: 'caif_third_segment',
}
ADDR = {
    0x18c9ad4: 'lens_state', 0x18c9b34: 'lens_inhibit', 0x19ce4d6: 'detect',
    0x19cdabd: 'hold0', 0x19cdabe: 'hold1', 0x18bf484: 'count0',
    0x18bf488: 'count1', 0x110b400: 'first_power_pending',
    0x110b402: 'initial_rail', 0x19ce501: 'notified',
    0x18c9b54: 'power_wait_count',
    0x10a030e: 'gate', 0x16372f2: 'copied_gate', 0x1f11a92: 'mode_input',
}
PC = {
    0x886518: 'mode_local', 0x339460: 'mode_test', 0x339d54: 'mode_store',
    0x886874: 'mode_report', 0x3f1d3e: 'accepted_rail', 0xbcecc2: 'wire_7c',
    0xbcecf6: 'wire_valid', 0xbced02: 'wire_power', 0xbcef7c: 'notify_rail',
}


def check(condition, label):
    if not condition:
        raise ValueError(label)


def decode_pin():
    # The peeks in result.json identify the three pointers used by ba8342.
    layout = cp_layout()[0]

    def raw(index):
        offset = 0x100 + 6 * (index >> 16)
        count, first = struct.unpack_from('<HI', layout, offset)
        i = index & 65535
        check(i < count, 'BK4 index')
        record = 0x1432 + 6 * (first + i)
        encoded, = struct.unpack_from('<I', layout, record + 2)
        check(encoded != 0xffffffff, 'BK4 key absent')
        size, ptr = divmod(encoded, 1 << 24)
        if size in (0, 255):
            pad = 4 if size == 0 else 2
            size, = struct.unpack_from('<H', layout, ptr)
            ptr += pad
        check(size == 4, 'BK4 GPIO key width')
        value, = struct.unpack_from('<I', layout, ptr)
        return value

    bank, bit = raw(0xf90aa4), raw(0xf90aa5)
    check((bank, bit) == (17, 21), 'CP mount contact assignment')
    return dict(bank=bank, bit=bit, base=hex(0xf101d000 + (bank << 12)))


def static():
    image = IMAGE.read_bytes()
    check(hashlib.sha256(image).hexdigest() == SHA, 'CP version')

    def word(a):
        return struct.unpack_from('<I', image, a - BASE)[0]

    for i, name in TASKS.items():
        p = word(0xe7a478 + (i - 1) * 4)
        check(image.startswith(name.encode() + b'\0', p - BASE), name)
    for a, name in ((0x3f1d88, b'LIF: FRT Notify'), (0x3f2ba8, b'LIF: [BL]CA LOGIC POWER RES ERR'),
                    (0x3f2bc8, b'LIF: [BL]MOUNT_CA_REQ_CLOSED')):
        check(image.startswith(name, a - BASE), hex(a))
    check(word(0x110b400) == 255, 'power pending default')
    check(word(0xe6b834) == 0xbd79a7 and word(0xe6b838) == 0xbd79cf, 'FRONT dispatch')
    dispatch = {}
    for group, i, f, g in ((0x1183b0c, 0x36, 0xbced5b, 0xbcecd9),
                           (0x1183b14, 0x3c, 0xbced15, 0xbcedc5)):
        entry = word(group) + i * 8
        check(word(entry) == f and word(entry+4) == g, hex(entry))
        dispatch[hex(entry)] = [hex(f), hex(g)]
    check(word(0x1192f1e) == 0x80a, 'CAIF power record')
    return dict(image_sha256=SHA, contact=decode_pin(), front_tables=dispatch)


def frames(samples):
    result = {}
    for (op, seq), slot in sorted(samples.items()):
        if len(slot) != 32 or sorted(slot) != list(range(0, 128, 4)):
            continue
        words = [slot[i] for i in range(0, 128, 4)]
        if [w[0] for w in words] != sorted(w[0] for w in words):
            continue
        buf = b''.join(struct.pack('<I', w[2]) for w in words)
        result[op, seq] = dict(first=words[0][0], last=words[-1][0],
                               ms=words[0][1], header=hex(buf[0]), idle_high=buf == b'\xff'*128,
                               crc=hex(int.from_bytes(buf[126:], 'little')),
                               crc_ok=binascii.crc_hqx(buf[:126], 0xffff) == int.from_bytes(buf[126:], 'little'),
                               at_65=hex(buf[0x65]), at_7c=hex(buf[0x7c]))
    # Ordinary MMIO rows are sparse after initial samples. Only count neighboring
    # complete, ordered halves, never infer a pair across a sampling gap.
    pairs = []
    for op, i in sorted(result):
        if op != 'W' or result[op, i]['header'] != '0x21':
            continue
        if not all((direction, j) in result for direction in ('W','R') for j in (i,i+1)):
            continue
        a, b, c, d = (result[k] for k in (('W',i),('R',i),('W',i+1),('R',i+1)))
        if not (c['header'] == '0x61' and a['last'] < b['first'] and
                b['last'] < c['first'] and c['last'] < d['first']):
            continue
        pairs.append(dict(sequence=i, tx_ok=a['crc_ok'] and c['crc_ok'],
                          rx_ok=all(x['crc_ok'] for x in (b,d)) and
                          (b['header'],d['header']) == ('0x20','0x60'),
                          tx_echo=a['at_65'], rx_rail=b['at_7c'], halves=[a,b,c,d]))
    return pairs


def trace(n):
    folder, = (PEER / 'v9c/runs').glob('%d-*' % n)
    files, events, first, samples = {}, Counter(), {}, defaultdict(dict)
    blocks, repeated, rows = {}, {}, []
    observed_shifts, gaps, previous = [], [], {}
    for name in ('result.json', 'cp.tsv', 'blocks.tsv', 'exceptions.log'):
        data = (folder / name).read_bytes()
        files[name] = hashlib.sha256(data).hexdigest()
        if name == 'result.json':
            check(b'0193e9f4: 0x04000000 0x04000100 0x04001432' in data, 'BK4 layout')
            continue
        if name == 'exceptions.log':
            rows = [r.decode('ascii') for r in re.findall(rb'R5CP9 (?:SIO5 (?:idle-high|start)|FRONT shift=)[^\r\n]+', data)]
            for r in rows:
                if r.startswith('R5CP9 FRONT shift='):
                    observed_shifts.append(dict(re.findall(r'(\w+)=(\w+)',r)))
            continue
        for i, line in enumerate(data.splitlines(), 1):
            p = line.split()
            if name == 'blocks.tsv':
                if len(p) == 4 and (pc := int(p[3], 16)) in BLOCKS:
                    blocks.setdefault(BLOCKS[pc], [i, int(p[0]), p[2].decode(), hex(pc)])
                continue
            if len(p) < 6:
                continue
            op = p[3].decode()
            if op == 'block':
                pc = int(p[4], 16)
                if pc in BLOCKS:
                    repeated[BLOCKS[pc]] = int(p[5])
                continue
            if op not in ('R','W','pig_R','pig_W','mode_W') or len(p) < 8:
                continue
            pc, addr, val = (int(x, 16) for x in p[4:7])
            ms, task = int(p[0]), p[2].decode()
            if op.startswith('pig_') and len(p) >= 10:
                # Filter group 0 only, matching the memory trace in pair/build.py.
                if addr < 0xfe800000 and not 0x250c98 <= pc < 0x251408:
                    seq = int(p[9])
                    if seq > previous.get('pig', 0) + 1 and len(gaps) < 3:
                        gaps.append([i, ms, previous.get('pig', 0), seq])
                    previous['pig'] = max(previous.get('pig', 0), seq)
            if op in ('R','W') and 0xf100a100 <= addr < 0xf100a180 and pc in (0xbb7084,0xbb7106):
                samples[op, int(p[7])][addr - 0xf100a100] = [i, ms, val]
                continue
            if op in ('R','W'):
                if pc not in (0xbb5dec, 0xbb5e44) or addr not in (0xf102e000,0xf102e010):
                    continue
                key = 'direction' if addr == 0xf102e000 else 'contact'
            else:
                key = PC.get(pc, ADDR.get(addr))
                if key is None:
                    continue
            key = '%s/%s/%x/%x' % (key, op, pc, val)
            events[key] += 1
            first.setdefault(key, [i, ms, task, hex(addr)])
    serial = frames(samples)
    # Deletion checks use observed samples only. No data or CRC is invented.
    controls = 0
    if serial:
        i = serial[0]['sequence']
        for part in (('W', i), ('R', i), ('W', i+1), ('R', i+1)):
            cut = {**samples, part: {k:v for k,v in samples[part].items() if k != 0x7c}}
            check(not any(m['sequence'] == i for m in frames(cut)), 'missing serial word')
            controls += 1
    return dict(run=folder.name, sha256=files, count=dict(events), first=first, blocks=blocks,
                block_counts_where_emitted=repeated, serial=serial, deletion_checks=controls,
                pig_max_sequence=previous.get('pig'), pig_gaps=gaps,
                tx_21_at_65=dict(Counter(s['echo'] for s in observed_shifts if s.get('tx')=='21')),
                device_log=rows[:16], device_log_last=rows[-1:] if len(rows)>16 else [])


def compare(runs):
    """Checks for the three specific builds, deliberately not a general L4 verdict."""
    detected, empty, front = runs
    for x in runs:
        check(len(x['serial']) >= 2 and all(a['tx_ok'] for a in x['serial']), 'complete TX pairs')
        check(x['deletion_checks'] == 4, 'deletion tests')
        check('register_power_notify' in x['blocks'], 'registration observed')
        check('notify_registration_error' not in x['blocks'], 'registration error')
    for x in (detected, empty):
        check(all(not a['rx_ok'] and all(s['idle_high'] for s in a['halves'][1::2])
                  for a in x['serial']), 'idle high bus')
        check('lif_first_notify' not in x['blocks'], 'unexpected notification')
        check('gate/pig_W/3e9864/1' not in x['count'], 'unexpected gate')
    check('detect/pig_W/a6638c/1' in detected['count'], 'initially attached')
    check('detect/pig_W/a6638c/0' in empty['count'], 'empty mount')
    check('lens_state/pig_R/a678b2/f0' in empty['count'], 'waiting for FRONT')
    check(all(s['rx_ok'] and s['rx_rail'] == '0x2' for s in front['serial']), 'received rail')
    hits = front['blocks']
    names = ('caif_submit_halves', 'caif_finished', 'front_boot_ok', 'front_running',
             'store_power_status', 'decode_power_bits', 'valid_power', 'publish_power',
             'lif_first_notify', 'lif_wait_released', 'lif_open_mount', 'lif_no_lens_accepted')
    lines = [hits[name][0] for name in names]
    check(lines == sorted(lines), 'task ordering')
    names = ('accepted_rail/pig_R/3f1d3e/0','first_power_pending/pig_W/3f1d6c/0',
             'notified/pig_W/3f1d84/1','first_power_pending/pig_R/3f29b0/0',
             'lens_state/pig_W/3f2b7c/0','gate/pig_W/3e9864/1','copied_gate/pig_R/316c44/1',
             'mode_input/pig_W/316c46/1','mode_input/pig_R/886516/1','mode_local/pig_W/886518/1')
    lines = [front['first'][name][0] for name in names]
    check(lines == sorted(lines), 'observed gate field order')
    check('mode_store/pig_W/339d54/300' in front['count'], 'mode 300')
    check('mode_test' not in hits, 'unexpected 323 test')
    return dict(accepted='FRONT notification and empty-mount lens gate only',
                unverified=['power-on control', 'TX echo', 'mode 323', 'photometry', 'exposure'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs', type=int, nargs='*')
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    if args.write and args.runs:
        parser.error('Only the fixed review can be written')
    result = static()
    result['runs'] = [trace(n) for n in args.runs or RUNS]
    for x in result['runs']:
        print(x['run'], 'valid RX', sum(p['rx_ok'] for p in x['serial']), '/', len(x['serial']),
              'notify', x['blocks'].get('lif_notify', 'unseen'),
              'gate', {k:v for k,v in x['count'].items() if k.startswith('gate/pig_W/')})
    if args.runs:
        return
    result['comparison'] = compare(result['runs'])
    out = (json.dumps(result, sort_keys=True, indent=2) + '\n').encode()
    if args.write:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_bytes(out)
    check(OUT.read_bytes() == out, 'fixed review differs')
    print('Verified', OUT.name, hashlib.sha256(out).hexdigest())


if __name__ == '__main__':
    main()
