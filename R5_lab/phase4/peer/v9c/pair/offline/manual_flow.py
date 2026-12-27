"""Physical selectors through the stock AppFw input service.
Do not infer aperture, shutter time or an LCD value from dispatch alone.
"""
from collections import Counter
import re


def manual(folder, exc):
    keys = [s for s in exc.splitlines() if ' DIAL ' in s or ' ENC ' in s]
    controls = {'1000001c': 'front', '10000013': 'rear_left',
                '10000016': 'rear_right', '1000001d': 'wheel'}
    calls, actions, frames = [], [], []
    ap = folder / 'osal.tsv'
    if ap.exists():
        for line in ap.read_text().splitlines():
            v = line.split()
            if len(v)<4 or not v[0].isdigit():
                continue
            if v[2]=='input' and v[3] in {'71ca', *controls}:
                calls.append(dict(us=int(v[0]), site=v[2], control=controls.get(v[3],'mode'),
                                  code=v[3], value=v[5], previous=v[6]))
            elif v[2]=='dial_args':
                calls.append(dict(us=int(v[0]), site=v[2], assignment=v[3], delta=v[4], dial=v[5]))
            elif v[2] in ('av_m','tv_m'):
                calls.append(dict(us=int(v[0]), site=v[2], delta=v[4]))
    if (folder/'actions.tsv').exists():
        for line in (folder/'actions.tsv').read_text().splitlines():
            v=line.split()
            if len(v)<3 or not v[0].isdigit():
                continue
            if v[1]=='test':
                actions.append([int(v[0]),v[2]])
            elif v[1]=='frame' and len(v)>3 and v[3].startswith('99e025bd3e40a5da'):
                frames.append([int(v[0]),v[2],v[3]])
    return dict(physical=keys[:48], actions=actions, original_events=calls[:100],
                mode5=any(v.get('code')=='71ca' and v.get('value')=='5' for v in calls),
                stock_calls=Counter(v['site'] for v in calls), guide=frames[:6],
                value_change_confirmed=False, sensor_application_confirmed=False)
