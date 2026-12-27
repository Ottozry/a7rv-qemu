"""Bounded schedule evidence. Never substitute wall time for guest time."""
import re
def dwell(name,events,meta,log):
    start=meta.get('ap_boot',{}).get('start_us',0)
    rows=[]
    streak=best=last=0
    active=set()
    cpu_ticks=[0]*4
    cpu_runs=[0]*4
    for v in events:
        if v[3]!='window':continue
        t,u=map(int,v[4:6])
        tick=list(map(int,v[6:10]))
        run=list(map(int,v[10:14]))
        n,other=map(int,v[14:16])
        mask=sum(int(x,16)<<(64*i)for i,x in enumerate(v[16:]))
        if len(v)!=21 or mask.bit_count()!=n or mask>>277 or sum(run)<n or u<=t:
            raise ValueError(name+' bad scheduler window')
        ok=bool(start and t>=start and u-t<=1500000 and sum(tick) and n>=2)
        if last!=t:streak=0
        streak=streak+(u-t)if ok else 0
        last=u
        best=max(best,streak)
        if t>=start and start:
            for i in range(4):
                cpu_ticks[i]+=tick[i]
                cpu_runs[i]+=run[i]
            active.update(i+1 for i in range(277) if (mask>>i)&1)
        rows.append([name,t,u,*tick,*run,n,other,hex(mask),int(ok),streak])
    mtg=[list(map(int,m))for m in re.findall(r'MTG frame=(\d+).*?guest_ns=(\d+) host_us=(\d+)',log)]
    return rows,dict(windows=len(rows),post_ap_ppi30=cpu_ticks,
                post_ap_resume_reads=cpu_runs,post_ap_resume_ids=sorted(active),
                uninterrupted_observed_us=best,at_least_600s=best>=600000000,
                first_last_mtg=mtg[:1]+mtg[-1:] if len(mtg)>1 else mtg,
                span_between_mtg_ns=mtg[-1][1]-mtg[0][1] if len(mtg)>1 else None)
HEADER=['run','host_start_us','host_end_us','ppi30_0','ppi30_1','ppi30_2','ppi30_3',
        'resumes_0','resumes_1','resumes_2','resumes_3','distinct','unknown','mask','eligible','streak_us']
