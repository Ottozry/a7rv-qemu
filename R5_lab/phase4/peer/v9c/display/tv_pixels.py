"""Independent per-slot CPIR checks on retained physical LCD frames.

The GPE0 trace is rate-limited. This reader never extends a command into
unobserved fields. It compares panel pixels directly with immutable CPIR
digit masks and reports any preceding CP parameter samples separately.
There is no replay or image synthesis.
"""
from collections import defaultdict
from hashlib import sha256

import numpy as np

from glyphs import stock, BASE, TV_X, denominator


def masks(data,index):
    """Read CPIR glyphs in the measured 4.00 shutter field. Never render them."""
    result=defaultdict(dict)
    panel_x=(2*np.arange(1024)+1)*640//2048
    panel_y=(2*np.arange(682)+1)*480//1364
    for src,(number,w,h,length,fmt) in index.items():
        if number not in (209,210) and not (68<=number<78 or 110<=number<120):
            continue
        slash=number in (209,210)
        pitch=32 if slash else 24
        if (w,h,length,fmt)!=(30 if slash else 18,40,2*pitch*40,0):
            raise ValueError('unexpected CPIR shutter digit')
        words=np.frombuffer(data,'<u2',pitch*h,offset=src-BASE).reshape(h,pitch)
        yy=np.flatnonzero((panel_y>=438)&(panel_y<438+h))
        for left in (TV_X[:1] if slash else TV_X[1:]):
            xx=np.flatnonzero((panel_x>=left)&(panel_x<left+w))
            mapped=words[np.ix_(panel_y[yy]-438,panel_x[xx]-left)]
            row,col=np.where(mapped&15==15)
            if not len(row):
                raise ValueError('empty CPIR shutter mask')
            samples=mapped[row,col].astype(np.int32)
            rgb=((samples[:,None]>>[12,8,4])&15)*17
            result[left][number]=(yy[row],xx[col],rgb.astype(np.uint8))
    return result


def match_tv(raw, masks):
    """Reject partial labels, holes, mixed styles and ambiguous slot matches."""
    rgb=np.frombuffer(raw,np.uint8).reshape(682,1024,3)
    ids=[]
    samples=0
    for left in TV_X:
        hits=[(number,len(y)) for number,(y,x,value) in masks[left].items()
              if np.array_equal(rgb[y,x],value)]
        if len(hits)>1:
            return
        if not hits:
            ids.append(None)
            continue
        number,count=hits[0]
        ids.append(number)
        samples+=count
    while ids and ids[-1] is None:
        ids.pop()
    if None in ids:
        return
    value=denominator(ids)
    return dict(tv=value,tv_ids=ids,tv_opaque_checked=samples,tv_opaque_different=0) if value else None


def verify(folder, frames, cpir):
    bank=masks(*stock())
    traced={f['lcd']:f for f in cpir['retained'] if f['proof']=='opaque_match'}
    writes=[w for w in cpir['parameters'] if w.get('pc')=='6212ce' and
            w.get('prior_write',{}).get('pc')=='62cfde']
    readings=[]
    unknown=[]
    conflicts=[]
    for f in frames:
        if not f['open'] or 'file' not in f:
            continue
        blob=(folder/f['file']).read_bytes()
        if sha256(blob).hexdigest()!=f['sha256']:
            raise ValueError('changed LCD receipt')
        found=match_tv(blob,bank)
        n=f['n']
        trace=traced.get(n)
        if trace and (not found or trace['tv']!=found['tv'] or
                      list(trace['tv_ids'])!=found['tv_ids'] or trace['lcd_sha256']!=f['sha256'] or
                      trace['tv_opaque_checked']!=found['tv_opaque_checked']):
            conflicts.append(n)
        if not found:
            unknown.append(n)
            continue
        number=int(found['tv'][2:].split()[0])
        prior=next((w for w in reversed(writes)
                    if w['us']<=f['us'] and w['value']==number),None)
        readings.append(dict(lcd=n,host_us=f['us'],source_frame=f.get('source_frame'),
                    sampled_gpe_mix_scan=bool(trace),
                    prior_matching_cp_us=prior['us'] if prior else None,**found))
    return dict(unreadable=unknown,trace_conflicts=conflicts,
                sampled_gpe_mix_scan=sum(v['sampled_gpe_mix_scan'] for v in readings),
                recognized=len(readings),readings=readings)
