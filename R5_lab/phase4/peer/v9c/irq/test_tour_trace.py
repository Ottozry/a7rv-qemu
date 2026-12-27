"""In-memory checks based on original #165 archived samples. No guest changes."""
from collections import defaultdict
from copy import deepcopy
import json
import numpy as np

import scan_link as link
import tour_trace as tour
from sensor_input import parse_adc


def check():
    run,=tour.ROOT.glob('165-*')
    report=json.loads((tour.OUT/'scan-165.json').read_bytes())
    log=(run/'exceptions.log').read_bytes()
    assert tour.full.sha(log)==report['inputs']['exceptions.log']
    text=log.decode(errors='replace')
    adc=parse_adc(text)
    lcd=tour.display_fields(text)
    raw=(tour.full.PEER/'v9c'/'stimuli'/(report['target']+'.u12')).read_bytes()
    assert tour.full.sha(raw)==report['target']
    target=np.frombuffer(raw,'<u2').reshape(904,1728)
    _,records=link.messages(text)
    assert len(records)==len(report['scans'])==75
    # Use original timing and descriptor records. No SCAN files are re-created.
    q=next(x for x in report['scans'] if x.get('frame')==87 and x.get('file'))
    d=next(x for x in report['dst'] if x['frame']==87)
    arm=next(x for x in report['arms'] if x['line']==q['arm_line'])
    assert q['paired_bytes'] and q['arm_ok'] and q['armed_before_completion']
    assert arm['us']<d['us']<q['us'] and arm['axi']==0x3e567200
    assert link.surface(0x3e567200)==0x3e567200
    assert link.surface(0x3fe1ef000)==0xfe1ef000
    assert all(link.surface(x) is None for x in
               (0x3e567220,0xfe1ef000,0x40000000,0x3fe500000,0x3fe1ef200))

    def focus():
        fields=('field','frame','us','n','time_ns','src','stamp','arm_line','arm_ok',
                'sha256','file','paired_bytes')
        return dict(scans=[{k:q[k] for k in fields}],dst=[deepcopy(d)],arms=[deepcopy(arm)])
    present=focus()
    assert set(tour.scans(target,adc,lcd,present))=={87}
    no_lcd=dict(lcd)
    del no_lcd[q['field']]
    assert not tour.scans(target,adc,no_lcd,focus())
    no_adc=dict(adc)
    del no_adc[87]
    assert not tour.scans(target,no_adc,lcd,focus())
    assert not tour.scans(target,adc,lcd,dict(focus(),dst=[]))
    # Keeping a matching hash while moving a completion after the scan
    # or to another slot must not count as an observed live image.
    for field,value in [('us',q['us']),('time_ns',q['time_ns']),
                        ('image',0xfe1ef000)]:
        item=focus()
        item['dst'][0][field]=value
        assert not tour.scans(target,adc,lcd,item)
    # One shot R4 enable cannot be credited a second time.
    without=[a for a in report['arms'] if a['line']!=q['arm_line']]
    only=link.correlate(run,records,report['dst'],without,
                        defaultdict(list),target,adc,165)
    item=next(s for s in only if s['n']==q['n'])
    assert item['paired_bytes'] and not item.get('arm_ok')
    assert sum(bool(x.get('arm_ok')) for x in only)==74
    print('PASS #165 direct DDR, SRAM aliases, missing ADC/DMA/LCD, dual clocks, slot and one-shot arm')


if __name__=='__main__':
    check()
