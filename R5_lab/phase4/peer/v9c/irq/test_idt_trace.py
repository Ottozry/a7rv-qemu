"""In-memory negative controls for the 161 IDT analysis. No guest or log edits."""
from unittest.mock import patch

import idt_trace as trace


def check():
    run = trace.ROOT/'161-ring-sensor'
    trace.verify_abi()
    original = trace.review(run)
    if original['summary']['verified_published_frames'] != list(range(70,76)):
        raise ValueError('Unexpected baseline')
    rows, headers, geometry = trace.parse((run/'cp.tsv').read_text(encoding='utf-8'))
    frames = original['rows']
    ref = next(q for q in frames if q.get('frame')==71)
    t0, t1 = ref['cmd_us'][0], ref['post_us']
    ae = ref['ae']['read_us']
    end = next(q for q in frames if q.get('frame')==72)['post_us']
    dma = int(ref['dma'],16)
    conditions = {
        'missing cmd4': lambda r: t0<=r.us<t1 and r.pc==0x776d30,
        'missing low-halfword status':lambda r: t1<=r.us<ae and r.pc==0x775de8 and r.addr==trace.STATUS,
        'first DMA word absent':lambda r:t1<=r.us<ae and r.addr==dma and 0x5f51bc<=r.pc<0x5f5500,
        'AE pointer absent':lambda r:ae==r.us and r.pc==0x82d426,
        'AE partial 99-cell data':lambda r:ae<=r.us<end and r.pc==0x32b87a and r.addr==int(ref['slot'],16)+4,
        'missing filtered read':lambda r:ae<=r.us<end and r.pc==0x86d582 and r.addr==0x1f0f7dc,
        'missing published value':lambda r:ae<=r.us<end and r.pc==0x859b94,
    }
    for name,remove in conditions.items():
        modified = [r for r in rows if not remove(r)]
        assert len(modified)<len(rows), name
        with patch.object(trace,'parse',return_value=(modified, headers, geometry)):
            report = trace.review(run)
        verified = report['summary']['verified_published_frames']
        if 71 in verified or set(verified)-set(range(70,76)):
            raise AssertionError((name,verified))
        print(name, 'rejected')
    print('IDT 161 PASS 7 missing-evidence controls')


if __name__=='__main__':
    check()
