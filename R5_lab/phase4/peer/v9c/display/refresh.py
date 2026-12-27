"""Sustained ILCE-7RM5 display evidence. Host and guest clocks stay separate.

No projection from short traces. The coverage of descriptor sampling and
the coverage of the actual device stream are reported independently.
"""
from collections import Counter
from itertools import pairwise


def span(rows,key):
    return rows[-1][key]-rows[0][key] if len(rows)>1 else 0


def optical(samples, profile):
    if not samples:
        return dict(checked=False)
    origin=min(samples)
    steps=[tuple(map(int,item.split('='))) for item in profile['steps'].split(',')]
    still=profile.get('motion_after') or 0
    errors=[]
    for n,adc in samples.items():
        age=n-origin
        phase=max(age-still,0)%64 if still else n%64
        pan=0 if profile['stationary'] else (32-abs(phase-32))*5
        k=next(k for start,k in reversed(steps) if start<=age)
        if (adc['pan'],adc['lux_q12'])!=(pan,k):
            errors.append(n)
    return dict(checked=not errors,origin=origin,observed=len(samples),unexpected=errors,
                invalid=[n for n,x in samples.items() if not x['valid']],settings=profile)


def summarize(rows):
    visible=[r for r in rows if r['open']]
    retained=[r for r in visible if 'file' in r]
    observed=[r for r in visible if r.get('scan_match')]
    changes=[b['us'] for a,b in pairwise(observed) if a['r4']!=b['r4']]
    return dict(fields=len(rows),start=rows[0]['n'] if rows else None,end=rows[-1]['n'] if rows else None,
        host_us=span(rows,'us'),virtual_ns=span(rows,'ns'),uncovered=sum('i4' not in r for r in rows),
        fully_covered_by_ui=len(rows)-len(visible),scan_payload_matches=sum(bool(r.get('scan_match')) for r in rows),
        visible=len(visible),visible_sources=len({r['source_frame'] for r in observed}),
        visible_r4=len({r['r4'] for r in observed}),r4_changes=len(changes),
        retained=len(retained),exact_center=sum(bool(r.get('scan_match') and
            r.get('center_different')==0) for r in retained),
        retained_with_status_ack=sum(bool(r.get('scene')) for r in retained),
        retained_centers=len({r['center'] for r in retained if r.get('scan_match')}),
        max_gap_host_us=max((b['us']-a['us'] for a,b in pairwise(rows)),default=0),
        max_interval_between_changes_us=max((b-a for a,b in pairwise(changes)),default=0),
        nonconsecutive=[b['n'] for a,b in pairwise(rows)
                        if b['n']!=a['n']+1 or b['field']!=a['field']+2 or b['us']<=a['us']],
        reordered=[b['n'] for a,b in pairwise(observed) if b['source_frame']<a['source_frame']],
        differing_retained=[r['n'] for r in retained if r.get('center_different')!=0])


def verify(meta, sample_index, lcd, result, timing, pairs):
    boot=meta['ap_boot']
    live=[r for r in lcd if r['live']]
    restore_n=result['lcd_return']
    after=[r for r in live if restore_n and r['n']>=restore_n]
    whole,post=summarize(live),summarize(after)
    scans=timing['scans']
    by_field={s['field']:s for s in scans}
    mismatches=[r['n'] for r in live if r['field'] not in by_field or
              r.get('source_frame')!=by_field[r['field']].get('last_frame') or
              r.get('r4')!=by_field[r['field']].get('hash') or
              r.get('i4',{}).get('src')!=by_field[r['field']].get('src')]
    # Fixed host-clock buckets, not "minutes" of virtual sensor time.
    windows=[]
    if live:
        first=live[0]['us']
        for start in range(first,live[-1]['us']+1,60000000):
            rows=[r for r in live if start<=r['us']<start+60000000]
            windows.append(dict(offset_s=(start-first)//1000000,**summarize(rows)))
    fixed=[w for w in windows if (w['offset_s']+60)*1000000<=whole['host_us']]
    stagnant=[w['offset_s'] for w in fixed if w['visible_sources']<2 or not w['r4_changes']]
    stream_ok=bool(live and whole['host_us']>=600000000 and not stagnant and
        whole['scan_payload_matches']==len(live) and not whole['nonconsecutive'] and
        whole['retained']==whole['exact_center']>0 and not whole['reordered'] and
        len(scans)==len(live) and not mismatches and not timing['ordering']['regressions'] and
        not any(s['matches'] is False for s in scans) and not timing['ordering']['faults'])
    original_controls={k:boot.get(k) for k in ('service_proxy','external_exposure',
                       'power_write','external_init','lens_injection')}
    ctl=optical(sample_index,boot['optical_input'])
    evidence=dict(cp_us=meta['cp_us'],ap_us=boot['start_us'],
        first_live_us=live[0]['us'] if live else None,last_live_us=live[-1]['us'] if live else None,
        returned_us=after[0]['us'] if after else None,controls=original_controls,
        controls_off=all(v is False for v in original_controls.values()),
        input_check=ctl,overall=whole,after_menu=post,host_windows=windows,
        stagnant_full_minutes=stagnant,
        device_mismatch=mismatches,phase_ns=dict(Counter(str(s.get('phase_ns')) for s in scans)),
        sampled_limits_us=timing['limits_us'],
        matched_descriptors=sum(s['matches'] is True for s in scans),
        unobserved_descriptors=sum(s['matches'] is None for s in scans),
        descriptor_errors=[s['field'] for s in scans if s['matches'] is False],
        completed_pairs=len(pairs),acked_pairs=sum(bool(p['ack_us']) for p in pairs),
        ack_sampled_out=sum(bool(p.get('ack_sampled_out')) for p in pairs),
        rolling_span_600=bool(stream_ok and ctl.get('checked')),
        after_menu_span_600=post['host_us']>=600000000)
    return evidence

