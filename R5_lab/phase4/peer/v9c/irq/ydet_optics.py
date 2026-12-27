"""Read-only optical cross-check for the 156 YDET linear12/pan profile.
Run python -X utf8 -B v9c/irq/ydet_optics.py 156 [--write] from peer/.
"""
import argparse
import json
import re
import struct
import numpy as np
from ydet_trace import ROOT, OUT, digest, inspect
from sensor_input import parse_adc, select_adc, readings


def compare(run):
    record = inspect(run)
    manifest = json.loads((run/'result.json').read_bytes())
    source = manifest.get('target')
    if not isinstance(source,str) or not re.fullmatch(r'[0-9a-f]{64}',source):
        raise ValueError('No linear12 stimulus')
    raw = (ROOT.parent/'stimuli'/(source+'.u12')).read_bytes()
    if digest(raw) != source or len(raw) != 1728*904*2:
        raise ValueError('Unexpected optical input')
    scene = np.frombuffer(raw,'<u2').reshape(904,1728)
    if scene.max()>4095:
        raise ValueError('Expected linear12')
    geometry = {k:int(v,16) for k,v,_ in record['active_geometry_log']}
    if geometry != dict(f3c3a018=0x20000,f3c3a01c=0x0389061f,f3c3a0d0=0x03880620):
        raise ValueError('Unsupported sensor aperture')
    # Independent floor-log formula, not the device's threshold table.
    lut = np.maximum(0, np.floor(4*np.log2(np.maximum(1,np.arange(4096))))-16).astype(int)
    checked,missing = [], []
    adc = parse_adc((run/'exceptions.log').read_text(encoding='utf-8',errors='replace'))
    group = int(run.name.split('-',1)[0])
    for r in record['frames']:
        reg = r.get('reg',{})
        if not reg.get('complete') or 'single_bank_maxlog_samples' not in r:
            continue
        n = r['frame']
        p = select_adc(adc,group,n,r['start_us'])
        if p is None:
            missing.append(n)
            continue
        x, cols, y, rows = r['x_w_y_h']
        step = 1 << r['control'][9]
        y -= geometry['f3c3a018']>>16
        if min(x,y) < 0 or x+cols>1568 or y+rows>904:
            raise ValueError('Window beyond active image')
        v = readings(scene,p)[y:y+rows, x:x+cols:step]
        bins = np.bincount(lut[v].ravel(),minlength=40)
        key = digest(struct.pack('<40I',*bins))
        checked.append(dict(frame=n,adc=p,samples=int(bins.sum()),predicted=key,
                            observed=reg['sha256'],match=key==reg['sha256'],
                            ae_flag=r.get('ae_flag'),ae_value=r.get('ae_0x869654')))
    return dict(run=run.name,source=source,input_hashes=record['hashes'],checked=checked,
                adc_missing=missing, matching=sum(int(r['match']) for r in checked),
                valid_matching=sum(bool(r['adc']['valid'] and r['match']) for r in checked),
                limit='Confirms optical consistency of the provisional profile. '
                      'No physical threshold calibration or proof of AE feedback.')


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('runs',nargs='+',type=int)
    p.add_argument('--write',action='store_true')
    args=p.parse_args()
    for n in args.runs:
        (run,)=ROOT.glob(f'{n}-*')
        r=compare(run)
        print(run.name, r['matching'], '/',len(r['checked']), 'exact 40-word vectors',
              'valid',r['valid_matching'],'missing ADC',r['adc_missing'])
        if args.write:
            (OUT/f'ydet-optics-{n}.json').write_text(json.dumps(r,indent=2)+'\n',encoding='utf-8')
