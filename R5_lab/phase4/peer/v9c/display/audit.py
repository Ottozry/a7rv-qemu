"""Read one archived board pair at a time. No VM or firmware library needed.

Historical AP transfer hashes bind only the pixel payload. A metadata SHA
below binds the archived header and widget descriptors from audit time.
Matching GPE hashes prove identical pixels occurred, not unique draw lineage.
No AP layer, screen identifier or VPH activity is treated as CP scanout.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import struct

PEER = Path(__file__).resolve().parents[2]
WIDTH = 640
HEIGHT = 480
LAYOUT = 0x96100
ALPHA = bytes(int((i & 15) != 0) for i in range(256))
RECEIPT = re.compile(
    r'R5_LAYER9 t=(\d+) n=(\d+) addr=(83d000000|83d140000) serial=(\d+) '
    r'saved=([01]) sha256=([0-9a-f]{64})')
GPE = re.compile(r'READBACK id=(\d+) draw=(\d+) base=([0-9a-f]+) width=640 '
                 r'height=480 stride=640 sha256=([0-9a-f]{64})')
WIDGETS = {3: 'iso', 4: 'av', 5: 'tv'}
PCS = {
    '1f4630': 'panel_sequencer', '1d5e52': 'pei_panel_send',
    '1f8df4': 'panel_infra_completion', '6adf5a': 'pin_output_info',
    '6b043a': 'cache_before_connect', '6b0446': 'connected_update',
    '6aff80': 'cache_valid', '6affbc': 'notify_cached',
    'ba70ca': 'vph_wait', 'ba2186': 'vph_sync_0', 'ba224c': 'vph_sync_1',
    'ba70d6': 'vph_resume', '529510': 'vph_config', '5296a4': 'vph_initialized',
    'b83790': 'vph_output_readback', 'b81b9e': 'panel_receive_return',
    'ba7110': 'vph_resume_2', 'ba716a': 'vph_start_tasks',
    'b88d2e': 'vph_reregistered', 'ba23dc': 'vph_compare_arm',
    '532320': 'vph_compare_callback', '53234e': 'vph_callback_400',
    '53235a': 'vph_callback_800', '532376': 'vph_callback_100',
    '532384': 'vph_callback_200', '209dc2': 'mtg_field_set_1',
    '209dc8': 'mtg_field_clear_1', 'bee5fa': 'mtg_field_set_2',
    'bee600': 'mtg_field_clear_2', '54a04c': 'no_output_when_connected',
    '54a03e': 'pending_output_when_connected', 'bafb40': 'pin_callback',
    '169904': 'update_framebuffer', '16a920': 'mix', '16a934': 'model',
    '16a9c4': 'osd', '16a9f0': 'framebuffer', '16a318': 'fb_changed',
    '169560': 'draw_widget_not_draw', '1694ac': 'draw_widget',
    '1673a8': 'draw_iso', '166534': 'draw_av', '167e80': 'draw_tv',
    '546520': 'cp_blit',
}


def packet(raw):
    if len(raw) != 0x140000:
        raise ValueError('unexpected transfer size')
    h = struct.unpack_from('<9I', raw)
    if (h[0] not in (0, 0x10000) or h[1:5] != (128, 256, 614400, LAYOUT)
            or h[7] != LAYOUT + h[5] * 88 or h[7] > len(raw)):
        raise ValueError('unexpected RGBA4444 or layout header')
    active = {}
    for p in range(LAYOUT, h[7], 88):
        key, flags, x, y, w, height = struct.unpack_from('<II4H', raw, p)
        index = key >> 16
        if key & 0xffff == 1 and index in WIDGETS and flags == 0x10001:
            active[WIDGETS[index]] = [x, y, w, height]
    frame = raw[256:LAYOUT]
    center = b''.join(frame[2*(y*WIDTH+100):2*(y*WIDTH+540)] for y in range(100, 350))
    info = dict(serial=h[8], slots=h[5], widget_requests=active,
                pixel_sha256=sha256(frame).hexdigest(), packet_sha256=sha256(raw).hexdigest(),
                center_alpha_pixels=center[::2].translate(ALPHA).count(1),
                center_sha256=sha256(center).hexdigest())
    return info, frame


def delta(previous, current):
    """Compare raw 16-bit words. Bounding box includes invisible colour changes."""
    if len(previous) != 614400 or len(current) != 614400:
        raise ValueError('unexpected frame size')
    a, b = memoryview(previous).cast('H'), memoryview(current).cast('H')
    left, top, right, bottom, count = WIDTH, HEIGHT, -1, -1, 0
    for y in range(HEIGHT):
        i = y * WIDTH
        if a[i:i+WIDTH] == b[i:i+WIDTH]:
            continue
        for x in range(WIDTH):
            if a[i+x] != b[i+x]:
                left = min(left, x)
                right = max(right, x)
                top = min(top, y)
                bottom = y
                count += 1
    return dict(changed_words=count, inclusive_bbox=[left, top, right, bottom] if count else None)


def lines(path):
    with path.open(encoding='utf8', errors='replace') as stream:
        yield from stream


def ap_layers(folder):
    receipts, gpe, transfers = {}, defaultdict(list), []
    pages, frames, actions = [], [], []
    for line in lines(folder/'ap.log'):
        if m := RECEIPT.search(line):
            header = dict(t_us=int(m[1]), n=int(m[2]), addr=m[3])
            transfers.append(dict(**header, serial=int(m[4]), saved=bool(int(m[5])),
                                  pixel_sha256=m[6]))
            # Repeated serials and hashes are possible. The archived frame
            # only attests to the transfer marked saved in this instance.
            if m[5] == '1':
                receipts[(int(m[4]), m[6])] = header
        if 'open screen:' in line:
            pages.append(line.split('open screen:', 1)[1].strip())
    for line in lines(folder/'gpe.log'):
        if m := GPE.search(line):
            gpe[m[4]].append([int(m[1]), int(m[2]), m[3]])
    for line in lines(folder/'actions.tsv'):
        values = line.rstrip().split('\t')
        if len(values) >= 3 and values[1] == 'test':
            actions.append([int(values[0]), values[2]])
    previous = previous_name = None
    for path in sorted(folder.glob('layer-*.bin')):
        layer, frame = packet(path.read_bytes())
        digest = layer['pixel_sha256']
        layer.update(name=path.name, transfer=receipts.get((layer['serial'], digest)),
                     first_matching_gpe=next(iter(gpe[digest]), None))
        if previous is not None and layer['slots'] >= 13:
            layer.update(previous_archive=previous_name, **delta(previous, frame))
        frames.append(layer)
        previous, previous_name = frame, path.name
    return dict(pages=pages, actions=actions, archived_layers=frames, transfers=transfers)


def events(folder):
    ui = []
    for line in lines(folder/'osal.tsv'):
        fields = line.split()
        if len(fields) < 6 or fields[2] not in ('ui', 'menu'):
            continue
        if fields[2] == 'menu' or fields[4] in ('0201000f', '02010010', '02050002', '02010009'):
            ui.append(line.strip())
    return ui


def cp_state(folder):
    first, counts, samples = {}, {}, defaultdict(Counter)
    observed_io, totals, vph_regs = defaultdict(list), {}, set()
    selected = {'f5410800', 'f5410a30', 'f4850048', 'f48500c0', 'f4850028',
                'f4850110', 'f4850114', 'f48500f4', 'f48500fc', 'f49300e8'}
    for line in lines(folder/'blocks.tsv'):
        f = line.split()
        if len(f) == 4 and f[3] in PCS:
            first.setdefault(f[3], dict(ms=int(f[0]), cpu=int(f[1]), tcb=f[2]))
    for line in lines(folder/'cp.tsv'):
        f = line.split()
        if len(f) < 6:
            continue
        if f[3] == 'block' and f[4] in PCS:
            counts[f[4]] = int(f[5])
        if f[3] == 'ui' and len(f) == 11:
            samples[f[4]][f[6]] += 1
        if f[3] == 'total' and len(f) == 7 and f[4] in selected:
            totals[f[4]] = dict(reads=int(f[5]), writes=int(f[6]))
        if f[3] in ('R', 'W') and len(f) >= 7:
            if f[5].startswith('f42a'):
                vph_regs.add(f[5])
            if f[5] in selected:
                observed_io[f[5]].append([int(f[0]), f[3], f[4], f[6]])
    return dict(first_block_observed={f'{p}_{name}': first.get(p) for p, name in PCS.items()},
                reported_block_totals=counts, sampled_ui_values={p: dict(c) for p, c in samples.items()},
                sampled_mmio=dict(observed_io), reported_mmio_totals=totals,
                vph_registers_seen=len(vph_regs))


def load_run(arg):
    if arg.isdigit():
        matches = list(PEER.glob(f'v9*/runs/{arg}-*'))
        if len(matches) != 1:
            raise ValueError(f'ambiguous or absent group {arg}')
        return matches[0]
    return Path(arg)


def audit(folder):
    meta = json.loads((folder/'result.json').read_text(encoding='utf8'))
    result = dict(run=folder.name, meta={k: meta.get(k) for k in
                  ('image', 'executable', 'observer', 'launcher', 'board_source',
                   'external_exposure', 'service_emulator', 'elapsed')})
    result.update(ap_layers(folder), ui=events(folder), **cp_state(folder))
    result['device_errors'] = [line.strip() for line in lines(folder/'exceptions.log')
                               if 'VPH unhandled' in line or 'VPH AIF unhandled' in line or
                               'DFAR ' in line][:24]
    result['sources'] = {n: sha256((folder/n).read_bytes()).hexdigest() for n in
                         ('actions.tsv', 'osal.tsv', 'ap.log', 'gpe.log', 'cp.tsv',
                          'blocks.tsv', 'result.json', 'exceptions.log')}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders', nargs='+', help='run IDs or explicit run folders')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    for arg in args.folders:
        run = audit(load_run(arg))
        frames = run['archived_layers']
        missing = [f['name'] for f in frames if not f['transfer'] or not f['first_matching_gpe']]
        if args.json:
            print(json.dumps(run, ensure_ascii=True, sort_keys=True, separators=(',', ':')))
        else:
            print(run['run'], 'layers', len(frames), 'missing_pixel_receipts', missing,
                  'last_page', run['pages'][-1:] or None)
            print('  MENU', [line.split()[5] for line in run['ui'] if ' menu target ' in line])
            print('  CP observed', ' '.join(k for k, v in run['first_block_observed'].items() if v))
            print('  CP sampled masks', run['sampled_ui_values'].get('54a460'))
            print('  VPH register count', run['vph_registers_seen'], 'timer writes',
                  run['reported_mmio_totals'].get('f4850114', {}).get('writes'),
                  'first errors', run['device_errors'][:2])


if __name__ == '__main__':
    main()
