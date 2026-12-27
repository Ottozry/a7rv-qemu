"""Correlate actual MTG samples, CAM_HS decisions and observed YUV requests.
Read-only on ILCE-7RM5 v4.00 traces. The cut-off of probe 11 in 158 is
explicit. Conclusions after that point require a separate source.
"""
from pathlib import Path
from hashlib import sha256
import json, argparse
from collections import Counter

B=Path(__file__).resolve().parent
def analyze(run):
    p,=list((B/'runs').glob(str(int(run))+'-*'))
    phase={}
    hist=Counter()
    rows=[]
    last=None
    fieldclock=None
    seen=0
    digest=sha256()
    with (p/'cp.tsv').open('rb') as stream:
        for line in stream:
            digest.update(line)
            if b'edge_' not in line and b'13dace' not in line and b'b5bfa8' not in line:continue
            a=line.decode('ascii').split()
            if len(a)<8:continue
            ms,_,tcb,op,pc,va,v,us=a[:8]
            if op=='pig_R' and pc=='b5bfa8' and va=='f5410800':
                fieldclock=(int(us),(int(v,16)>>14)&1)
                continue
            if op=='pig_W' and pc=='13dace':
                hist['requests']+=1
                if last is not None:last['YUV']=v
                continue
            if op not in ('edge_R','edge_W'):continue
            if len(a)>10 and a[8]=='11':seen=max(seen,int(a[10]))
            value=int(v,16)
            if pc=='af6bee':
                phase={'vfc':value&0xffffffff,'us':int(us)}
            if pc=='af6c08':
                phase['fld']=value
                if fieldclock is not None:
                    phase['mtg']=fieldclock[1]
                    phase['sample_delay_us']=int(us)-fieldclock[0]
            if pc=='4b9c58':
                last=dict(phase,ms=int(ms),cycle=value)
                rows.append(last)
            if last is None:continue
            if pc in ('4b9c66','4b9c6a','4b9cc4','afbaec','4b508c','4b9cb6'):
                key={'4b9c66':'counter','4b9c6a':'fld_check','4b9cc4':'off_field',
                     'afbaec':'reset','4b508c':'expose','4b9cb6':'gate'}[pc]
                last[key]=value
    compared=[x for x in rows if 'fld_check' in x and 'counter' in x]
    for x in compared:
        x['mismatch']=(x['counter']&1)!=x['fld_check']
        hist['mismatch' if x['mismatch'] else 'matched']+=1
        if 'off_field' in x:hist['off_field']+=1
        if x.get('YUV'):hist['slow_requests']+=1
    summary=dict(run=p.name,trace_sha256=digest.hexdigest(),
                 last_sequence=seen,probe_truncated=seen>=24575,observations=dict(hist),
                 field_checks=len(rows),slow_checks=len(compared),rows=rows)
    return summary
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',type=int,nargs='+')
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    for run in args.run:
        z=analyze(run)
        print(z['run'],z['field_checks'],z['slow_checks'],z['observations'],'probe_truncated',z['probe_truncated'])
        if args.save:
            out=B.parent/'proof'/'v9c'/'field'/(z['run']+'.json')
            out.parent.mkdir(exist_ok=True)
            if out.exists():
                if json.loads(out.read_text())!=z:raise RuntimeError('trace drift')
            else:out.write_text(json.dumps(z,indent=1)+'\n',encoding='ascii')
