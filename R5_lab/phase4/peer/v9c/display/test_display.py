"""Offline checks. No firmware execution. Run with python -B test_display.py."""
import re
import struct
import unittest
import numpy as np
from hashlib import sha256
from pathlib import Path

import audit
import glyphs
import phase
import power_menu
import readstart
import refresh
import restore
import tv_pixels
from panel import axi_addr, panel, parse_mix, reg_of
from scan import cleared_dst, scan

HERE = Path(__file__).resolve().parent


class Formats(unittest.TestCase):
    def test_bounds(self):
        self.assertRaises(ValueError, audit.packet, bytes(0x13ffff))
        self.assertRaises(ValueError, audit.packet, bytes(0x140000))
        self.assertRaises(ValueError, audit.delta, b'', b'')
        self.assertEqual(reg_of(0xf55403a0), (0xf5540000, 3, 0x20))
        self.assertEqual(reg_of(0xf42a1498), (0xf42a1000, 5, 0x18))
        self.assertIsNone(reg_of(0xf42a1520))
        self.assertEqual(axi_addr('3fe', '8f2000'), axi_addr('300', 'fe8f2000'))
        self.assertEqual(axi_addr('1', '1000000'), '2000000')

    def test_ui_sites(self):
        images = list(audit.PEER.parents[2].glob('*_A7R5_4.00/fs/nflasha15/lib/appFw.so'))
        if not images:
            self.skipTest('original AP image unavailable')
        self.assertEqual(len(images), 1)
        data = images[0].read_bytes()
        self.assertEqual(sha256(data).hexdigest(),
                         '41bd8f4cda1f44c7038912837737e1ce6a650065f2108061ada30e5c7f9ce7c7')
        for name, count in [('ui-sites.inc', 7), ('ui-more.inc', 21)]:
            sites = re.findall(r'\{(0x\w+),(\d+),"([^"]+)",\{([^}]+)\}', (HERE/name).read_text())
            self.assertEqual(len(sites), count)
            for address, n, label, words in sites:
                pc = int(address, 16)
                payload = struct.pack('<'+n+'I', *(int(x, 16) for x in words.split(',')))
                offsets = [m.start() for m in re.finditer(re.escape(payload), data)
                           if m.start() % 4096 == pc % 4096]
                self.assertEqual(offsets, [pc], label)

    def test_cpir_header(self):
        from sys import path
        path.insert(0, str(audit.PEER))
        try:
            from v9.factory9 import _bus_field, _extent, factory
            img = next(audit.PEER.parents[2].glob('*_A7R5_4.00/fs/nflasha8/cpImg.dat'))
        except StopIteration:
            self.skipTest('CPIR or BK4 unavailable')
        finally:
            path.pop(0)
        records = factory()
        cp = records[(_extent(records)+4095) & ~4095:]
        bus = _bus_field(cp, 0x191)
        size = _bus_field(cp, 0x192)
        self.assertEqual((_bus_field(cp, 0x7b)+_bus_field(cp, 0x92), bus, size),
                         (0x809179000, 0x809179000, 0x300000))
        data = img.read_bytes()
        self.assertEqual(sha256(data).hexdigest(),
                         '3b1ecf5bd0ee8359eb9c592a2802967b8f3427b89e1715fb286c82cb8071b098')
        self.assertLessEqual(len(data), size)
        self.assertEqual(struct.unpack_from('<4s6I', data), (b'CPIR',1,len(data),28,20,668,20))
        cursor = (28+20*668+31) & ~31
        self.assertEqual(cursor, 0x3460)
        for i in range(668):
            n, w, h = struct.unpack_from('<IHH', data, 28+i*20)
            self.assertGreaterEqual(n, 2*w*h)
            cursor += n
        self.assertEqual(cursor, len(data))
        self.assertEqual(bus-0x800000000+cursor, 0x9321980)

    def test_alpha_rounding(self):
        self.assertEqual(cleared_dst(0xffff), 0xffff)
        self.assertEqual(cleared_dst(0xfff0), 0)
        self.assertEqual(cleared_dst(0xf808), 0x8408)

    def test_adc_saturation_and_staging(self):
        light=np.array([0,1,15,16,1024,2048,4095],np.uint16)
        a=dict(valid=1,lux_q12=16384,q16=16384)
        # 4x light and 1/4 integration must preserve even the highlights.
        self.assertTrue(np.array_equal(light,restore.adc_code(light,a)))
        a['q16']=0xffffffff
        self.assertEqual(restore.adc_code(light,a).tolist(),[0]+[4095]*6)
        a['valid']=0
        self.assertFalse(restore.adc_code(light,a).any())
        a.update(valid=1,lux_q12=2048,q16=32768)
        self.assertEqual(restore.adc_code(light,a).tolist(),[0,1,4,4,256,512,1024])
        gate='R5CP9 GATE frame=10 tx=3 ok=1 lines=20 ns=83 agd=20 q16=99 time=4 host_us=56'
        adc=('R5CP9 ADC frame=12 tx=3 staged=10 valid=1 lines=20 ns=83 agd=20 '
             'q16=99 lux_q12=4000 pan=160 time=7 host_us=65')
        dma='R5CP9 DSTLV frame=12 time=8 host_us=66'
        log='\n'.join([gate,adc,dma])
        self.assertEqual(restore.adc_index(log,True)[12]['staged'],10)
        for changed in [dma,'\n'.join([adc,dma]),log+'\n'+adc,log.replace('ok=1','ok=0'),
                        log.replace('pan=160','pan=161'),log.replace('4000','16385'),
                        log.replace('time=8','time=6'),log.replace('staged=10','staged=12')]:
            self.assertRaises(ValueError,restore.adc_index,changed,True)

    def test_power_menu_table_and_real_controls(self):
        from glob import glob
        rows=power_menu.reference()['options']
        self.assertEqual([r['label'] for r in rows],['1 Min','5 Min','30 Min'])
        self.assertEqual([r['next_screen'] for r in rows],['0x4cf','0x4cf','0x442'])
        self.assertEqual(power_menu.BUTTONS,'mluuuuuurdeuuueuem')
        # Old saved raw pages are control geometry references only.
        frames=(13,16,19,20,33,34,35,36,38,39,40,41,42,43,45,47,48)
        for n,expected in zip(frames,power_menu.STEPS[1:],strict=True):
            files=glob(str(audit.PEER/'runs'/'powerpage'/'frames'/f'{n:03d}-*.raw'))
            if not files:
                self.skipTest('older menu geometry unavailable')
            row=power_menu.inspect(Path(files[0]).read_bytes())
            self.assertEqual((row['category'],*row['focus']),expected)
            if row['category']=='list':
                self.assertEqual(row['preselected_radio'],[5])

    def test_motion_start_and_clocks(self):
        profile=dict(stationary=False,steps='0=4096,2=8192',motion_after=2)
        samples={k:dict(pan=max(0,k-70)*5,lux_q12=4096 if k<70 else 8192,valid=1)
                 for k in range(68,75)}
        self.assertTrue(refresh.optical(samples,profile)['checked'])
        samples[71]['pan']=10
        self.assertEqual(refresh.optical(samples,profile)['unexpected'],[71])
        self.assertEqual(refresh.span([{'us':10},{'us':3010}],'us'),3000)
        self.assertFalse(refresh.summarize([])['fields'])


class Traces(unittest.TestCase):
    def record(self, n):
        row = panel(audit.load_run(str(n)))
        self.assertIs(row['meta']['external_exposure'], False)
        self.assertIs(row['meta']['service_emulator'], False)
        for layer in row['archived_layers']:
            self.assertIsNotNone(layer['transfer'], layer['name'])
            self.assertIsNotNone(layer['first_matching_gpe'], layer['name'])
        return row

    def test_overlay(self):
        row = self.record(128)
        frames = row['archived_layers']
        for layer in frames[14:18]:
            self.assertEqual(layer['center_alpha_pixels'], 0)
            self.assertEqual(set(layer['widget_requests']), {'iso', 'av', 'tv'})
        self.assertEqual(frames[15]['changed_words'], 1467)
        self.assertEqual(frames[15]['inclusive_bbox'], [11, 4, 88, 25])
        self.assertFalse(row['first_block_observed']['1694ac_draw_widget'])
        self.assertTrue(row['first_block_observed']['169560_draw_widget_not_draw'])

    def test_menu(self):
        blocked = self.record(135)
        self.assertTrue(any(' menu g1 18efcf4 1 ' in x for x in blocked['ui']))
        self.assertTrue(any(' menu target 1b70fec 4cf ' in x for x in blocked['ui']))
        self.assertFalse(any(' menu open ' in x for x in blocked['ui']))
        opened = self.record(137)
        self.assertTrue(any(' menu g1 18efcf4 0 ' in x for x in opened['ui']))
        self.assertTrue(any(' menu open 1b70fa0 354 ' in x for x in opened['ui']))
        self.assertEqual(opened['pages'][-2:], ['scr0132_0001 -> rep_menu', 'rep_menu -> scr7001_1003'])
        self.assertEqual(opened['archived_layers'][-1]['inclusive_bbox'], [222, 128, 299, 149])

    def test_timer(self):
        row = self.record(140)
        self.assertEqual(row['reported_mmio_totals']['f4850114']['writes'], 7)
        samples = [int(v[3], 16) for v in row['sampled_mmio']['f4850114'] if v[1] == 'W']
        self.assertEqual([b-a for a, b in zip(samples, samples[1:4])], [0x104a]*3)
        self.assertTrue(any('0xf125006c' in v for v in row['device_errors']))

    def test_pin(self):
        row = self.record(143)
        self.assertEqual([v['op'] for v in row['dsi_packets'][16:18]], ['11', '29'])
        self.assertEqual(row['sampled_ui_values']['bafb46'], {'169905': 1})
        self.assertIn('1', row['sampled_ui_values']['16a3ec'])
        self.assertTrue(row['first_block_observed']['16a9f0_framebuffer'])
        self.assertTrue(row['first_block_observed']['1694ac_draw_widget'])
        self.assertEqual([v['words'] for v in row['gpe_descriptors']], [30, 3, 30, 33, 30, 3])

    def test_incomplete_packets(self):
        row = self.record(145)
        self.assertEqual(len(row['observed_lists']), 7)
        self.assertEqual(sum(v['complete'] for v in row['observed_lists']), 2)
        self.assertIn('bb266e_graphics_receive_failed', row['cp_markers'])
        self.assertNotIn('bb2682_graphics_reply', row['cp_markers'])
        self.assertNotIn('b70d6e_vfxmix_arm_loop', row['cp_markers'])
        self.assertIn('b98c26_osd_arm_return', row['cp_markers'])

    def test_deferred_mix_without_sync(self):
        for n in (146, 147):
            row = self.record(n)
            self.assertEqual(len(row['transfers']), 3)
            self.assertEqual(len(row['archived_layers']), 3 if n == 146 else 1)
            self.assertEqual(len(row['observed_lists']), 12)
            self.assertTrue(all(item['complete'] for item in row['observed_lists']))
            self.assertIn('bb2682_graphics_reply', row['cp_markers'])
            self.assertNotIn('bb266e_graphics_receive_failed', row['cp_markers'])
            self.assertIn('b7053e_vfxmix_deferred', row['cp_markers'])
            self.assertNotIn('b707d4_vfxmix_irq239', row['cp_markers'])
            self.assertEqual(row['mix_completions'], [])

    def test_mtg_and_shutdown(self):
        row = self.record(148)
        blank = sha256(bytes(0x96000)).hexdigest()
        # Device FNV1a hash of an all-zero 640 x 480 x 2 buffer.
        zero = f'{(2166136261 * pow(16777619, 0x96000, 1 << 32)) & 0xffffffff:08x}'
        self.assertEqual(len(row['transfers']), 21)
        self.assertEqual({item['pixel_sha256'] for item in row['transfers']}, {blank})
        self.assertEqual(len(row['archived_layers']), 1)
        self.assertEqual(row['pages'], ['scr0039_boot -> scr0039_shutdown'])
        self.assertEqual([x['op'] for x in row['dsi_packets'][-2:]], ['28', '10'])
        self.assertEqual(row['dsi_packets'][-1]['on'], 0)
        self.assertEqual(len(row['mix_arms']), 18)
        self.assertEqual(len(row['mix_completions']), 6)
        self.assertEqual(len(row['vph_arms']), 1)
        self.assertEqual(row['vph_arms'][0]['channel'], 5)
        for x in row['mix_completions']:
            self.assertEqual(x['dst_axi'], row['vph_arms'][0]['axi'])
            self.assertEqual(x['fnv32'], [zero, zero, zero])
            self.assertEqual(x['bytes'] * x['rows'], 0x96000)
            self.assertEqual(x['status'], x['enable'])
        keys = ['b707d4_vfxmix_irq239', 'b707f8_vfxmix_sync_ready', 'b70d6e_vfxmix_arm_loop',
                'b70e5a_vfxmix_dest_ack', '1f6510_panel_callback', '6a3090_panel_event_39_return',
                'b98c26_osd_arm_return', '609090_final_wait']
        times = [row['cp_markers'][key]['ms'] for key in keys]
        self.assertEqual(times, sorted(times))
        log = list(audit.lines(audit.load_run('148')/'exceptions.log'))
        gap = [l for l in log if not re.search(r'VFXMIX arm .* ch=1 n=2 ', l)]
        self.assertNotIn('dst_axi', parse_mix(gap)['mix_completions'][0])

    def test_masked_video(self):
        row = scan(audit.load_run('150'))
        pairs = [f for f in row['fields'] if 'i4' in f]
        self.assertEqual([f['field'] for f in pairs], [154,156,158,160,162,164])
        for n, f in enumerate(pairs):
            self.assertTrue(row['modes'][f['mode']]['mode_match'])
            self.assertEqual(row['retained'][f['i4']['retained']]['all_zero'], n<2)
            self.assertEqual(f['i5']['alpha']['center_alpha_nonzero'], 0 if n<2 else 110000)
        self.assertEqual(pairs[-1]['i5']['alpha_source'], 'scan_file')
        self.assertEqual(pairs[-1]['i5']['matching_premult_sha256'], ['layer-016.bin'])

    def test_ap_and_cp_display_evidence(self):
        row = scan(audit.load_run('151'))
        fields = {x['field']:x for x in row['fields']}
        for f in (150,152,154,156):
            self.assertTrue(row['modes'][fields[f]['mode']]['mode_match'])
            self.assertEqual(fields[f]['i5']['alpha']['center_alpha_nonzero'], 0)
            self.assertEqual(fields[f]['i5']['alpha_source'], 'ap_premult_fnv_candidate')
        self.assertNotIn('i5', fields[158])
        self.assertEqual(fields[170]['i5']['matching_premult_sha256'], ['layer-021.bin'])
        self.assertEqual(fields[170]['i5']['alpha_source'], 'scan_file')
        self.assertEqual(fields[170]['i5']['hash'], '0e1b974a')
        self.assertEqual(fields[220]['i5']['hash'], '0e1b974a')
        self.assertIn('546c7a_cpir_bad_magic', row['first'])
        self.assertNotIn('546cb0_cpir_magic_ok', row['first'])
        self.assertEqual(row['first']['54704e_cpirm_uninitialized']['total'], 420)
        self.assertEqual(row['first']['167e80_tv_view']['total'], 66)


class PhysicalDisplay(unittest.TestCase):
    def test_trace_only_is_not_a_still(self):
        doc=glyphs.verify(audit.load_run('152'))
        rows=[r for r in doc['fields'] if r['tv']]
        self.assertEqual([r['lcd'] for r in rows], list(range(34,39)))
        self.assertTrue(all(r['proof']=='trace_candidate' and 'lcd_file' not in r for r in rows))

    def test_cp_only_digits_and_opaque_menu(self):
        doc=glyphs.verify(audit.load_run('154'))
        rows={r['lcd']:r for r in doc['fields']}
        self.assertEqual([rows[n]['opaque_checked'] for n in (34,35,36,37,38,43)],
                         [6333,6333,5147,5147,5121,5121])
        self.assertEqual([rows[n]['tv'] for n in (34,36,38,43)],
                         ['1/160','1/8 highlighted','1/6 highlighted','1/6'])
        for i in (39,40,41,42):
            self.assertNotIn(i,rows)
        for n in (34,35,36,37,38,43):
            self.assertEqual(rows[n]['proof'],'opaque_match')
            self.assertEqual(rows[n]['opaque_different'],0)

    def test_idle_parameter_path(self):
        params=glyphs.verify(audit.load_run('155'))['parameters']
        tv=[v for v in params if v.get('pc')=='6212ce']
        self.assertEqual([r['value']for r in tv],[160,8,6])
        self.assertTrue(all(r['prior_write']['pc']=='62cfde' and r['us']>r['prior_write']['us']
                            for r in tv))
        self.assertEqual([p['packed'] for p in params if p['via']=='AP_consume_200e0006'],
                         ['00060001'])

    def test_manual_digits(self):
        for i,channels in ((159,(38,40)),(160,(37,39)),(162,(35,36))):
            rows={r['lcd']:r for r in glyphs.verify(audit.load_run(str(i)))['fields']}
            for n,d,t in zip(channels,(250,320),(2737,2663)):
                self.assertEqual(rows[n]['tv'].split()[0],f'1/{d}')
                self.assertEqual(rows[n]['tv_opaque_checked'],t)
                self.assertEqual(rows[n]['tv_opaque_different'],0)
                self.assertEqual(rows[n]['proof'],'opaque_match')
        for i,channels in ((161,(34,35,47)),(162,(32,34,45))):
            rows={r['lcd']:r for r in glyphs.verify(audit.load_run(str(i)))['fields']}
            for n,d,t in zip(channels,('1/2500','1/3200 highlighted','1/320'),(3423,3349,2663)):
                self.assertEqual(rows[n]['tv'],d)
                self.assertEqual(rows[n]['tv_opaque_checked'],t)
                self.assertEqual(rows[n]['tv_opaque_different'],0)
                self.assertEqual(rows[n]['proof'],'opaque_match')

    def test_vdf_pending(self):
        doc=readstart.verify(audit.load_run('155'))
        self.assertEqual(doc['summary'],{'12,4':22,'0,2,6,4,5,1':12,'unsampled':88})
        self.assertEqual(doc['first']['4c00d8']['total'],123)
        self.assertEqual(doc['first']['4c0164']['total'],117)
        for n,k in ((157,18),(158,16)):
            doc=readstart.verify(audit.load_run(str(n)))
            self.assertEqual(len(doc['requests']),1)  # overlapping probes
            q=doc['requests'][0]
            self.assertEqual(q['sequence_checks'],{'1':k})
            self.assertEqual(q['reply_branch_us'],[])
            self.assertNotIn('cp_send',q['rpc'])
            self.assertTrue(all(e['armed_at'] and not e['checked_at'] and
                                not e['cleared_at'] for e in q['devices'].values()))

    def test_vdf_ack_of_previous_pin(self):
        req,=readstart.verify(audit.load_run('159'))['requests']
        panel=req['devices']['panel']
        self.assertEqual(panel['last_yc_before']['addr'],panel['update_before_check']['addr'])
        self.assertNotEqual(panel['first_yc_after']['addr'],panel['update_before_check']['addr'])
        t=[req['rpc']['cp_read'],req['command_us'],panel['armed_at'],
           panel['update_before_check']['us'],panel['checked_at'],panel['cleared_at'],
           panel['notification'],req['reply_branch_us'][0],req['rpc']['cp_send'],
           req['rpc']['ap_read'],req['rpc']['ap_free'],panel['first_yc_after']['us']]
        self.assertEqual(t,sorted(set(t)))
        self.assertIsNone(req['devices']['hdmi']['cleared_at'])
        self.assertEqual(req['rpc']['cp_seq'],10069)

    def test_overlap_and_clock(self):
        doc=phase.verify(audit.load_run('160'))
        self.assertTrue(doc['mode']['cold_mode'])
        self.assertEqual(doc['mode']['ticks_54mhz'],1260*715)
        self.assertEqual(doc['mode']['panel_offset_ns'],3537000)
        self.assertEqual(doc['summary']['matched'],26)
        self.assertEqual(doc['summary']['reads_before_same_bank_completion'],13)
        self.assertEqual(doc['summary']['lead_range_ns'],[10145069,10380114])
        self.assertEqual(doc['summary']['blocked'],2)
        self.assertFalse(restore.key_path(audit.load_run('160'))['round_trip'])

    def test_menu_only_and_reordered_returns(self):
        row=restore.verify(audit.load_run('154'))
        result=row['result']
        self.assertTrue(result['button_page_roundtrip'])
        self.assertEqual(result['lcd_menu'],[39,40])
        self.assertEqual(result['lcd_return'],43)
        self.assertEqual(result['before'],[30,31,32])
        self.assertEqual(result['after_distinct_center'],1)
        self.assertEqual(result['after'],[])
        self.assertFalse(row['display_witness'])
        row=restore.verify(audit.load_run('161'))
        result=row['result']
        self.assertTrue(result['button_page_roundtrip'])
        self.assertEqual(result['lcd_return'],47)
        self.assertEqual(result['after_distinct_center'],8)
        self.assertIn(53,result['blank_after'])
        self.assertIn(49,result['out_of_order_after'])
        self.assertFalse(row['display_witness'])

    def test_phased_menu_recovery(self):
        folder=audit.load_run('162')
        row=restore.verify(folder)
        self.assertTrue(row['display_witness'])
        result=row['result']
        self.assertEqual(result['before'],[26,27,28])
        self.assertEqual(result['lcd_menu'],[38])
        self.assertEqual(result['lcd_return'],45)
        self.assertEqual(result['after'],[46,48,50])
        self.assertEqual(result['blank_after'],[])
        self.assertEqual(result['out_of_order_after'],[])
        timing=phase.verify(folder)
        self.assertEqual(timing['ordering'],dict(observed=60,unique=32,regressions=[],
                                                    latched=30,latch_errors=[],faults=[]))
        s=timing['summary']
        self.assertEqual((s['fields'],s['matched'],s['zero'],s['reads_before_same_bank_completion']),
                         (60,60,0,0))
        delay=((900900+0x2ea16)*1000+53)//54
        for scan in timing['scans']:
            self.assertLessEqual(abs(scan['phase_ns']-delay),1)
            if 'latch' in scan:
                self.assertEqual(scan['latch']['delay_ns'],delay)

    def test_adc_reaches_panel(self):
        row=restore.verify(audit.load_run('163'))
        self.assertTrue(row['display_witness'])
        self.assertEqual(row['result']['before'],[28,29,30])
        self.assertEqual(row['result']['after'],[48,50,52])
        self.assertEqual(row['timing']['matched'],71)
        self.assertEqual(row['timing']['reads_before_same_bank_completion'],0)
        samples={x['frame']:x['adc'] for x in row['pairs']}
        self.assertEqual(len(samples),19)
        scenes={f['n']:f for f in row['lcd'] if f.get('scene')}
        self.assertEqual(len(scenes),28)
        for n,src,tx,q16,mean in ((38,79,23,63727,57.819271),(40,81,25,50459,45.837016)):
            self.assertEqual(scenes[n]['source_frame'],src)
            self.assertEqual(scenes[n]['center_different'],0)
            self.assertEqual(scenes[n]['center_mean'],mean)
            self.assertEqual([samples[src][k] for k in ('staged','tx','q16')],[src-2,tx,q16])

    def test_menu_actual_scan_excludes_earlier_layer(self):
        folder=audit.load_run('163')
        # n41 is the retained AP layer 25. The similar layer 24 is n42.
        pairs=[]
        for number in (24,25,26):
            file=f'layer-{number:03d}.bin'
            data=audit.packet((folder/file).read_bytes())[1]
            pairs.append(dict(key_us=103522837,matched=True,layer=file,sha256=sha256(data).hexdigest()))
        rows=[]
        for n,stamp in ((41,98823231),(42,99723087)):
            file=f'lcd-{n:06d}.bin'
            blob=(folder/file).read_bytes()
            rows.append(dict(n=n,us=stamp,live=1,mode=True,i5={},file=file,open=0,
                             sha256=sha256(blob).hexdigest()))
        for observed,expected in zip(pairs,([42],[41],[]),strict=True):
            probes=[dict(key_us=97576925,matched=False) for _ in power_menu.STEPS]
            probes[-1]=observed
            proof=dict(observations=probes,checked=False)
            power_menu.panel_matches(folder,proof,rows)
            self.assertEqual(observed['lcd'],expected)
            self.assertEqual(observed['opaque_samples'],698368)
            self.assertFalse(proof['lcd_timer_complete'])

    def test_retained_cpir_beyond_sampled_draws(self):
        folder=audit.load_run('166')
        bank=tv_pixels.masks(*glyphs.stock())
        for n,text,count in [(32,'1/320',2663),(44,'1/800',2824),(51,'1/1000',3267),
                             (90,'1/250',2737),(93,'1/250',2737),(94,'1/320 highlighted',2663),
                             (97,'1/320',2663),(137,'1/320',2663),(0,'1/320',2663)]:
            raw=(folder/f'lcd-{n:06d}.bin').read_bytes()
            evidence=tv_pixels.match_tv(raw,bank)
            self.assertEqual(evidence['tv'],text)
            self.assertEqual(evidence['tv_opaque_checked'],count)
            self.assertEqual(evidence['tv_opaque_different'],0)
        self.assertIsNone(tv_pixels.match_tv((folder/'lcd-000128.bin').read_bytes(),bank))
        # Corrupt one opaque pixel in an in-memory copy of a middle glyph.
        raw=bytearray((folder/'lcd-000093.bin').read_bytes())
        y,x,_=bank[105][73]
        raw[(1024*y[0]+x[0])*3]^=1
        self.assertIsNone(tv_pixels.match_tv(raw,bank))

    def test_stock_power_menu(self):
        row=restore.key_path(audit.load_run('166'))
        self.assertTrue(row['round_trip'])
        route=row['power_menu']
        self.assertTrue(route['checked'])
        self.assertEqual(route['pages'],power_menu.ROUTE)
        self.assertTrue(route['changed_value'])
        self.assertEqual([a['channel'] for a in route['observations']],['test']*18)
        self.assertEqual([a['code'] for a in route['observations']],
                         [f'{power_menu.UI_KEY[k]:08x}' for k in power_menu.BUTTONS])
        self.assertEqual([x['focus'] for x in route['observations'][11:15]],
                         [[296,342],[246,292],[196,242],[146,192]])


if __name__ == '__main__':
    unittest.main(verbosity=2)
