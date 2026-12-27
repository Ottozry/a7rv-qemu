"""CPU attribution from MPIDR -> scheduler table -> TCB -> LDR PC.
The TCG callback's CPU column can disagree with the stock scheduler
slot. Never assign an ambiguous pointer to an arbitrary slot.
"""
def slots(events):
    ptr=0x19d41ac
    last=[None]*4
    count=[0]*4
    paired=[0]*4
    distinct=[set() for i in range(4)]
    disagree=[0]*4
    after=0
    for a in events:
        op=a[3]
        if op=='pick':
            i,rem=divmod(int(a[5],16)-ptr,0x878)
            if rem or i<0 or i>3:raise ValueError(a)
            last[i]=int(a[6],16)
            count[i]+=1
            disagree[i]+=int(a[1])!=i
        elif op=='resume':
            tcb=int(a[5],16)-28
            if last.count(tcb)!=1:
                after+=1
                continue
            i=last.index(tcb)
            tid,rem=divmod(tcb-0x19d6604,88)
            if rem or tid<0 or tid>=277:raise ValueError(a)
            paired[i]+=1
            last[i]=None
            distinct[i].add(tid+1)
    # Match against the stock scheduler table before interpreting any
    # callback TCB. A frame hit in interrupt context only identifies
    # the interrupted task, so report sampled context, not ownership.
    contexts={}
    if not sum(disagree) and all(paired):
        for a in events:
            if a[3]!='frame':continue
            task,rem=divmod(int(a[2],16)-0x19d6604,88)
            identity=str(task+1) if not rem and 0<=task<277 else 'unknown'
            counts=contexts.setdefault(a[4],{})
            counts[identity]=counts.get(identity,0)+1
    return dict(slot_picks=count,callback_cpu_disagreement=disagree,
                callback_slot_checked=bool(contexts),frame_tcb_counts=contexts,
                matched_restore_pc=paired,observed_tasks=[sorted(s) for s in distinct],
                unassigned_or_after_trace_limit=after)
