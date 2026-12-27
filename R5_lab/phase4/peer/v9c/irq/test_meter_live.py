"""Negative controls on archived #164/#165, no guest or log edits."""
import json
from unittest.mock import patch
import numpy as np

import meter_live as ml


def check():
    past=ml.review(164)
    assert past['summary']['fresh_published']==6
    assert past['summary']['retained_published']==35
    run,=ml.ROOT.glob('165-*')
    log=(run/'exceptions.log').read_text(errors='replace')
    live,bus=ml.parse_cp((run/'cp.tsv').read_bytes())
    assert not live
    info=json.loads((run/'result.json').read_bytes())
    data=(ml.PEER/'v9c'/'stimuli'/(info['target']+'.u12')).read_bytes()
    assert ml.sha(data)==info['target']
    scene=np.frombuffer(data,'<u2').reshape(904,1728)
    cache={}
    original=ml.physical

    def physical(scene,q):
        key=(q['frame'],q['q16'],q['lux_q12'],q['pan'])
        if key not in cache:
            cache[key]=original(scene,q)
        return cache[key]

    def published(r):
        return {v['frame'] for v in r['rows'] if v.get('published') and v['state']=='fresh'}

    with patch.object(ml,'physical',physical):
        baseline=ml.trace(log,bus,False,scene,165)
        full=published(baseline)
        assert full==set(range(69,76))|set(range(77,146,2))
        assert baseline['summary']['retained_published']==0
        r=baseline['rows']
        i=next(j for j,v in enumerate(r) if v.get('frame')==91)
        lo,hi=r[i-1]['post_us'],r[i+1]['post_us']
        src=r[i]
        tests=[
            ('no cmd4',0x776d30),('no status after POST',0x775de8),
            ('no center sum DMA read',0x5f51f4),('no selector',0x82d426),
            ('no 64-bit sum/mean',0x32b87a),('no center crop',0x86d418),
            ('no AE write',0x859b94),('no control read',0x855416),
            ('no final comparison',0x30e454)]
        for label,pc in tests:
            t=src['post_us'] if pc!=0x776d30 else src['cmd_us'][0]
            smaller=[m for m in bus if not (t<=m.us<hi and m.pc==pc)]
            assert len(smaller)<len(bus),label
            report=ml.trace(log,smaller,False,scene,165)
            assert published(report)==full-{91},label
        for token in ('IDT captured frame=91 ','GATE frame=89 ','ADC frame=91 ',
                      'GRID done=1 frame=91 '):
            smaller='\n'.join(x for x in log.splitlines() if token not in x)
            assert len(smaller.splitlines())+1==len(log.splitlines()),token
            report=ml.trace(smaller,bus,False,scene,165)
            assert published(report)==full-{91},token
        # A live series without its descriptor writes cannot borrow
        # historical drive events or assume the latest matching slot.
        assert not published(ml.trace(log,bus,True,scene,165))
        # No observation of a newer valid slot is evidence that the
        # previously published one has been overwritten.
        current=[m for m in bus if lo<=m.us<hi and m.pc==0x82d426]
        assert len(current)==2 and current[-1].value!=current[0].value
    print('PASS #164 fresh 6 retained 35, #165 fresh 42 retained 0, 14 missing-evidence controls')


if __name__=='__main__':
    check()
