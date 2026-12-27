"""Measure only complete consecutive VD intervals in an unbroken run.
Presence of a TCB slot proves a scheduling observation, not an AE result.
"""
from collections import defaultdict
from bisect import bisect_left
IDS=[85,111,126,127,128,129,130,154,155,156,157,158]
MARKS=['75132c','75325e','75334c','4b87dc','4bd756','4bbdd0']
MARKS+=['b0e026','851b28','84c30e','893636','892f4a','893f12','89392c',
        '1673a8','166534','167e80','546520','95e922','382dfc','95ecce']
HEADER=['run','vd_number','from_us','to_us']+['pc_'+k for k in MARKS]+['task_'+str(i)for i in IDS]
def measure(name,events):
    t=defaultdict(list)
    for a in events:
        if a[3]=='schedule':
            t[int(a[4])].append(int(a[6]))
        if a[3]=='frame':
            t[a[4]].append(int(a[6]))
    b=t['4b7df0']
    result=[]
    for k in MARKS+IDS+['4b7df0']:
        if t[k]!=sorted(t[k]):raise ValueError(name+' unordered '+str(k))
    def between(k):
        return bisect_left(t[k],stop)-bisect_left(t[k],start)
    fields=MARKS+IDS
    monitored=set((MARKS if int(name.partition('-')[0])>=69 else MARKS[:6])+IDS)
    for i,(start,stop) in enumerate(zip(b,b[1:]),1):
        result.append([name,i,start,stop,*[between(k) if k in monitored else '' for k in fields]])
    stats=dict(observed={str(k):len(t[k]) if k in monitored or k=='4b7df0' else None
                         for k in fields+['4b7df0']},intervals=len(result),
               with_event={str(k):sum(r[i]>0 for r in result) if k in monitored else None
                           for i,k in enumerate(fields,4)})
    return result,stats
