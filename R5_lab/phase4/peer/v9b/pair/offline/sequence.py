"""Read the CP mode sequencer without changing any guest state."""
import re,struct

def sequence(memory,image):
    # 494fc0 / aeec8c pick a (from, to, table, count) tuple. aeece0
    # installs 16-bit targets until a barrier; 4950b0 tests only its bits.
    src=next((v for k,v in memory.items() if k.endswith(' 0x191548c')),None)
    if not src:return None
    data=b''.join(struct.pack('<I',int(v,16)) for v in re.findall(r'0x([0-9a-fA-F]+)',src))
    if len(data)<24:return None
    _,_,active,pc,n,i=struct.unpack_from('<6I',data)
    if not active&1 or not (0x108000<=pc<0x108000+len(image)) or i>=n:return None
    if n>(0x108000+len(image)-pc)//2:return None
    table=struct.unpack_from('<%dH'%n,image,pc-0x108000)
    mask=table[i]
    def half(off):
        return struct.unpack_from('<H',data,off)[0] if len(data)>=off+2 else None
    slots=[dict(index=k,target=half(24+2*k),observed=half(50+2*k))
           for k in range(13) if mask&0x8000 and mask&(1<<k)]
    return dict(table=hex(pc),count=n,index=i,barrier=hex(mask),selected=slots,
                pending=[s['index'] for s in slots if None not in s.values() and s['target']!=s['observed']],
                incomplete=any(None in s.values() for s in slots))

def transitions(events):
    """Trace relation between target, per-frame dispatch, post and readback.
    Avoid treating consecutive stores of the same value as independent jobs.
    """
    out=[]
    names={('aeecec','19154a8'):'target', ('4b8f28','164eef6'):'dispatch',
           ('886874','16514f0'):'post', ('4bbe0e','16514f0'):'sample',
           ('aeed14','19154c2'):'observed', ('aeeb40','19154e4'):'advance'}
    for x in events:
        if x[3] not in ('mode_R','mode_W'):continue
        label=names.get((x[4],x[5]))
        if x[4]=='4950bc':label='barrier'
        if not label:continue
        task,rem=divmod(int(x[2],16)-0x19d6604,88)
        out.append(dict(host_us=int(x[7]),cpu=int(x[1]),tcb=x[2],
                        task_id=task+1 if not rem and 0<=task<277 else None,
                        kind=label,pc=x[4],address=x[5],value=x[6]))
    return out

def frontier(history,flow):
    """One row per boot with image port coverage. Count distinct
    channels separately from re-assertions. No inference of frames."""
    for row in history:
        label=row[0]
        f=flow.get(label,{})
        if 'image_ports' not in f:continue
        arms=f['image_ports']
        ch=arms['enable_write_counts']
        tr=f.get('sequencer_transitions',[])
        sn=f.get('sequencer_snapshot') or {}
        tx=f.get('transactions_3003',[])
        links=f.get('slvs_changes',[])
        def codes(kind):
            return ','.join(a['value'] for a in tr if a['kind']==kind) or '-'
        yield (label,row[7],row[8],len(tx),sum(1 for v in tx if v['reply']),
               sn.get('barrier','-'),','.join(map(str,sn.get('pending',[]))) or '-',
               codes('dispatch'),codes('post'),codes('observed'),
               len({n.partition('/')[0] for n in ch}),sum(ch.values()),
               len(links),f.get('cp_exposure_candidates'),sum((f.get('ap_handler_counts')or{}).values()))
FRONTIER=['run','fault_pc','fault_address','posts_3003','replies_3003','barrier_at_stop',
          'unequal_zero_based','dispatch_slot2','post_slot2','observed_slot2',
          'armed_ports','enable_writes','slvs_commits','exposure_candidates','ap_consumes']
