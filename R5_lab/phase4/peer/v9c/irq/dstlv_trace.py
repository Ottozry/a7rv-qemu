"""Read-only 4.00 CP DSTLV interrupt evidence. No guest execution or patches.

Run from phase4/peer with python -X utf8 -B v9c/irq/dstlv_trace.py
Optional argument is a run directory containing cp.tsv and blocks.tsv.
Only the first completion per arm is counted. Status clear during setup
and entry into an ISR alone are never considered completion.
"""
import argparse
import hashlib
import json
import struct
import sys
from collections import Counter
from pathlib import Path

PEER = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PEER))
from v7.boot import IMAGE, SHA

BASE = 0x108000
LANES = (0xf3c90000, 0xf3d90000)
NAMES = {
    0xb64d12: 'enable_66', 0xb64d1a: 'enable_67',
    0xb64d22: 'enable_68', 0xb64d2a: 'enable_69',
    0xb69d38: 'rc_task', 0x512248: 'int_dstlv0', 0x5122f0: 'int_dstlv1',
    0xb65b4a: 'port_pair_check', 0xb69e7a: 'rc_bit10',
    0xb69e96: 'rc_bit20', 0xb65c84: 'rc_task_result',
    0x4b24be: 'load_live_callback', 0x4b2542: 'queue_live',
    0x4c67ac: 'prepare_live', 0x4c6d6c: 'form_descriptor',
    0x4c6c10: 'submit_live', 0x51d56c: 'rc_descriptor_tail',
    0x4b2168: 'rc_end_live', 0x49f954: 'disp_rchv_end',
    0x49f99a: 'disp_rchv_zero', 0x49f6c4: 'disp_set_rchv',
    0x49f890: 'disp_counter_update', 0x49f8c2: 'disp_counter_load',
    0x49f8de: 'disp_idle_sets_bit0', 0x4b7df0: 'cam_v',
    0x4b85b8: 'dummy_cam_out_v', 0x4b8760: 'cam_out_v',
    0x4bd392: 'dummy_timeout', 0x4bd39c: 'dummy_wait_exit',
    0x4ae382: 'setup_yc_7', 0x4ae3ca: 'write_yc_rate',
    0x4c6f40: 'capacity_check', 0x4c6f8e: 'valid_yc_rate',
    0x4b4aaa: 'rate_jump', 0x4b4ab2: 'scale_1_25', 0x4b4ac6: 'scale_1_5',
    0x4b4ac2: 'scale_2', 0x4b4ae6: 'finish_capacity',
    0x4b3eec: 'select_image', 0xafdda0: 'sync_yc', 0x13dabe: 'stage_image',
    0x13dae4: 'stage_common', 0x4c187c: 'load_image_meta',
    0x65ee88: 'pack_image_meta', 0x6604b4: 'add_image_meta',
    0x6604b0: 'get_image_meta', 0x65ee9a: 'read_unit', 0x65eea4: 'read_handle',
    0x4c1e8c: 'pin_return', 0x4c1e9e: 'check_pin1',
    0x4ae79e: 'plan_prev', 0x49f9dc: 'pin_latest', 0x49fa14: 'empty_latest',
    0x4b1eb4: 'prev_image', 0x49fb24: 'exec_copy', 0x49fac0: 'judge_copy',
    0x47ebdc: 'capture_init', 0x457ba0: 'async_lock', 0x49ea04: 'free_lock',
    0x49ea42: 'check_wait', 0x49ea46: 'wait_38_and_7', 0x49ea66: 'wait_38_fail',
    0xaed6d2: 'prepare_raw', 0x4829c4: 'rc_end_raw0', 0x482a18: 'rc_end_raw1'
}


def check_image():
    """Check the stock vector, AIF slot tables, and callback identity."""
    b = IMAGE.read_bytes()
    if hashlib.sha256(b).hexdigest() != SHA:
        raise ValueError('Requires the stock 4.00 CP image named in v7.boot')

    def words(addr, count):
        return struct.unpack_from('<%dI' % count, b, addr - BASE)

    def check(ok, addr):
        if not ok:
            raise ValueError('Unexpected 4.00 record at %x' % addr)

    def check_name(addr, s):
        check(b.startswith(s, addr - BASE), addr)

    records = []
    for lane, base in enumerate(LANES):
        addr = 0xe613ac + 0x44 * lane
        row = words(addr, 17)
        check(row[1] == base and row[5:7] == (0, 3), addr)
        ports = []
        for j, port in enumerate(row[7:11]):
            tup = 0x1115490 + 12 * port
            aif, reg, kind, slot, _ = struct.unpack_from('<IIBBH', b, tup - BASE)
            check(aif == base + 0x1000 and slot == j and reg == aif + 0x200 + j * 128, tup)
            ports.append(dict(name=('R0', 'W0', 'R1', 'W1')[j], port=hex(port),
                              ctrl=hex(reg), kind=kind, slot=slot))
        vector = 0xe75334 + lane * 56
        entry = (0x512248, 0x5122f0)[lane]
        ids = []
        for j in range(2):
            p = vector + 28 * j
            irq, attr, handler = words(p, 3)
            check(irq == 66 + 2 * lane + j and attr == 0 and handler == entry + 1, p)
            ids.append(irq)
        check_name(entry + 0x9c, ('int_dstlv%d' % lane).encode())
        records.append(dict(base=hex(base), ports=ports, vector=hex(vector), intid=ids,
                            gpio=[irq - 32 for irq in ids], isr=hex(entry)))
    check(words(0xe78f98, 1)[0] == 0xb69d39, 0xe78f98)
    check_name(0x51e094, b'[RC][ERROR] ena_int()')
    check_name(0x4b21c8, b'FW: RC End Result=')
    check_name(0x49f9ac, b'FW: [DispImageProtector] RCHVEnd')
    check_name(0x4b8720, b'FW: DummyCamOutV')
    check_name(0x4bd6a0, b'FW: VD_CamOut: DMYCAMOUT wait timeout')
    check_name(0x4b853c, b'FW: DmyCamOutVDly %6dusec')
    check_name(0x4b87cc, b'FW: CamOutV')
    check_name(0xfa1e92, b'MTG_REG_CDC_CAMLV_SEL')
    check_name(0xfa1f94, b'MTG_REG_CDC_DMYCAMLV_OFST')
    check_name(0xfa2983, b'MTG_REG_SYN_CAMLV_PERIOD')
    check_name(0xfa2b91, b'MTG_REG_SYN_DMYCAMLV_PERIOD')
    check_name(0x457c9c, b'!!! BGN Wrap::AsyncLock')
    check_name(0x49eb98, b'FW: FreeLock:')
    check_name(0x47efc4, b'Stage_CaptureInit')
    check_name(0x4b20f4, b'FW: [%04d] Sync_CopyPrevDispImage_Copy')
    check_name(0x4c6fcc, b'FW: yc_comp_rate=')
    check_name(0x4c6fec, b'FW: yc_type=')
    check_name(0x13e32c, b'SyncYCOut.cpp')
    rtti = words(0xcd3e18, 1)[0]
    check_name(words(rtti + 4, 1)[0], b'35C_DataflowInfra_Entry_ImageSizeInfo\0')
    check(words(0x110e18c, 4) == (0, 2, 1, 0x90050004), 0x110e18c)
    for i, name in [(148, b'CAM_HS_SMP_1'), (158, b'CAM_VD_SEQUENCE'), (172, b'RC')]:
        check_name(words(0xe7a478 + (i - 1) * 4, 1)[0], name + b'\0')
    check_name(0x482a00, b'RawCallbackEnd_DSTLV0')
    check_name(0x482a54, b'RawCallbackEnd_DSTLV1')
    return records


def summarize(rows):
    """Pair successful status read, matching W1C, then actual readback.

    A claimed success must see both active slots in one arm window. It
    must not see a new arm, stop, disabled port, or error in between.
    This is evidence of acknowledgment only, never of pixel use.
    """
    armed = 0
    mask = 0
    pending = None
    stats = Counter()
    samples = []
    for seq, us, task, op, pc, off, value in rows:
        if op == 'W' and off == 0x1008:
            mask = value
            if pending and (mask & 0x1001) != 0x1001:
                stats['disabled_pending'] += 1
                pending = None
        if op == 'W' and off in (0x1204, 0x1384) and value & 0x40000000:
            armed = 0
            pending = None
        if op == 'W' and off in (0x1200, 0x1380):
            bit = 1 if off == 0x1200 else 0x1000
            if pending:
                stats['reprogrammed_pending'] += 1
                pending = None
            if pc == 0xb2a114 and value & 1:
                armed |= bit
                stats['r0_arms' if bit == 1 else 'w1_arms'] += 1
            else:
                armed &= ~bit
        if op == 'W' and off == 0x2000 and value & 1 and pc == 0xb6692c:
            if pending:
                stats['new_commit_pending'] += 1
                pending = None
            if armed == 0x1001 and (mask & 0x1001) == 0x1001:
                stats['paired_arm'] += 1
                sample = dict(commit=seq, host_us=us, task=task, enable=hex(mask), status=[])
                if len(samples) < 4:
                    samples.append(sample)
                pending = sample
                seen = cleared = confirmed = 0
            armed = 0
        if off != 0x1000:
            continue
        if op == 'W' and pc == 0xb29fb8 and pending is None:
            stats['unpaired_w1c'] += 1
        if op == 'R' and pc == 0xb29f88:
            stats['port_status_reads'] += 1
        if not pending:
            continue
        if len(pending['status']) < 16:
            pending['status'].append([seq, op, hex(pc), hex(value)])
        if op == 'R' and value & 0xe00e:
            stats['error_bits'] += 1
            pending = None
        elif op == 'R' and pc == 0xb29f88:
            seen |= value & 0x1001
        elif op == 'W' and pc == 0xb29fb8 and value in (0xf, 0xf000):
            cleared |= seen & value
        elif op == 'R' and pc == 0xb29fbe:
            if value & confirmed:
                stats['status_reasserted'] += 1
                pending = None
                continue
            confirmed |= cleared & ~value
            if confirmed == 0x1001 and not value & 0x1001:
                pending['ack'] = seq
                pending['ack_elapsed_host_us'] = us - pending['host_us']
                stats['paired_ack'] += 1
                pending = None
    return dict(arm=stats['paired_arm'], ack=stats['paired_ack'],
                observations=dict(stats), first_windows=samples)


def analyze(run):
    first = {}
    references = {}
    routes = {}
    ports = {base: [] for base in LANES}
    seq_max = Counter()
    files = {name: (run / name).read_bytes() for name in ('cp.tsv', 'blocks.tsv')}
    for i, line in enumerate(files['blocks.tsv'].splitlines(), 1):
        r = line.split()
        if len(r) != 4:
            continue
        addr = int(r[3], 16)
        if addr in NAMES:
            first.setdefault(NAMES[addr], dict(line=i, ms=int(r[0]), cpu=int(r[1]),
                                               task=r[2].decode(), pc=hex(addr)))
    for i, line in enumerate(files['cp.tsv'].splitlines(), 1):
        r = line.split()
        if len(r) < 7:
            continue
        if r[3] == b'reference' and int(r[4], 16) in NAMES:
            name = NAMES[int(r[4], 16)]
            references[name] = max(references.get(name, 0), int(r[5]))
        if r[3] == b'W' and r[5] in (b'f4830048', b'f48300c4', b'f4830010', b'f483000c',
                                      b'f4840040', b'f48400bc', b'f4840010', b'f484000c'):
            routes[r[5].decode()] = dict(line=i, value='0x' + r[6].decode())
        if r[3] not in (b'image_W', b'image_R') or len(r) < 9:
            continue
        op = r[3][-1:].decode()
        seq_max[op] = max(seq_max[op], int(r[8]))
        addr = int(r[5], 16)
        base = addr & 0xffff0000
        if base in ports:
            ports[base].append((i, int(r[7]), r[2].decode(), op, int(r[4], 16),
                                addr - base, int(r[6], 16)))
    return dict(run=run.name, sha256={n: hashlib.sha256(v).hexdigest() for n, v in files.items()},
                image_seq_max=dict(seq_max), possible_sampling=any(n >= 125000 for n in seq_max.values()),
                first_blocks=first, sampled_reference_max=references, last_observed_counter_writes=routes,
                ports={hex(base): summarize(rows) for base, rows in ports.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path, nargs='?', default=PEER / 'v9c/runs/130-dst-pair')
    args = parser.parse_args()
    print(json.dumps(dict(image_sha256=SHA, vectors=check_image(), trace=analyze(args.run)),
                     indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
