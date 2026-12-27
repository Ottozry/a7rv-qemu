"""Offline CP4 traces from SyncYCOut to VDF and VPH. No guest execution.

Run in phase4/peer with python -X utf8 -B v9c/irq/panel_trace.py [run-number ...].
Without numbers, verify the archived baseline report. --write updates that report.
The report deliberately separates observed data values, first block sightings,
and branch/table predictions. A repeated pointer is not a frame identifier.
"""
import argparse
import hashlib
import json
import re
import struct
from collections import Counter
from pathlib import Path

from dstlv_trace import BASE, IMAGE, PEER, SHA

OUT = PEER / 'proof/v9c/irq/panel.json'
RUNS = range(135, 148)
TCB = {
    37: 'BB_PIN_MGR', 46: 'PEI_PANEL', 49: 'PANEL', 59: 'VDF_DEV_EVF',
    60: 'VDF_DEV_HDMI', 61: 'VDF_DEV_PANEL', 62: 'VDF_PINMEM_MGR',
    63: 'VEF', 158: 'CAM_VD_SEQUENCE', 172: 'RC', 174: 'VPH',
}
# Only first-block records. The same code can be shared by several devices.
BLOCKS = {
    0x4b2168: 'rc_callback', 0x49f99a: 'rc_counter_zero',
    0x677b14: 'bb_pin_receive', 0x1d0a6a: 'bb_dimension_use',
    0x1feb5c: 'vef_path', 0x1f7454: 'vdf_type0_found',
    0x1f7558: 'vdf_type0_address', 0x1f7564: 'vdf_nonzero_address',
    0x1f75ce: 'vdf_reused_address', 0x6b1018: 'vdf_f01a2001',
    0x6a856e: 'vdf_device_receive', 0x6a8774: 'pin_processing',
    0x6aa64c: 'vdf_update_active', 0x6aaa1c: 'vdf_skip_update_driver',
    0xba70ca: 'vph_wait_flag45', 0xba70d6: 'vph_woke',
    0x5327e2: 'vph_after_boot', 0x1f45f4: 'panel_sequence_21',
    0x68586a: 'pei_first_command', 0x1d5e52: 'pei_send_90660777',
    0x5269d8: 'vph_90660777_receive', 0x526a10: 'vph_90660777_cmd1',
    0x526c4c: 'vph_90660777_store', 0x6a602c: 'panel_sequence_22',
    0x6a63f6: 'panel_finish_stop', 0x1f45fa: 'panel_sequence_11',
    0x6b5910: 'vdf_gate_on', 0x6b5906: 'vdf_gate_check_mask',
    0x6aa732: 'vdf_call_driver', 0x6ab15e: 'dev_update_yuv',
    0x1f1a28: 'vdf_build_yuv', 0x6b2a04: 'vdf_submit_yuv',
    0xb80e06: 'vph_send_22', 0x52689e: 'vph_receive_22',
    0x526950: 'vph_convert_address', 0xb82736: 'vph_candidate',
    0xb9aa56: 'vph_queue_yuv', 0xb9c224: 'vph_apply_yuv',
    0xb9b9a6: 'vph_build_yuv', 0xb9d0f8: 'vph_program_aif',
    0xb9d264: 'vph_aif_return', 0xb39be2: 'dcd_setup',
    0xb9c2ca: 'vph_mode_check', 0xb9c2d6: 'vph_mode_ok',
    0xb9c334: 'vph_mode_skip', 0xb9c372: 'vph_build_rejected',
    0xb9c32c: 'vph_dispatch_arm', 0xb9c166: 'vph_arm_table',
    0xb9c204: 'vph_lane_check', 0xb9c208: 'vph_lane_arm',
    0xb9c210: 'vph_arm_return',
}
FIELDS = {
    0x13dac4: (0, 'unit'), 0x13dac8: (4, 'image_handle'), 0x13dace: (8, 'image'),
    0x13dad6: (0x10, 'capacity'), 0x13dbbe: (0x20, 'yc'),
    0x13dbe4: (0x21, 'wordlen'), 0x13dafe: (0x2e, 'pitch'),
    0x13db02: (0x30, 'rows'), 0x13db28: (0x36, 'width'), 0x13db2e: (0x38, 'height'),
}
WATCH = {
    0x4ae3d6: 'job_address', 0x13dace: 'metadata_address', 0x66176e: 'pin_destination',
    0x661914: 'extended_destination', 0x1f74b8: 'vdf_image_handle',
    0x1f7558: 'vdf_image', 0x1f7564: 'vdf_capacity', 0x1f7582: 'vdf_saved_image',
    0x6b1064: 'pin_read_image', 0x6b1068: 'pin_send_image',
    0x1f9062: 'endpoint', 0x6a869a: 'device_read_image', 0x1f5d42: 'pin_reference',
    0x6aa662: 'device_current_image', 0x6b61ac: 'device_store_image',
    0x6b6130: 'device_keep_image', 0x1f1b5e: 'update_image',
    0x6a23d2: 'vph_desc_image', 0x6b4c14: 'vph_desc_pitch',
    0x5268ba: 'vph_read_image', 0x5268c8: 'vph_store_image',
    0x52695e: 'vph_store_axi_low32', 0xb82726: 'vph_new_image',
    0xb9d1f0: 'vph_axi_low32', 0xba002c: 'vph_route',
    0xb9d222: 'vph_pitch', 0xb9d22a: 'vph_rows', 0xb9d23e: 'vph_line',
    0xb89d08: 'vph_arm_gate', 0xb9c204: 'vph_lane_enable',
    0x52689e: 'vph_input_id', 0x5268b0: 'vph_set_new_image',
}
PORTS = {0xf42a1280, 0xf42a1380, 0xf42a1400, 0xf42a1480, 0xf42a1580,
         0xf42a4200, 0xf42a4280, 0xf42a4300}
REQUIRED = {0x24: 0xb29e42, 0x20: 0xb29e58, 0x18: 0xb29e5e}
CODEC = {0xf3c9e000: 'DSTLV0_W1', 0xf3d9e000: 'DSTLV1_W1',
         0xf42ac000: 'VPH_R4', 0xf42ad000: 'VPH_R10'}
PARAMS = {0x24: 'mode_ctrl', 0x28: 'block_size', 0x2c: 'v_line_num',
          0x54: 'bit_depth', 0x58: 'comp_rate', 0x5c: 'round_on'}


def aif_address(regs):
    """Only return an AXI address from the complete, split address register pair."""
    if not {0x18, 0x20} <= regs.keys():
        return None
    low, high = regs[0x20], regs[0x18]
    if low >> 24 or high >> 10:
        return None
    return (high << 24) | low


def image_address(axi):
    """Reverse two mapped windows. Both are shared by image and OSD buffers."""
    for cpu in (0xfe000000, 0xfe800000):
        if axi is not None and 0x300000000 + cpu <= axi < 0x300500000 + cpu:
            return axi - 0x300000000
    return None


def verify(ok, detail):
    if not ok:
        raise ValueError(detail)


def tables():
    b = IMAGE.read_bytes()
    verify(hashlib.sha256(b).hexdigest() == SHA, 'Expected the 4.00 image named in v7.boot')

    def word(a):
        return struct.unpack_from('<I', b, a - BASE)[0]

    def string(a):
        return b[a - BASE:a - BASE + 128].split(b'\0')[0].decode('ascii')

    def jump(a, i):
        return a + 2 * b[a - BASE + i]

    for n, name in TCB.items():
        verify(string(word(0xe7a478 + (n - 1) * 4)) == name, name)
    types = {}
    for a, name in ((0xce2e64, 'DevPanelCmdSetPanelOutSequencer'),
                    (0xce262c, 'DevCmdUpdateYuvPin'), (0xce39e4, 'SubsystemAccessor')):
        types[hex(a)] = string(word(word(a - 4) + 4))
        verify(name in types[hex(a)], name)
    verify(word(0xce262c + 0x20) == 0x6ab15f, 'update method')
    verify(word(0xce39e4 + 0x3ac) == 0x6b58c7, 'display state query')
    verify(word(0xce39e4 + 0x3a8) == 0x6b58b5, 'display state update')
    verify('set_vph_dcd_info' in string(0xf14e48), 'DCD method')
    verify(jump(0x1f1cf0, 4) == 0x1f1cf8, 'YC=4 DCD branch')
    verify(jump(0x4c6f7e, 7) == 0x4c6f88 and jump(0x4b4aae, 0) == 0x4b4ae6,
           'yc_type 7, yc_comp_rate 0: pitch times rows')
    verify(jump(0x1f1be6, 0) == 0x1f1c04 and jump(0x1f1be6, 1) == 0x1f1bee, 'panel/EVF')
    verify(0x526516 + 2 * (word(0x526516 + 2 * (0x22 - 1)) & 65535) == 0x52689e,
           'VPH command 22 branch')
    verify(jump(0x526a0c, 0) == 0x526a10, 'VPH command 1 branch')
    verify([word(0xce3864 + 8*i) for i in range(3)] == [0x90590819, 0x9059081a, 0x9059081b],
           'VDF device endpoints')
    ports = {}
    for port in range(0xe9, 0xf1):
        a = 0x1115490 + 12 * port
        label = string(word(0x1116ff4 + 4 * (port - 0xeb)))
        verify(label.startswith('PBL_AIC_PORT_G13_VPH_R'), label)
        ports[hex(port)] = [hex(word(a)), hex(word(a+4)), label]
    verify(ports['0xeb'][1] == '0xf42a1400' and ports['0xf0'][1] == '0xf42a4300', 'YUV ports')
    verify({int(port[1], 16) for port in ports.values()} == PORTS, 'AIF base addresses')
    verify([word(0x11195e4 + i * 4) for i in (0x1a, 0x1b)] == [0xf42ac000, 0xf42ad000],
           'DCD ports')
    for i, (base, label) in enumerate(CODEC.items()):
        port = i % 2
        if i < 2:
            a, names, prefix = 0x11198bc + 8*port, 0x11199d0 + 8*port, 'PBL_DCE_IP_'
        else:
            a, names, prefix = 0x111964c + 4*port, 0x111976c + 4*port, 'PBL_DCD_IP_'
        verify(word(a) == base and string(word(names)) == prefix + label, label)
    for a, off in zip([0xf9490e, 0xf9498b, 0xf949e0, 0xf94ae4, 0xf94b38, 0xf94e59],
                      PARAMS):
        verify('->' + PARAMS[off] in string(a), hex(a))
    windows = []
    for a in (0xcacd20, 0xcacd40):
        cpu, _, axi, size = struct.unpack_from('<4Q', b, a - BASE)
        verify(axi == cpu + 0x300000000 and size == 0x500000, 'AXI translation')
        windows.append([hex(cpu), hex(axi), hex(size)])
    return {'types': types, 'ports': ports, 'windows_cpu_axi_extent': windows}


def trace(n):
    folder, = (PEER / 'v9c/runs').glob('%d-*' % n)
    first, hits, sampled, gates, reads, metadata, recent = {}, {}, {}, [], Counter(), [], {}
    samples, counts, devices = {}, Counter(), Counter()
    config, arm_addresses, first_config = Counter(), Counter(), {}
    lane_cache, port_reads = {}, Counter()
    programmed, vfx = {}, {}
    by_source = Counter()
    codec = Counter()
    current = {}
    files = {}
    for name in ('blocks.tsv', 'cp.tsv', 'exceptions.log'):
        data = (folder / name).read_bytes()
        files[name] = hashlib.sha256(data).hexdigest()
        if name == 'blocks.tsv':
            for i, row in enumerate(data.splitlines(), 1):
                p = row.split()
                if len(p) == 4 and (pc := int(p[3], 16)) in BLOCKS:
                    first.setdefault(BLOCKS[pc], [i, int(p[0]), p[2].decode(), hex(pc)])
            continue
        if name == 'exceptions.log':
            faults = [s.decode() for s in re.findall(rb'DFAR 0x[0-9a-f]+', data)]
            continue
        for i, row in enumerate(data.splitlines(), 1):
            p = row.split()
            if len(p) < 6:
                continue
            kind = p[3]
            if kind in (b'block', b'reference'):
                pc = int(p[4], 16)
                if pc in BLOCKS:
                    dest = hits if kind == b'block' else sampled
                    key = BLOCKS[pc]
                    dest[key] = max(dest.get(key, 0), int(p[5]))
                continue
            if kind not in (b'pig_W', b'pig_R', b'image_W', b'image_R') or len(p) < 8:
                continue
            pc, addr, value = (int(x, 16) for x in p[4:7])
            tcb = p[2].decode()
            ms = int(p[0])
            rowdata = [i, ms, tcb, hex(pc), hex(addr), hex(value)]
            if pc == 0x6b58c2:
                gates.append(rowdata)
            elif pc == 0x6b58c8:
                reads['%s/%x/%x' % (tcb, addr, value)] += 1
            if pc in WATCH:
                key = WATCH[pc] + '/' + tcb
                counts[key] += 1
                if counts[key] <= 4:
                    samples.setdefault(key, []).append(rowdata)
            if kind == b'image_W' and (addr & ~4095) in CODEC and (addr & 4095) in PARAMS:
                name = CODEC[addr & ~4095] + '/' + PARAMS[addr & 4095]
                codec['%s/%x' % (name, value)] += 1
            if kind == b'pig_W' and addr in (0xf55403a0,0xf55503a0,0xf55603a0) and pc == 0xb29e58:
                vfx.setdefault(hex(value), rowdata + [int(p[7])])
            if kind == b'pig_W' and pc in FIELDS:
                offset, key = FIELDS[pc]
                ident = tcb, addr - offset
                if offset == 0:
                    current[ident] = {'line': i, 'ms': ms, 'tcb': tcb, 'record': hex(addr),
                                      'host_us': int(p[7])}
                if ident in current:
                    current[ident][key] = value
                    if all(k in current[ident] for _, k in FIELDS.values()):
                        metadata.append(current.pop(ident))
            port = addr & ~0x7f
            if kind == b'image_R' and port in PORTS:
                if addr == port:
                    port_reads['%x/%x/%x' % (port, pc, value)] += 1
                continue
            if kind == b'image_W' and port in PORTS:
                if pc == 0xb29e42:
                    recent[port] = {}
                    lane_cache[port] = {}
                if addr - port in REQUIRED or addr == port + 4 and value & (1 << 30):
                    programmed.pop(port, None)
                slot = recent.setdefault(port, {})
                source = lane_cache.setdefault(port, {})
                slot[addr - port] = value
                source[addr - port] = pc
                axi = aif_address(slot)
                cpu = image_address(axi)
                if addr == port and pc == 0xb29e6c:
                    key = '%x/%x/%s' % (port, value, hex(axi) if axi is not None else '?')
                    config[key] += 1
                    first_config.setdefault(key, rowdata)
                    if not value & 1 and all(source.get(k) == want for k, want in REQUIRED.items()):
                        programmed[port] = [i, tcb, int(p[7])]
                if addr == port and value & 1:
                    key = 'aif/' + hex(port)
                    devices[key] += 1
                    cfg = programmed.pop(port, None)
                    matched = (pc == 0xb2a114 and cfg is not None and cfg[1] == tcb and
                               cfg[2] <= int(p[7]) and cpu is not None)
                    if matched:
                        arm_addresses['%x/%x' % (port, cpu)] += 1
                        lane = {0xf42a1400: 'VPH_R4', 0xf42a4300: 'VPH_R10',
                                0xf42a1480: 'VPH_R5_OSD', 0xf42a1380: 'VPH_R3_OSD'}.get(port,'other')
                        by_source[lane] += 1
                    if devices[key] <= 4:
                        samples.setdefault(key, []).append({'arm': rowdata,
                            'host_us': int(p[7]), 'setup': cfg,
                            'split_axi': None if axi is None else hex(axi),
                            'image_pool_cpu': hex(cpu) if matched else None,
                            'observed': {hex(k): hex(v) for k, v in sorted(slot.items())}})
    shapes = Counter('%x/%d/%d/%d/%d/%d/%d' % (r['image'], r['pitch'], r['rows'], r['width'],
                     r['height'], r['yc'], r['wordlen']) for r in metadata)
    return dict(run=folder.name, sha256=files, faults=faults[-4:], first_block=first,
                block_counts_where_emitted=hits, reference_lower_bounds=sampled,
                state_writes=gates[:32], state_reads=dict(reads),
                metadata_shapes=dict(shapes), first_records=metadata[:4],
                codec_writes=dict(codec),
                config_by_port_control_axi=dict(config), first_config=first_config,
                port_reads=dict(port_reads), arms_in_mapped_windows=dict(arm_addresses),
                arms_by_source=dict(by_source), first_vfx_config=vfx,
                accesses=dict(counts), first_accesses=samples, arms=dict(devices))


def compare(runs):
    """Check classification, without inferring device reads from programming."""
    one = next(x for x in runs if x['run'].startswith('137-'))
    verify(sum(one['metadata_shapes'].values()) == 35, '137 metadata')
    verify(all(one['codec_writes']['DSTLV%d_W1/block_size/%s' % (i,b)] == 34
               for i,b in enumerate(('320','300'))), '137 DCE block size')
    for x in runs[-3:]:
        verify(x['arms_by_source'] == {'VPH_R5_OSD': 1}, 'R5 only')
        sample, = x['first_accesses']['aif/0xf42a1480']
        verify(sample['split_axi'] == '0x3fe8f2000', 'R5 mapped address')
        verify(sample['observed']['0x24'] == '0x500' and sample['observed']['0x2c'] == '0x1df',
               'R5 extent')
        verify(x['first_vfx_config']['0xfe8f2000'][-1] < sample['host_us'], 'VFX configured earlier')
        regs = {int(k,16):int(v,16) for k,v in sample['observed'].items()}
        for missing in (0x18,0x20):
            verify(aif_address({k:v for k,v in regs.items() if k != missing}) is None,
                   'partial address must not match')
    return dict(last_three='VPH_R5_OSD active, VFX address programmed earlier',
                unverified=['VFXMIX completion', 'VPH pixel reads', 'live YUV display'])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('runs', type=int, nargs='*')
    p.add_argument('--write', action='store_true')
    opt = p.parse_args()
    if opt.write and opt.runs:
        p.error('Only the fixed review can be written')
    report = dict(image_sha256=SHA, checked_tables=tables(), runs=[])
    for n in opt.runs or RUNS:
        x = trace(n)
        report['runs'].append(x)
        print(x['run'], 'complete metadata records', sum(x['metadata_shapes'].values()),
              'gates', [r[-1] for r in x['state_writes']], 'AIF', x['arms'], 'faults', x['faults'])
    if opt.runs:
        return
    report['comparison'] = compare(report['runs'])
    out = (json.dumps(report, indent=2, sort_keys=True) + '\n').encode()
    if opt.write:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_bytes(out)
    verify(OUT.read_bytes() == out, 'fixed review changed')
    print('Verified', OUT.name, hashlib.sha256(out).hexdigest())


if __name__ == '__main__':
    main()
