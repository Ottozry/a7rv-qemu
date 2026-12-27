"""Offline validation and changes of IMX serial transfers. No device access."""
from pathlib import Path
import re,sys,struct
from collections import Counter
B=Path(__file__).resolve().parent

def decode(w):
    i=0
    while i<len(w):
        if w[i]==0 and i:return
        if w[i]!=129 or i+5>len(w):raise ValueError('header %d'%i)
        n,op,addr=struct.unpack_from('>BBH',w,i+1)
        if n<4 or i+2+n>len(w) or op not in (0x81,0x82):raise ValueError('command %d'%i)
        payload=w[i+5:i+2+n]
        if op==130 and len(payload)%4:raise ValueError('turnaround')
        if addr+len(payload)//(1 if op==129 else 4)>65536:raise ValueError('wrap')
        yield op,addr,payload
        i+=n+2
    raise ValueError('missing stop')

def transactions(p):
    prev=0
    with (p/'exceptions.log').open('rb')as f:
        for line in f:
            if not line.startswith(b'R5CP9 SENSOR tx='):continue
            m=re.fullmatch(rb'R5CP9 SENSOR tx=(\d+) time=(\d+) host_us=(\d+) wire=([a-f0-9]+)\s*',line)
            if not m:raise ValueError('packet format')
            n,t,h=map(int,m.groups()[:3])
            if n!=prev+1:raise ValueError('sequence gap')
            prev=n
            yield n,t,h,list(decode(bytes.fromhex(m[4].decode())))

def written(p):
    state={}
    for n,t,h,commands in transactions(p):
        touched={}
        for op,addr,data in commands:
            if op!=129:continue
            for j,v in enumerate(data):touched[addr+j]=v
        changed={a:b for a,b in touched.items() if a in state and state[a]!=b}
        state.update(touched)
        yield n,t,h,changed,touched,dict(state)

def inspect(idx):
    p,=(B/'runs').glob(str(idx)+'-*')
    changes=Counter()
    slots=Counter()
    total=0
    for total,t,h,diff,touched,state in written(p):
        changes.update(diff.keys())
        slots.update(touched.keys())
        if diff and total<100:
            print('%03d %d '%(total,h)+' '.join('%04x:%02x'%(a,v) for a,v in list(diff.items())[:22]))
    print(p.name,'transfers',total,'registers',len(slots),'varying',len(changes))
    print(' '.join('%04x=%d'%(a,n)for a,n in changes.most_common(40)))
if __name__=='__main__':
    for arg in sys.argv[1:]:inspect(int(arg))
