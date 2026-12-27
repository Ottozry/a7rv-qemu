"""Cross-check active ADC against its previous gate and the manual P2S trace.

This does not derive or calibrate sensor gain. It only matches the stock
main-channel shift, hardware latch, and the next available readout.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

from sensor_input import parse_adc
PEER = Path(__file__).resolve().parents[2]
OUT = PEER/'proof'/'v9c'/'irq'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(n):
    (run,) = tuple((PEER/'v9c'/'runs').glob(f'{n}-*'))
    manual = (PEER/'proof'/'v9c'/'manual'/f'{n}-imager.json').read_bytes()
    imager = json.loads(manual)
    log = (run/'exceptions.log').read_bytes()
    if (imager['run']!=run.name or imager['sha256']['exceptions.log']!=sha(log)
        or imager['sha256']['cp.tsv']!=sha((run/'cp.tsv').read_bytes())):
        raise ValueError('P2S and CP trace provenance mismatch')
    text = log.decode(errors='replace')
    adc = parse_adc(text)
    packets = {p['tx']:p for p in imager['packets']}
    if len(packets)!=len(imager['packets']):
        raise ValueError('Duplicate P2S tx')
    gates = {}
    for line in text.splitlines():
        if 'R5CP9 GATE frame=' not in line:
            continue
        data=dict(re.findall(r'(\w+)=([^\s]+)',line))
        g={k:int(v,16 if k=='conv' else 10) for k,v in data.items()}
        if g['frame'] in gates:
            raise ValueError('Duplicate latch frame')
        gates[g['frame']]=g
    if not gates or not adc:
        raise ValueError('No GATE/ADC records')
    rows=[]
    for frame,q in sorted(adc.items()):
        row=dict(frame=frame,adc=q)
        rows.append(row)
        if q is None or not q['valid']:
            continue
        g=gates.get(int(q['staged']))
        p=packets.get(int(q['tx']))
        if not g or not p:
            continue
        row['gate'] = g
        row['tx'] = p['tx']
        m=p['main']
        row['matched_registers'] = bool(p['time_ns']<=g['time'] and
            p['sgc_h']==g['H'] and p['sgc_v']==g['V'] and
            m['agd0']==m['agd1']==g['agd'] and m['mconv']==(g['conv']&1) and
            all(m[k]==g[k] for k in ('shr','svr','spl')))
        row['matches_stock_request'] = bool(p['svr_predicts_slot'] and
            p['exp'].get('wire_matches') and p['exp'].get('packer_matches') and
            p['exp'].get('shadow_matches'))
        row['gain_request_seen'] = bool(p['gain'].get('wire_matches') and
                                       p['gain'].get('shadow_matches'))
        row['active_gate'] = (q['staged_ok'] and row['matched_registers'] and
                              row['matches_stock_request'])
    counts = dict(adc=len(rows),valid=sum(bool(r['adc'] and r['adc']['valid']) for r in rows),
                  prior_gate=sum(bool(r['adc'] and r['adc']['valid'] and r['adc']['staged_ok']) for r in rows),
                  matched_registers=sum(bool(r.get('matched_registers')) for r in rows),
                  active_gate=sum(bool(r.get('active_gate')) for r in rows),
                  with_gain_request=sum(bool(r.get('active_gate') and r.get('gain_request_seen')) for r in rows))
    return dict(run=run.name,hashes={'exceptions.log':sha(log),'manual':sha(manual)},
                counts=counts,rows=rows,
                limit='No physical gain calibration or proof of AP command use.')


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('runs',nargs='+',type=int)
    p.add_argument('--write',action='store_true')
    args=p.parse_args()
    for n in args.runs:
        report=check(n)
        print(report['run'],json.dumps(report['counts']))
        if args.write:
            (OUT/f'adc-{n}.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
