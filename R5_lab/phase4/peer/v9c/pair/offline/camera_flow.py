"""Offline view of camera traffic. No reply is inferred from descriptor return.
Tags in the 0x20xx range are candidates only. Keep the actual status and
correlation word, and separate AP handler evidence. Clock is host monotonic us.
"""
from collections import Counter
from traffic import decode

def summarize(folder,events=None):
    rows,_=decode(folder)
    def word(m,i=0):
        payload=bytes.fromhex(m['data'])
        if len(payload)<4*(i+1):return None
        return int.from_bytes(payload[i*4:i*4+4],'little')
    def detail(m):
        return dict(sent=m['t'],side=m['side'],sequence=m['seq'],destination=hex(m['dst']),
                    source=hex(m['src']),payload=m['data'],bytes=m['n'],read=m['read'],
                    returned=m['ret'],transport_status=m['rc'])
    op=0x3003
    feed=[m for m in rows if {m['src'],m['dst']}=={0x90030001,0x80020002}]
    pending=[]
    exchanges=[]
    for m in feed:
        if word(m) is None or word(m)>>16!=op:continue
        if m['side']=='ap' and word(m)&255==0:
            item=dict(post=detail(m),reply=None)
            exchanges.append(item)
            pending.append((m,item))
        if m['side']=='cp' and word(m)&255==1:
            for i,(q,item) in enumerate(pending):
                if q['read'] and q['read']<=m['t'] and word(q,1) is not None and word(q,1)==word(m,1):
                    item['reply']=detail(m)
                    pending.pop(i)
                    break
    tags=(0x201b,0x200e,0x2036,0x201d,0x2044,0x204a,0x2040)
    candidate=[m for m in feed if m['side']=='cp' and (word(m) or 0)>>16 in tags]
    osal=[a.split() for a in (folder/'osal.tsv').read_text().splitlines() if a and a[0].isdigit()]
    inputs=[a.split()[:3] for a in (folder/'actions.tsv').read_text().splitlines()
            if len(a.split())>=3 and a.split()[1] in ('test','switch')]
    ae=[a for a in osal if a[2]=='consume']
    # CP samples are state reads/writes at the logged instruction, not
    # names for the states. A return of the DMA descriptor never suffices.
    if events is None:
        with (folder/'cp.tsv').open() as f:
            events=[s.split() for s in f if ' svc ' in s]
    states=[(int(a[7]),a[4],a[5],a[6]) for a in events if a[3]=='svc'
            and a[5] in ('19154e0','19154e4','19154ec','19d1777')]
    for i,x in enumerate(exchanges):
        begin=x['post']['sent']
        end=exchanges[i+1]['post']['sent'] if i+1<len(exchanges) else 1<<63
        x['ap_free']=[a for a in osal if a[2:4]==['free','80020002'] and
             len(a)>=11 and a[6]=='90030001' and a[7].startswith('3003') and
             a[7].endswith('01') and begin<=int(a[0])<end]
        x['cp_state']=[]
        previous={}
        for t,pc,address,value in states:
            if t<begin or t>=end or previous.get(address)==value:continue
            previous[address]=value
            x['cp_state'].append([t,pc,address,value])
    return dict(transactions_3003=exchanges,cp_exposure_candidates=len(candidate),
                cp_exposure_first=[detail(m) for m in candidate[:4]],
                ap_handler_counts=dict(Counter(a[3] for a in ae)) if int(folder.name.split('-')[0])>=70 else None,
                ap_handler_first=ae[:4],post_setup_buttons=inputs,
                unread_descriptors=sum(not m['read'] for m in feed))
