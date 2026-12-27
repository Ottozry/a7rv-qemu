"""Single-pass offline evidence for IDT -> CAM_AE and DST -> VPH R4.

Run from peer: python -X utf8 -B v9c/irq/tour_trace.py 166 --write
The CP TSV is read once. The metering subset is kept in memory and linked
to the digest of that same complete file. No virtual device is started.
"""
import argparse
from collections import Counter,defaultdict
import json
import re
from statistics import median

import numpy as np
import idt_trace as full
import meter_live as live
import scan_link as link
from sensor_input import parse_adc,readings

ROOT,OUT=full.ROOT,full.OUT


class Projection:
    """Keep full-grid reads apart from the continuous one-cell observer."""
    def __init__(self):
        self.grid=bytearray()
        self.center=bytearray()
        self.legacy=bytearray()
        self.pending={}
        self.same_post={}

    def tap(self,raw):
        if b' meter_live_' in raw:
            if not self.center:
                self.legacy.clear()
            self.center.extend(raw)
            v=raw.split()
            cpu=int(v[1])
            self.pending.pop(cpu,None)
            if v[4]==b'2e8352':
                self.pending[cpu]=v
        elif b' edge_' in raw:
            if not self.center:
                self.legacy.extend(raw)
            v=raw.split()
            u=self.pending.pop(int(v[1]),None)
            if u and v[4]==b'2e8352':
                # The two passive observers call the monotonic clock
                # separately in the same memory callback. Pair only the
                # consecutive reports on this CPU with identical load
                # direction, task, PC, VA, word and access size.
                require(u[3]==b'meter_live_R' and v[3]==b'edge_R' and
                        u[1:3]==v[1:3] and u[4:7]==v[4:7] and u[9]==v[9] and
                        int(u[7])<=int(v[7]) and int(v[7]) not in self.same_post,
                        'Repeated or inconsistent POST load')
                self.same_post[int(v[7])]=int(u[7])
            if v[8] in (b'6',b'8',b'10',b'12') or v[4] in (b'30e41a',b'30e454'):
                self.grid.extend(raw)
        elif b' drive_W ' in raw and b' f359000c ' in raw:
            if not self.center:
                self.legacy.extend(raw)
            self.grid.extend(raw)
        elif b' W ' in raw and (b' f359' in raw or b' f3c3a0' in raw):
            self.grid.extend(raw)


def require(test, message):
    if not test:
        raise ValueError(message)


def display_fields(log):
    lcd={}
    for i,line in enumerate(log.splitlines(),1):
        if not line.startswith('R5CP9 LCD field='):
            continue
        x=link.fields(line)
        field=int(x['field'])
        require(field not in lcd, 'Repeated display field')
        lcd[field]=dict(us=int(x['host_us']),n=int(x['n']),line=i,field=field,
                        live=int(x['live']),opening=int(x['open']),wire=x['r4'],
                        rgb=x['rgb'],r5=x['r5'],saved=int(x['saved']))
    return lcd


def scans(scene,adc,lcd,display):
    """Compare all observed R4 plane signatures. Only saved raw files
    permit equality at the individual pixel level."""
    known={}
    byslot=defaultdict(list)
    for d in display['dst']:
        byslot[d['image']].append(d)
    cache={}
    by_frame=defaultdict(list)
    for s in display['scans']:
        # Match actual physical slot and both time bases. An older
        # plausible fingerprint can never displace a newer completion.
        k=s['field']
        sink=lcd.get(k)
        if sink:
            s['lcd']=sink
            s['same_field']=bool(sink['live']==1 and s['stamp']==sink['wire']
                                 and sink['us']>=s['us'])
            s['video_visible']=bool(s['same_field'] and sink['opening']>0)
        d=link.at_last(byslot[int(s['src'],16)],s['us']-1)
        if not d or not d['geometry'] or d['time_ns']>=s['time_ns']:
            continue
        n=d['frame']
        require(s.get('frame')==n,'Different latest DMA')
        q=adc.get(n)
        if not q or not q['staged_ok'] or not q['valid'] or q['host_us']>d['us']:
            continue
        key=q['pan'],q['q16'],q['lux_q12']
        if key not in cache:
            active=(readings(scene,q)>>4).astype('u1')
            data=active.tobytes()
            cache[key]=(link.stamp(data),full.sha(data))
        wanted,digest=cache[key]
        s.update(expected_wire=wanted,expected_image_sha256=digest,tx=int(q['tx']),
                 staged=int(q['staged']),pan=q['pan'],q16=q['q16'],lux_q12=q['lux_q12'],
                 same_slot_dst_us=d['us'],dst_request=d['request'],dst_rc_complete=d['rc_complete'],
                 request_arm_us=next((a['us'] for a in display['arms']
                                       if a['line']==s.get('arm_line')),None))
        s['matched_scan']=s['stamp']==wanted
        if s.get('file') and s['matched_scan']:
            require(s['sha256']==digest and s.get('paired_bytes'),
                    'Retained image differs despite equal wire hash')
        s['scene_visible']=bool(s['matched_scan'] and s.get('video_visible'))
        s['programmed']=bool(s['matched_scan'] and s.get('arm_ok') and d['request'])
        if s['scene_visible']:
            by_frame[n].append(s)
        if wanted in known:
            require(known[wanted]==digest, 'Ambiguous 32-bit R4 fingerprint')
        known[wanted]=digest
    return by_frame


def signed16(v):
    return (v^0x8000)-0x8000 if v is not None else None


def snapshot(n,adc,per_frame,by_frame,gates):
    q=adc[n]
    x=per_frame.get(n,{})
    d=x.get('decision',{})
    scan=by_frame.get(n,[{}])[0]
    return dict(frame=n,staged=int(q['staged']),tx=int(q['tx']),lines=int(q['lines']),
                agd=int(q['agd']),lux_q12=q['lux_q12'],q16=q['q16'],pan=q['pan'],
                gate_us=gates.get(int(q['staged'])),adc_us=q['host_us'],
                dma_us=x.get('dma_us'),pick_us=x.get('pick_us'),
                center=x['center'][2] if 'center' in x else None,
                crop=x.get('crop'),weighted=d.get('0x86d602'),
                correction=signed16(d.get('0x86d6e8')),result=d.get('0x855446'),
                gate=x.get('gate_state'),tag_ok=x.get('tag_change_match'),
                published_us=x.get('published_us'),decision_us=x.get('decision_us'),
                first_field=scan.get('field'),r4=scan.get('stamp'),scan_us=scan.get('us'))


def steps(adc,per_frame,by_frame,gates):
    order=[n for n,q in sorted(adc.items()) if q and q['valid'] and q['staged_ok']]
    states=[snapshot(n,adc,per_frame,by_frame,gates) for n in order]
    output=[]
    for i,(prev,a) in enumerate(zip(states,states[1:]),1):
        delta=a['lux_q12']-prev['lux_q12']
        if not delta:
            continue
        item=dict(before=prev,step=a,incident_delta=delta,pan_equal=a['pan']==prev['pan'])
        output.append(item)
        if a['weighted'] is not None and prev['weighted'] is not None:
            item['weight_response']=(a['weighted']-prev['weighted'])*delta>0
        horizon=[]
        for follow in states[i+1:]:
            if follow['lux_q12']!=a['lux_q12'] or follow['pan']!=a['pan']:
                break
            horizon.append(follow)
        item['available_constant_scene_readouts']=len(horizon)
        item['following']=horizon[:5]
        if not a.get('decision_us') or not horizon:
            continue
        for k,y in enumerate(horizon,1):
            earlier=horizon[k-2] if k>1 else a
            # An observed subsequent response, not an inferred command ID.
            # Both net motion away from the step and the local slope must
            # oppose irradiance. Require a post-decision physical latch.
            if (y['gate_us'] and a['decision_us']<y['gate_us']<=y['adc_us']
                and (y['q16']-earlier['q16'])*delta<0
                and (y['lines']-earlier['lines'])*delta<0):
                item.update(first_opposing_slope=k,applied=y,
                            net_opposes=(y['q16']-a['q16'])*delta<0)
                break
    return output


def controls(actions,adc,per_frame,by_frame,gates):
    """Observed time neighborhoods. No inference from requested button alone."""
    states=[snapshot(n,adc,per_frame,by_frame,gates) for n,q in sorted(adc.items())
            if q and q['valid'] and q['staged_ok']]
    tests=[x for x in actions if x['event']=='test']
    output=[]
    for i,act in enumerate(tests):
        if act['data'] not in ('5',']','m'):
            continue
        start=act['us']
        stop=tests[i+1]['us'] if i+1<len(tests) else 1<<62
        earlier=[q for q in states if q['adc_us']<start]
        future=[q for q in states if q['gate_us'] and start<q['gate_us']<q['adc_us']<stop]
        previous=earlier[-1] if earlier else None
        output.append(dict(event=act,until_us=stop if i+1<len(tests) else None,
            previous=previous,following=future[:8],
            first_changed=next((q for q in future if previous and
                                q['lines']!=previous['lines'] and q['scan_us']),None)))
    return output


def distribution(values):
    values=sorted(values)
    if not values:
        return dict(count=0)
    return dict(count=len(values),minimum=values[0],median=median(values),
                p95=values[(95*len(values)+99)//100-1],maximum=values[-1])


def spans(lcd):
    items=[]
    for f in lcd.values():
        kind='visible' if f['live'] and f['opening'] else 'covered' if f['live'] else 'no_r4'
        if not items or items[-1]['kind']!=kind:
            items.append(dict(kind=kind,first=f['field'],start_us=f['us'],count=0))
        items[-1].update(last=f['field'],end_us=f['us'],count=items[-1]['count']+1)
    return items

def sample_sets(start,stop,center,display):
    inside=lambda t: t is not None and start<=t<stop
    a=[r for r in center['rows'] if inside(r['post_us'])]
    b=[r for r in a if r['state']=='fresh']
    used=[r for r in b if r.get('published')]
    valid=[r for r in used if r.get('gate_match') and r.get('gate_state')==1]
    y=[r for r in display['scans'] if inside(r['us'])]
    matched=[r for r in y if r.get('matched_scan')]
    shown=[r for r in matched if r.get('scene_visible')]
    return dict(start_us=start,stop_us=stop,post=len(a),new_samples=len(b),
        center_transfer=sum(bool(r.get('crop_equal')) for r in b),
        measured=sum(bool(r.get('measured')) for r in b),calculated=len(used),
        selected=len(valid),gate_tag_complete=sum(bool(r.get('tag_change_match') and
                              r.get('slot_tag_match')) for r in valid),
        retained_measured=sum(bool(r.get('measured')) for r in a if r['state']=='retained'),
        retained_calculated=sum(bool(r.get('published')) for r in a if r['state']=='retained'),
        unproven=sum(r['state']=='unproven' for r in a),
        first_sample=used[0]['frame'] if used else None,last_sample=used[-1]['frame'] if used else None,
        scans=len(y),expected_hash=len(matched),visible=len(shown),
        same_field=sum(bool(r.get('same_field')) for r in matched),
        valid_r4_arms=sum(bool(r.get('arm_ok')) for r in matched),
        request_and_arm=sum(bool(r.get('programmed')) for r in matched),
        pixel_files=sum(bool(r.get('paired_bytes')) for r in matched),
        unique_r4=len({r['stamp'] for r in shown}),unique_frames=len({r['frame'] for r in shown}),
        unique_pan=len({r['pan'] for r in shown}),measured_and_visible=len(
            {r['frame'] for r in used}&{r['frame'] for r in shown}))


def compose(n):
    run,=ROOT.glob(f'{n}-*')
    info=json.loads((run/'result.json').read_bytes())
    require(info['image']==full.SHA, 'CP ABI')
    require(not info['external_exposure'] and not info['service_emulator'], 'Compatibility mode')
    abi=full.verify_abi()
    extract=Projection()
    display=link.audit(n,tap=extract.tap)
    cp_hash=display['inputs']['cp.tsv']
    center=live.review(n,cp_projection=(extract.center or extract.legacy,cp_hash))
    extract.legacy.clear()
    extract.center.clear()
    wide=full.review(run,cp_projection=(extract.grid,cp_hash))
    wide['abi']=abi
    extract.grid.clear()
    raw=(run/'exceptions.log').read_bytes()
    require(center['hashes']['exceptions.log']==wide['sha256']['exceptions.log']==
            display['inputs']['exceptions.log']==full.sha(raw),'Log changed during review')
    require(not display['first_abort'],'CP fault truncates the correlated timeline')
    log=raw.decode(errors='replace')
    scene_raw=(full.PEER/'v9c'/'stimuli'/(info['target']+'.u12')).read_bytes()
    require(full.sha(scene_raw)==info['target'],'Wrong local source')
    scene=np.frombuffer(scene_raw,'<u2').reshape(904,1728)
    adc=parse_adc(log)
    gates={}
    for line in log.splitlines():
        if 'R5CP9 GATE frame=' in line:
            q=link.fields(line)
            gates[int(q['frame'])]=int(q['host_us'])
    lcd=display_fields(log)
    by_frame=scans(scene,adc,lcd,display)
    per_frame={r['frame']:r for r in center['rows'] if r['state']=='fresh'}
    require(len(per_frame)==center['summary'].get('fresh',0),'One latch matched multiple POSTs')
    measurements=[r for r in per_frame.values() if r['published']]
    accepted={r['frame'] for r in measurements}
    projected={r['frame'] for r in wide['rows'] if r.get('decision_read')}
    overlap=accepted&projected
    observer_offset=[]
    for w in wide['rows']:
        if w.get('frame') in overlap:
            x=per_frame[w['frame']]
            same=(extract.same_post.get(w['post_us']) if center['summary']['source']=='meter_live'
                  else w['post_us'])
            require(same==x['post_us'] and w['slot']==x['slot'] and
                    w['ae']['cam_grid']['weighted_mean']==x['decision']['0x86d602'],
                    'Full and center observations disagree')
            observer_offset.append(w['post_us']-x['post_us'])
    start,stop=(info['ap_boot'][k] for k in ('start_us','end_us'))
    minutes=[sample_sets(t,min(t+60_000_000,stop),center,display)
             for t in range(start,stop,60_000_000)]
    light=steps(adc,per_frame,by_frame,gates)
    selected=[r for r in measurements if r.get('gate_match') and r['gate_state']==1]
    measured=[r for r in per_frame.values() if r.get('measured')]
    publications=[r['published_us'] for r in measured]
    timings={'observer_offset':distribution(observer_offset)}
    for label,lo,hi in (('latch_to_adc','gate_us','adc_us'),
            ('adc_to_idt','adc_us','dma_us'),('idt_to_ae','dma_us','pick_us'),
            ('post_to_ae','post_us','pick_us'),('adc_to_decision','adc_us','decision_us')):
        values=[]
        for r in measurements:
            x=gates[int(r['staged'])] if lo=='gate_us' else r[lo]
            values.append(r[hi]-x)
        timings[label]=distribution(values)
    times=[x['decision_us'] for x in measurements]
    timings['inter_decision']=distribution(y-x for x,y in zip(times,times[1:]))
    timings['inter_measurement']=distribution(y-x for x,y in zip(publications,publications[1:]))
    gaps=sorted((dict(delta_us=y['decision_us']-x['decision_us'],before=x['frame'],
                      after=y['frame'],start_us=x['decision_us'],end_us=y['decision_us'])
                 for x,y in zip(measurements,measurements[1:])),key=lambda z:-z['delta_us'])[:5]
    groups=defaultdict(dict)
    for m in display['scans']:
        if m.get('scene_visible'):
            key=m['lux_q12'],m['q16']
            groups[key].setdefault(m['pan'],dict(frame=m['frame'],field=m['field'],
                pan=m['pan'],stamp=m['stamp'],scan_us=m['us'],arm=m.get('arm_line')))
    fixed=[]
    for key,pans in groups.items():
        samples=list(pans.values())
        if len({a['stamp'] for a in samples})>1:
            fixed.append(dict(lux_q12=key[0],q16=key[1],pans=len(samples),
                         distinct_wires=len({x['stamp'] for x in samples}),
                         first=samples[0],last=samples[-1]))
    fixed.sort(key=lambda m:-m['distinct_wires'])
    anchors=[snapshot(r['frame'],adc,per_frame,by_frame,gates)
             for r in (measurements[:3]+measurements[-4:])]
    action_file=run/'actions.tsv'
    actions=[]
    if action_file.exists():
        for line in action_file.read_text(encoding='utf-8').splitlines()[1:]:
            f=line.split('\t')
            if len(f)>=3 and f[1] not in ('frame','setup'):
                actions.append(dict(us=int(f[0]),event=f[1],data=f[2]))
    intervals=[]
    for s in spans(lcd):
        # Strict field bounds avoid associating adjacent display states.
        y=[q for q in display['scans'] if s['first']<=q['field']<=s['last']]
        s.update(scans=len(y),correlated=sum(bool(q.get('scene_visible')) for q in y),
            unique=len({q['stamp'] for q in y if q.get('scene_visible')}))
        intervals.append(s)
    summary=sample_sets(start,stop,center,display)
    summary.update(sensor_captures=center['summary']['captures'],grid_dma=center['summary']['writes'],
        valid_adc=center['summary']['valid_adc'],full_decisions=len(projected),
        matched_full_and_center=len(overlap),full_only=sorted(projected-accepted),
        all_fresh_used=len(measurements),all_gated=len(selected),
        all_measured=len(measured),
        measured_first_us=publications[0] if publications else None,
        measured_last_us=publications[-1] if publications else None,
        measured_span_s=round((publications[-1]-publications[0])/1e6,3) if publications else None,
        earliest_decision_us=times[0] if times else None,
        latest_decision_us=times[-1] if times else None,
        span_s=round((times[-1]-times[0])/1e6,3) if times else None,
        from_ap_s=round((times[-1]-start)/1e6,3) if times else None,
        to_ap_end_s=round((stop-times[-1])/1e6,3) if times else None,
        unmatched_scans=[r['n'] for r in display['scans'] if not r.get('matched_scan')],
        unmatched_lcd=[r['n'] for r in display['scans'] if not r.get('same_field')],
        fixed_response_groups=len(fixed),steps=len(light))
    report=dict(run=run.name,inputs=display['inputs'].copy(),build=wide['inputs'],
        optical_input=info['ap_boot'].get('optical_input'),summary=summary,
        tap=center['summary'],display=display['summary'],minutes=minutes,
        lighting=light,fixed_response_motion=fixed[:4],gaps=gaps,timing_us=timings,
        windows=intervals,anchors=anchors,actions=actions,
        controls=controls(actions,adc,per_frame,by_frame,gates),
        limits=['Only retained R4 files prove individual byte identity. Unretained fields use a 32-bit wire fingerprint.',
                'Only full observations prove the whole grid. Late samples use CP center-cell and downstream reads.',
                'Subsequent sensor settings are timed observations. AP message consumption and optical calibration are separate.'])
    if action_file.exists():
        report['inputs']['actions.tsv']=full.sha(action_file.read_bytes())
    report['reviewer_sha256']={str(p.relative_to(full.PEER)).replace('\\','/'):full.sha(p.read_bytes())
        for p in [*(full.PEER/'v9c'/'irq'/f for f in
                    ('tour_trace.py','meter_live.py','sensor_input.py','scan_link.py',
                     'idt_trace.py','dstlv_trace.py','panel_trace.py')),
                  full.PEER/'v9c'/'pair'/'offline'/'dst_flow.py']}
    return {'tour':report,'meter-live':center,'scan':display,'idt':wide}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('run',type=int)
    p.add_argument('--write',action='store_true')
    args=p.parse_args()
    outputs=compose(args.run)
    if args.write:
        for name,v in outputs.items():
            (OUT/f'{name}-{args.run}.json').write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
    r=outputs['tour']
    print(r['run'],json.dumps(r['summary']),flush=True)
    for step in r['lighting']:
        print('light',step['step']['frame'],step['incident_delta'],
              'weight',step.get('weight_response'),'response offset',step.get('first_opposing_slope'))


if __name__=='__main__':
    main()
