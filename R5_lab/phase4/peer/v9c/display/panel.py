"""Offline CP display observations, one archived boot per record.

No synthetic completions. A submitted ring descriptor, a sampled register,
the panel ON command and a frame readback are separate observations. Shared
host_us, CP trace ms and the device's time in virtual ns are distinct clocks.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import re
import struct

from audit import audit, lines, load_run


DSI = re.compile(r'DSI packet=(\d+) dt=(\w+) vc=(\d+) count=(\d+) op=(\w+) '
                 r'arg=(\w+) awake=(\d+) on=(\d+) format=(\w+) mode=(\w+) time=(\d+)')
CMF = re.compile(r'R5CP9 GPE(\d) list=(\d+) slot=(\d+) hdr=([0-9a-f]+) '
                 r'addr=([0-9a-f]+) count=(\d+) time=(\d+) words=([0-9a-f,]+)$')
MIX_ARM = re.compile(r'VFXMIX arm base=(\w+) ch=(\d+) n=(\d+) ct=(\w+) mask=(\w+) '
                     r'cfg=([\w,]+) addr=(\w+):(\w+) span=([\w,]+) time=(\d+)')
MIX_DONE = re.compile(r'VFXMIX done unit=(\d+) n=(\d+) a=(\w+) b=(\w+) dst=(\w+) '
                      r'bytes=(\d+) rows=(\d+) pitch=([\d,]+) hash=([\w,]+) status=(\w+) '
                      r'en=(\w+) time=(\d+) host=(\d+)')
VPH_ARM = re.compile(r'AIF arm base=(f42a[14]000) i=(\d+) value=(\w+) desc=([\w,]+) '
                     r'addr=([\w,]+) size=(\w+) n=(\d+) time=(\d+)')
MTG_REGS = {0xf5410188 + 8*u + 4*k for u in range(3) for k in range(2)}
MTG_REGS.update(0xf5410940 + 16*u + 4*k for u in range(3) for k in range(4))
MTG_REGS.update((0xf5410814, 0xf13a111c))
CP_MARKERS = {
    '532a60': 'vph_event_dispatch', 'b87756': 'vph_stat_event',
    'b87496': 'vph_stat_read', 'ba4368': 'vph_stat_channel',
    'b98be8': 'osd_enable_test', 'b98c26': 'osd_arm_return',
    'b9c166': 'video_enable_test', 'b9c210': 'video_arm_return',
    '54c92e': 'gpe_door_return', 'b6fd22': 'vfxmix_program',
    'b70b1e': 'vfxmix_ports', 'b70d6e': 'vfxmix_arm_loop',
    'b70648': 'vfxmix_interrupt', 'b70e5a': 'vfxmix_dest_ack',
    'b706ae': 'vfxmix_after_ack',
    'b7053e': 'vfxmix_deferred', 'b707d4': 'vfxmix_irq239',
    'b707f8': 'vfxmix_sync_ready', 'b70804': 'vfxmix_state3_return',
    'b7080a': 'vfxmix_arm_return', 'b707ac': 'vfxmix_callback_ready',
    '1f6510': 'panel_callback', '1f6528': 'panel_callback_event',
    '6a3090': 'panel_event_39_return',
    '5509a0': 'osd_trans_2001', 'bb35c4': 'osd_acquire',
    'bb35d2': 'osd_global_acquired', 'bb35ee': 'osd_buffer_acquired',
    '5509dc': 'osd_trans_7001_prepare', '55095e': 'osd_trans_2002',
    'bb35f4': 'osd_release_buffer', 'bb361c': 'osd_be_switch',
    'bb3674': 'osd_be_swap', 'bb3940': 'osd_be_release_global',
    '609090': 'final_wait',
    'bb1c7a': 'cp_graphics_wait', 'bb2650': 'graphics_wait_1388',
    '54fd38': 'gpe_after_flag', '54fd68': 'gpe_notified',
    'bb2092': 'gpe_process_completion', 'bb1ae4': 'gpe_dequeue',
    'bb1b2c': 'gpe_return_status', 'bb25de': 'gpe_send',
    'bb2682': 'graphics_reply', 'bb266e': 'graphics_receive_failed',
    'bb1c94': 'graphics_error_4',
}
PORTS = {0xf42a1000: (1, 3, 4, 5, 7), 0xf42a4000: (0, 1, 2),
         **{a: (0, 1, 3) for a in (0xf5540000, 0xf5550000, 0xf5560000)}}


def axi_addr(hi, lo):
    """The lower word can carry into bits 31..24. The driver uses addition."""
    return f'{(int(hi, 16) << 24) + int(lo, 16):x}'


def parse_mix(log):
    """Only join active full DMA descriptors with their published completion.

    Device logging is power-of-two sampled after the initial transactions.
    Absence of a printed arm or callback is not negative evidence.
    """
    arms, transfers, inputs, mtg = [], [], [], []
    state = defaultdict(dict)
    for line in log:
        if 'MTG mixer=' in line:
            mtg.append(line.strip())
        if m := VPH_ARM.search(line):
            desc = m[4].split(',')
            if len(desc) == 5:
                inputs.append(dict(base=m[1], channel=int(m[2]), control=m[3],
                                   axi=axi_addr(desc[1], desc[3]), bytes=int(desc[4], 16),
                                   ns=int(m[8])))
        if m := MIX_ARM.search(line):
            unit = (int(m[1], 16) - 0xf5540000) >> 16
            row = dict(unit=unit, channel=int(m[2]), n=int(m[3]), control=m[4],
                       mask=m[5], cfg=m[6], axi=axi_addr(m[7], m[8]), span=m[9], ns=int(m[10]))
            arms.append(row)
            state[unit][row['channel']] = row
        if m := MIX_DONE.search(line):
            unit = int(m[1])
            tx = dict(unit=unit, n=int(m[2]), a=m[3], b=m[4], dst=m[5],
                      bytes=int(m[6]), rows=int(m[7]), pitch=m[8], fnv32=m[9].split(','),
                      status=m[10], enable=m[11], ns=int(m[12]), host_us=int(m[13]))
            batch = state.pop(unit, {})
            if set(batch) == {0, 1, 3}:
                src_a, src_b, dst = (batch[i] for i in (0, 1, 3))
                numbers = [r['n'] for r in (src_a, src_b, dst)]
                if (numbers == list(range(numbers[0], numbers[0] + 3))
                        and src_a['axi'] == tx['a'] and src_b['axi'] == tx['b']
                        and int(dst['axi'], 16) == 0x300000000 + int(tx['dst'], 16)
                        and src_a['ns'] <= src_b['ns'] <= dst['ns'] <= tx['ns']):
                    tx.update(arm_numbers=numbers, dst_axi=dst['axi'])
            transfers.append(tx)
    return dict(mtg_irq_log=mtg, vph_arms=inputs, mix_arms=arms, mix_completions=transfers)


def reg_of(addr):
    """Return the port, channel and byte offset in the AIF page, if any."""
    base = addr & ~4095
    if base not in PORTS:
        return None
    offset = addr - base
    if offset < 0x20:
        return base, None, offset
    if offset < 0x200:
        return None
    channel, register = divmod(offset - 0x200, 0x80)
    if channel not in PORTS[base]:
        return None
    return base, channel, register


def panel(folder):
    result = audit(folder)
    result.update(parse_mix(lines(folder/'exceptions.log')))
    markers = {}
    for line in lines(folder/'blocks.tsv'):
        v = line.split()
        if len(v) == 4 and v[3] in CP_MARKERS:
            markers.setdefault(v[3] + '_' + CP_MARKERS[v[3]],
                               dict(ms=int(v[0]), tcb=v[2], cpu=int(v[1])))
    result['cp_markers'] = markers
    commands, arm_receipts, lists, paints = [], [], [], []
    for line in lines(folder/'exceptions.log'):
        if m := DSI.search(line):
            commands.append(dict(n=int(m[1]), dt=m[2], vc=int(m[3]), size=int(m[4]),
                                 op=m[5], arg=m[6], awake=int(m[7]), on=int(m[8]),
                                 pixel_format=m[9], controller_mode=m[10], ns=int(m[11])))
        if re.search(r'AIF arm base=f(?:42a[14]|55[456]0)000 ', line):
            arm_receipts.append(line.strip())
        if re.search(r'R5CP9 GPE[01] (?:draw=|retired=|rejected )', line):
            paints.append(line.strip())
        if m := CMF.search(line):
            fragments = m[8].split(',')
            # The #145 logger retained only 340 characters per line. Preserve
            # complete words as a partial observation, never reconstruct tails.
            truncated = (len(line.rstrip('\r\n')) == 340 and
                         (len(fragments[-1]) != 8 or len(fragments) < int(m[6])))
            if truncated and len(fragments[-1]) < 8:
                fragments.pop()
            words = [int(x, 16) for x in fragments]
            if (any(len(x) != 8 for x in fragments) or len(words) > int(m[6])
                    or (len(words) != int(m[6]) and not truncated)
                    or (int(m[4], 16) & 0x3fffffff) + 1 != int(m[6])):
                raise ValueError('inconsistent GPE word count')
            raw = struct.pack(f'<{len(words)}I', *words)
            lists.append(dict(unit=int(m[1]), n=int(m[2]), slot=int(m[3]), tag=m[4],
                              addr=m[5], words=int(m[6]), ns=int(m[7]),
                              complete=not truncated, observed_words=len(words),
                              observed_sha256=sha256(raw).hexdigest()))
    result['dsi_packets'] = commands
    result['aif_arm_log'] = arm_receipts
    result['observed_lists'] = lists
    result['gpe_receipts'] = paints
    port_values = defaultdict(dict)
    counts = Counter()
    totals = {}
    descriptors, events, doorbells, mtg = [], [], [], []
    tag = {}
    for line in lines(folder/'cp.tsv'):
        v = line.split()
        if len(v) == 7 and v[3] == 'total':
            if reg_of(int(v[4], 16)) or v[4] in ('f5500078', 'f5510078'):
                totals[v[4]] = int(v[6])
        elif len(v) == 11 and v[3] == 'ui' and v[-1] == 'W' and v[-2] == '4':
            if v[4] not in ('54c912', '54c920'):
                continue
            address = int(v[5], 16)
            val = int(v[6], 16)
            # Only match logged halves of the same 8-byte entry and task.
            key = (v[2], address & ~7, v[8])
            if v[4] == '54c912' and address % 8 == 0:
                tag[key] = val
            if v[4] == '54c920' and address % 8 == 4 and key in tag:
                header = tag.pop(key)
                descriptors.append(dict(ms=int(v[0]), tcb=v[2], host_us=int(v[7]),
                                        entry=f'{address-4:x}', tag=f'{header:x}',
                                        addr=f'{val << 2:x}', words=(header & 0x3fffffff)+1))
        elif len(v) >= 9 and v[3] == 'W':
            if int(v[5], 16) in MTG_REGS:
                mtg.append(dict(ms=int(v[0]), tcb=v[2], pc=v[4], addr=v[5], value=v[6]))
            hit = reg_of(int(v[5], 16))
            if not hit and v[5] not in ('f5500078', 'f5510078'):
                continue
            counts[v[5]] += 1
            if not hit:
                doorbells.append(dict(ms=int(v[0]), tcb=v[2], port=v[5], value=v[6]))
                continue
            base, channel, off = hit
            port = f'{base:x}' + (f'.{channel}' if channel is not None else '')
            if off == 0 and (channel is None or int(v[6], 16) & 1):
                events.append(dict(ms=int(v[0]), tcb=v[2], pc=v[4], port=port,
                                   kind='w1c' if channel is None else 'start', value=v[6]))
            if channel is not None and off in (0, 0xc, 0x18, 0x20, 0x24, 0x28, 0x2c):
                port_values[port][f'{off:02x}'] = v[6]
    result.update(gpe_descriptors=descriptors, gpe_doorbells=doorbells,
                  sampled_mtg_writes=mtg,
                  sampled_port_events=events, last_sampled_writes=dict(port_values),
                  unobserved_write_counts={k: n-counts[k] for k, n in totals.items()
                                           if n > counts[k]})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('groups', nargs='+', help='run IDs or explicit archived run directories')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    for group in args.groups:
        row = panel(load_run(group))
        if args.json:
            print(json.dumps(row, sort_keys=True, separators=(',', ':')))
            continue
        print(row['run'], 'AP submissions', len(row['transfers']), 'archives', len(row['archived_layers']),
              'DSI commands', len(row['dsi_packets']), 'latest', row['dsi_packets'][-1:])
        print('  CP GPE sampled words', [item['words'] for item in row['gpe_descriptors'][:16]],
              'sampled doorbells', len(row['gpe_doorbells']))
        print('  CP observed', ' '.join(row['cp_markers']))
        print('  VFXMIX observed arms', len(row['mix_arms']), 'completions', len(row['mix_completions']),
              'VPH observed arms', len(row['vph_arms']))
        print('  AIF sampled writes', row['last_sampled_writes'])
        print('  AIF sampled events', len(row['sampled_port_events']),
              'unsampled writes', sum(row['unobserved_write_counts'].values()))
        print('  first errors', row['device_errors'][:2])


if __name__ == '__main__':
    main()
