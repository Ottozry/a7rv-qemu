"""Read immutable per-run evidence for a scheduled (or early milestone) review."""
from datetime import datetime
import json,argparse,sys
from pathlib import Path
from hashlib import sha256
B=Path(__file__).resolve().parent
sys.path.insert(0,str(B/'pair'))
import trials

def batch(first,last):
    if not 129<=first<=last<=trials.LIMIT:raise ValueError('range')
    rows=[]
    for n in range(first,last+1):
        plan=trials.read(trials.STATE/(str(n)+'.plan.json'))
        label=plan['name']
        boot=trials.read(trials.path(label,'boot'))
        result=trials.read(trials.path(label,'result'))
        report=trials.PROOF/'audit'/(label+'.json')
        record=trials.read(report)
        if record['name']!=label or record['cp']!=boot['cp'] or record['ap']!=boot['ap']:
            raise ValueError('wrong executable '+label)
        if record['observed_files']['result.json']!=result['sha256']:
            raise ValueError('result hash '+label)
        if record['cp_emulator'] or record['ap_proxy'] or record['external_exposure']:
            raise ValueError('non-stock path '+label)
        if not rows:start=plan['utc']
        dt=lambda s:datetime.fromisoformat(s)
        if dt(boot['utc'])<dt(plan['utc']) or dt(result['utc'])<dt(boot['utc']):
            raise ValueError('clock order '+label)
        rows.append(dict(id=label,cp=boot['cp'],ap=boot['ap'],boot_utc=boot['utc'],
            elapsed_s=record['elapsed_s'],ap_s=record['ap_s'],faults=record['faults'],
            tcb=record['tcb_starts'],vd=record['vd_intervals'],ae=record['vd_with_cam_ae'],
            dst_starts=record['dst']['starts'],menu_events=len(record['menu']),
            sha256=sha256(report.read_bytes()).hexdigest(),result=result['observation'],
            novel=result['novel']))
    return dict(range=[first,last],boots=len(rows),elapsed_s=round(sum(x['elapsed_s']for x in rows),3),
                first_plan_utc=start,last_record_utc=result['utc'],remaining_at_review=trials.LIMIT-last,
                evidence=rows,scope='individual runs only, no merged acceptance')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('end',type=int)
    p.add_argument('--start',type=int)
    p.add_argument('--save',action='store_true')
    a=p.parse_args()
    info=batch(a.start or max(129,a.end-15),a.end)
    f=trials.PROOF/('review-%d-%d.json'%tuple(info['range']))
    if f.exists() and info!=trials.read(f):raise ValueError('review drift')
    if a.save and not f.exists():trials.write(f,info)
    print({k:v for k,v in info.items() if k!='evidence'})
