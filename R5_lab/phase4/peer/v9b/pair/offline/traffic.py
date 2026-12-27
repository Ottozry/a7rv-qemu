"""Offline decoder for the two traces, never imported by either machine.
A returned descriptor does not count as a separate response. A matched
reply address and a read prove transport, not application consumption.
"""
from pathlib import Path
from collections import defaultdict,Counter
import argparse,struct
def events(folder):
    for side in ('ap','cp'):
        for row in (folder/(side+'-bus.tsv')).read_text().splitlines():
            t,k,*q=row.split()
            yield (int(t),side,k,q)
def decode(folder):
    msgs=[]
    queued={}
    unread={}
    summaries=Counter()
    for t,s,k,q in sorted(events(folder),key=lambda item:item[0]):
        summaries[(s,k)]+=1
        if k not in ('R','W'):continue
        addr,n,seq=int(q[0],16),int(q[1]),int(q[2])
        raw=q[3] if len(q)>3 else ''
        if k=='R':
            a=unread.pop((s,addr),None)
            if a is not None and 0<n<=a['n']-a['received']:
                if not a['received']:a.update(data=raw,read_seq=seq)
                a['received']+=n
                a['segments']+=1
                if a['received']==a['n']:a.update(read=t)
                else:unread[(s,addr+n)]=a
            continue
        low=addr&0xffffffff
        if not (0x3f80000<=low<0x4000000 and n==32 and len(raw)==64):continue
        where=(low-0x3f80000)%0x20000
        if not (where%32==0 and where%0x2000<0x1ce8 and where<0x4000):continue
        ptr,size,dst,src,status,sync=struct.unpack('<QIIIiQ',bytes.fromhex(raw))
        opposite='cp'if s=='ap'else'ap'
        key=(ptr,size,dst,src)
        if where<0x2000:
            a=queued.pop((opposite,*key),None)
            if a is not None:a.update(ret=t,rc=status,ret_seq=seq)
            continue
        a=dict(t=t,side=s,slot=hex(addr),seq=seq,ptr=ptr,n=size,dst=dst,src=src,status=status,
               sync=sync,read=0,ret=0,data='',rc=None,received=0,segments=0)
        msgs.append(a)
        queued[(s,*key)]=a
        unread[(opposite,ptr)]=a
    return msgs,summaries
def show(a):
    data=bytes.fromhex(a['data'])
    return (f"{a['t']} {a['side']} #{a['seq']} {a['src']:08x}>{a['dst']:08x} {a['n']} "
            f"@{a['ptr']:x} "+' '.join(f'{i[0]:x}' for i in struct.iter_unpack('<I',data[:len(data)//4*4]))+
            f" R={a['read']} ret={a['ret']} rc={a['rc']}")
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('label')
    p.add_argument('--match',type=lambda t:int(t,0))
    a=p.parse_args()
    folder=Path(__file__).resolve().parents[2]/'runs'/a.label
    msgs,counts=decode(folder)
    print(counts)
    for s in ('ap','cp'):
        parts=[m for m in msgs if m['side']==s]
        print(s,len(parts),'read',sum(bool(m['read']) for m in parts),
              'returned',Counter(m['rc']for m in parts))
    if a.match is not None:
        for m in msgs:
            if a.match in (m['dst'],m['src']):print(show(m))
