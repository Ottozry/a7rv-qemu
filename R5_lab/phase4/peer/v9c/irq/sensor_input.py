"""Offline optical model for the CP-local sensor, used by IDT and YDET.
Reconstruct a frame from incident irradiance and the logged, already
latched ADC parameters. Never infer a missing response from AE controls.
"""
from __future__ import annotations
import re
from bisect import bisect_left, insort
import numpy as np

LEGAL = re.compile(r'(?:^|\s)R5CP9 ADC frame=')


def parse_adc(text):
    """Index the actual readout frame, not the newest staged registers."""
    records, duplicates, gates, gate_frames = {}, set(), {}, []
    for line in text.splitlines():
        if 'R5CP9 GATE frame=' in line:
            v = dict(re.findall(r'(\w+)=([^\s]+)',line))
            k = int(v['frame'])
            if k not in gates:
                insort(gate_frames,k)
            gates[k] = None if k in gates else v
        if not LEGAL.search(line):
            continue
        values = dict(re.findall(r'(\w+)=([^\s]+)',line))
        try:
            f = {k:int(values[k],10) for k in
                 ('frame','valid','q16','lux_q12','pan','host_us')}
            for k in ('tx','staged','lines','ns','agd','time'):
                f[k]=values[k]
        except (KeyError,ValueError) as exc:
            raise ValueError('Incomplete ADC record') from exc
        if (f['frame']<0 or f['valid'] not in (0,1) or not 0<=f['lux_q12']<=16384
                or not 0<=f['q16']<2**32 or not 0<=f['pan']<=160):
            raise ValueError('Unsupported ADC range')
        n=f['frame']
        if n in records:
            duplicates.add(n)
        prior = int(f['staged'])
        gate = gates.get(prior)
        # GATE immediately preceding the logged ADC line is for a future
        # readout. Match only the last earlier active readout, allowing
        # skipped VD numbers but never substituting the current setting.
        j = bisect_left(gate_frames,n)
        f['staged_ok'] = bool(gate and j and prior<n and prior==gate_frames[j-1] and
            int(gate['host_us'])<=f['host_us'] and int(gate['ok'])==f['valid'] and
            all(int(gate[k])==int(f[k]) for k in ('tx','lines','ns','agd','q16')))
        records[n]=f
    for n in duplicates:
        records[n]=None
    return records


def select_adc(records, group, frame, before):
    """No silent legacy fallback after the sensor model transition."""
    if group < 163 and not records:
        return dict(frame=frame,pan=(32-abs(frame%64-32))*5,
                    valid=1,lux_q12=4096,q16=65536,legacy=True)
    p = records.get(frame)
    if not p or p['host_us']>before:
        return None
    return p


def readings(scene, adc):
    """Two independent round-to-nearest stages, no pre-ADC clipping."""
    if adc is None:
        return None
    if not adc['valid']:
        return np.zeros((904,1568),dtype=np.uint16)
    pan = adc['pan']
    e = scene[:,pan:pan+1568]
    if e.shape != (904,1568) or e.max()>4095:
        raise ValueError('Invalid linear12 source')
    if adc['lux_q12']==4096 and adc['q16']==65536:
        return e
    raw = np.arange(4096,dtype=np.uint64)
    energy = (raw*adc['lux_q12'] + 2048) >> 12
    value = (energy*adc['q16'] + 32768) >> 16
    lut = np.minimum(value,4095).astype(np.uint16)
    return lut[e]


def test():
    frame = 73
    before = 10000
    # A newer staged transaction must never replace the active readout.
    line = ('R5CP9 GATE frame=71 tx=8 ok=1 lines=34 ns=991667 agd=320 q16=8192 host_us=9100\n'
            'R5CP9 GATE frame=73 tx=9 ok=1 lines=35 ns=1020833 agd=320 q16=8400 host_us=9898\n'
            'R5CP9 ADC frame=73 tx=8 staged=71 valid=1 lines=34 ns=991667 agd=320 '
            'q16=8192 lux_q12=16384 pan=160 time=200000 host_us=9900')
    records = parse_adc(line)
    p = select_adc(records,163,frame,before)
    assert p and p['tx']=='8' and p['staged']=='71' and p['staged_ok']
    assert not parse_adc(line.replace('staged=71','staged=73'))[73]['staged_ok']
    assert select_adc(records,163,frame,9000) is None
    assert select_adc(records,163,frame+1,before) is None
    assert select_adc({},163,frame,before) is None
    assert select_adc(parse_adc(line+'\n'+line),163,frame,before) is None
    assert select_adc({},162,frame,before)['pan']==45
    scene = np.fromfunction(lambda y,x:(x+1728*y)%4096, (904,1728),dtype=int).astype(np.uint16)
    for k,q in [(0,1),(16384,8192),(4096,65536),(5555,37777),
                (3000,144444),(16384,2**32-1)]:
        lut = np.array([min(4095,(((e*k+2048)//4096)*q+32768)//65536)
                        for e in range(4096)])
        actual=readings(scene,dict(p,lux_q12=k,q16=q))
        assert np.array_equal(actual,lut[scene[:,160:]])
    assert not np.any(readings(scene,dict(p,valid=0)))
    print('ADC PASS 6 scales including saturated input, invalid gate, missing and duplicate records')


if __name__=='__main__':
    test()
