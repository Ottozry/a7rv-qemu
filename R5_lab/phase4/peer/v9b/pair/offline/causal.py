"""Require the same instance, separate payload buffers and consumer evidence.
Does not run QEMU. Times are Linux monotonic microseconds, per cold boot.
"""
import sys
from pathlib import Path
from collections import Counter
import json,struct
from traffic import decode,events
def observe(p):
    """Match a physical line transition, not an inferred business reply.
    A PCI producer can batch posts. The edge is corroboration only."""
    bus={'ap':[],'cp':[]}
    for t,s,k,q in events(p):
        if k in ('tx','rx','edge'):bus[s].append((t,k,q))
    calls=[]
    log=p/'osal.tsv'
    if log.exists():
        for line in log.read_text().splitlines():
            a=line.split()
            if len(a)==11 and a[2] in ('send','wait','free'):
                calls.append((int(a[0]),a[2],int(a[3],16),int(a[6],16),int(a[7],16),a[9],a[10]))
    def edge(a):
        start,stop=a['t'],a['read']
        s=a['side'];d='ap' if s=='cp' else 'cp'
        for t,k,q in bus[s]:
            if k!='tx' or t<start or t>stop:continue
            for (r,b,v),(e,c,w) in zip(bus[d],bus[d][1:]):
                if t<=r<=e<=stop and b=='rx' and q==v and c=='edge' and w[0]=='0' and (
                        int(q[1],16)&1)==int(w[1]):
                    return dict(tx=t,rx=r,irq=e,seq=int(v[0]),level=int(w[1]),receiver=d)
        return None
    def app(q,a):
        seq=[]
        for t,k,d,s,op,lr,ok in calls:
            if not q['t']-2000000<=t<=a['read']+2000000:continue
            if ((k=='send' and ok=='1' and d==q['dst'] and s==q['src'] and op==word(q)
                    and t<=q['t']) or
                (k=='wait' and d==q['src']) or
                (k=='free' and ok=='1' and d==q['src'] and s==a['src'] and op==word(a)
                    and t>=a['read'])):
                seq.append(dict(t=t,op=k,dst=hex(d),src=hex(s) if k!='wait' else None,lr=hex(int(lr,16))))
        # A queue can be re-used for a different RPC within a few ms.
        # Only count waits between this send and this reply's release.
        sent=next((e for e in reversed(seq) if e['op']=='send'),None)
        released=next((e for e in seq if e['op']=='free'),None)
        if not sent or not released:return []
        return [e for e in seq if sent['t']<=e['t']<=released['t']]
    return edge,app
def word(a,i=0):
    data=bytes.fromhex(a['data'])
    return int.from_bytes(data[i*4:i*4+4],'little') if (i+1)*4<=len(data) else None
def consumed(a):
    return a['read'] and a['ret']>=a['read']>=a['t'] and a['rc']==0
def chain(p):
    msgs,_=decode(p)
    edge,app=observe(p)
    svc=[];markers=[]
    with (p/'cp.tsv').open()as f:
        for l in f:
            if ' reference ' in l:
                x=l.split()
                markers.append((int(x[6]),int(x[4],16),int(x[1])))
            if ' svc 'not in l:continue
            x=l.split()
            svc.append((int(x[7]),int(x[4],16),int(x[5],16),int(x[6],16)))
    def details(a):
        return {k:(hex(v) if k in ('src','dst','ptr')else v)for k,v in a.items()if k!='sync'}
    ap=[a for a in msgs if a['side']=='ap' and consumed(a)]
    cp=[a for a in msgs if a['side']=='cp' and consumed(a) and a['dst']!=0x811b02aa]
    def match(q,src,op):
        return next((a for a in cp if a['src']==src and a['dst']==q['src'] and
                  a['t']>=q['read'] and a['t']-q['read']<2000000 and
                  word(a)==op and a['ptr']!=q['ptr']),None)
    mem=[];lif=[];audio=[];panel=[];background=[]
    for q in ap:
        if q['dst']==0x9061003c and word(q)==0x20:
            a=match(q,0x61003c,0x8020)
            if not a:continue
            ident=word(a,3)
            if not ident:continue
            uses=[i for i in ap if i['dst']==q['dst'] and a['read']<=i['t']<a['read']+2000000
                  and word(i,2)==ident and word(i)in(0x2a,0x25)]
            if [word(i)for i in uses[:2]]!=[0x2a,0x25]:continue
            ops=[(t,hex(pc),hex(va),hex(v))for t,pc,va,v in svc if q['read']<=t<=a['t']
                 and 0x2d0d000<=va<0x2d0f000 and pc in (0xbdb848,0xbdb642,0xbdb8d0) and v==0x20]
            mem.append(dict(request=details(q),task_254_loads=ops,reply=details(a),
                            handle=hex(ident),subsequent=[details(i)for i in uses[:2]]))
        elif q['dst']==0x90030001 and (q['src']&0xfffff000)==0x81026000 and q['n']==24 and (
                word(q)&0xffff00ff)==0x30070000:
            a=next((z for z in cp if z['src']==q['dst'] and z['dst']==q['src'] and
                z['t']>=q['read'] and z['n']==12 and word(z,1)==word(q,1) and word(z) is not None and
                word(z)&0xffff00ff==0x30070001 and z['ptr']!=q['ptr']),None)
            end=a['t'] if a else 1<<63
            user=app(q,a) if a else []
            flow=[(t,hex(pc),hex(va),hex(v))for t,pc,va,v in svc
                  if q['read']<=t<=end and pc in (0x496ccc,0x494ee0,0x494ee4,
                                                     0x494f96,0x494f98,0xaeeb40,0xaeebc0)]
            route=[(t,hex(pc),cpu)for t,pc,cpu in markers if q['read']<=t<=end and
                   pc in (0x4967b4,0x496cbe,0x497c20,0xaf21b2,0x498d0c)]
            background.append(dict(request=details(q),handler=route,changes=flow[:24],
                        reply=details(a) if a else None,ap_calls=user,
                        ap_matched=[i['op']for i in user]==['send','wait','free'],
                        request_edge=edge(q),reply_edge=edge(a) if a else None))
        elif q['dst']==0x92840747 and word(q)==0x0119200d and q['n']==28:
            a=match(q,0x92840747,0x1119200d)
            if not a or a['n']!=12:continue
            user=app(q,a)
            route=[0x1c61f8,0x6ad770,0x6ad95a]
            seq=[(t,hex(pc),cpu) for t,pc,cpu in markers
                 if q['read']<=t<=a['t'] and pc in route]
            panel.append(dict(request=details(q),handler=seq,
                              ordered=[int(s[1],16) for s in seq]==route,
                              reply=details(a),ap_calls=user,
                              ap_matched=[i['op']for i in user]==['send','wait','free'],
                              request_edge=edge(q),reply_edge=edge(a)))
        elif q['dst']==0x92840747 and word(q)==0x032d200d and q['n']==10:
            a=match(q,0x92840747,0x132d200d)
            if not a or a['n']!=12:continue
            user=app(q,a)
            seq=[(t,hex(pc),hex(va),hex(v)) for t,pc,va,v in svc if
                 q['read']<=t<=a['t'] and pc in (0x1c4840,0x1c4868,0x1c4824,0x1c486c)]
            # 1c4840 loads the selected byte. 1c4868 only re-reads it
            # on the diagnostic branch. 1c486c stores it on task 33's stack.
            raw=bytes.fromhex(q['data'])
            hits=[s for s in seq if s[1]=='0x1c4840']
            writes=[s for s in seq if s[1]=='0x1c486c' and 0x2b40000<=int(s[2],16)<0x2b42000]
            ok=(len(hits)==1 and len(raw)>=9 and int(hits[0][3],16)==raw[8])
            stored=ok and len(writes)==1 and writes[0][0]>=hits[0][0] and writes[0][3]==hits[0][3]
            audio.append(dict(request=details(q),handler=seq,
                              format_seen=ok,task_33_store=stored,reply=details(a),ap_calls=user,
                              ap_matched=[i['op']for i in user]==['send','wait','free'],
                              request_edge=edge(q),reply_edge=edge(a)))
        elif q['dst']==0x912503d0 and q['n']==8 and word(q)==4:
            a=match(q,0x912503d0,4)
            if not a or a['n']!=8:continue
            seq=[(t,hex(pc),hex(va),hex(v)) for t,pc,va,v in svc if
                 q['read']<=t<=a['t'] and 0x2bd8000<=va<0x2bda000]
            pcs=[int(row[1],16)for row in seq]
            proof=(pcs[:4]==[0x3f5416,0x3f5424,0x3f542a,0x3f5528] and
                len({row[3]for row in seq[:3]})==1 and int(seq[3][3],16)==a['ptr'])
            user=app(q,a)
            lif.append(dict(request=details(q),task_108_loads=seq,
                            task_to_dma=proof,reply=details(a),
                            ap_calls=user,ap_matched=[i['op']for i in user]==['send','wait','free'],
                            request_edge=edge(q),reply_edge=edge(a)))
    return dict(run=p.name,memory=mem,lens=lif,audio=audio,panel=panel,background=background,ap_requests=len(ap),
        ap_posted=sum(a['side']=='ap' for a in msgs),
        cp_posted=sum(a['side']=='cp' for a in msgs),
        cp_read_and_returned=sum(bool(consumed(a)) for a in msgs if a['side']=='cp'))
if __name__=='__main__':
    p=Path(__file__).resolve().parents[2]/'runs'/sys.argv[1]
    print(json.dumps(chain(p),indent=2))
