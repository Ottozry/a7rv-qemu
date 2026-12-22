"""Recheck the four single-request experiments, offline and read-only."""
from pathlib import Path
import hashlib,json,re
D=Path(__file__).resolve().parent
def check(condition,reason):
    if not condition:raise ValueError(reason)

def case(name):
    p=D/'runs'/name
    j=json.loads((p/'guest.json').read_bytes())
    raw=(p/'guest.log').read_bytes()
    check(j['log_sha256']==hashlib.sha256(raw).hexdigest() and not j['panic'],name)
    s=raw.decode(errors='replace').replace('\r','')
    caller=re.search(r'R5_CP_CALLER dst=0x912503d0 seq=(\d+) tid=(\d+) comm=AppFw\b',s)
    check(caller,name+' caller')
    req=re.search(r'R5_CP_CLASS bin=\d+ src=(0x811d6[0-9a-f]{3}) dst=0x912503d0 cmd=0x4 bytes=8 seq='+caller[1]+r' hits=1\b',s)
    check(req,name+' shape')
    trace=(p/'queues.log').read_bytes()
    q=trace.decode('ascii')
    check('# complete=1' in q,name+' trace')
    pos=0
    def event(key,detail=''):
        nonlocal pos
        m=re.search(r't_us=(\d+) ev='+key+r' [^\n]*'+detail,q[pos:])
        check(m,name+' missing '+key)
        pos+=m.end()
        return int(m[1])
    event('command','cmd=0x4')
    event('source','src='+req[1])
    event('send','q=0x912503d0')
    sent=event('sent','rc=0')
    wait=event('receive','q='+req[1]+' timeout=0xffffffff')
    end=delta=None
    if name in ('silent','control'):
        check('ev=received ' not in q and 'R5_PEER_DELIVERY' not in s,name+' unexpected response')
        check(re.search(r'R5_TS_ROW tid='+caller[2]+r' .*name=AppFw .*w=osal_rcv_msg_tmo>osal_rcv_msg_tmo',s),name+' sleep')
    else:
        check('R5_PEER_DELIVERY' in s and 'src=0x912503d0 dst='+req[1]+' cmd=4 status=0 bytes=8 rc=0' in s,name+' peer')
        delta=event('received','rc=0')-wait
        event('command_match')
        event('status_ok')
        event('released','rc=0')
        event('close_result','rc=0')
        event('end','rc=-1024')
        end=-1024
    return dict(name=name,tid=int(caller[2]),task='AppFw',dest='0x912503d0',cmd=4,size=8,
                reply_queue=req[1],sent_us=sent,wait_us=wait,receive_latency_us=delta,
                early_exit_result=end,ramfs=j['ramfs'],guest_log=j['log_sha256'],
                trace=hashlib.sha256(trace).hexdigest(),trace_plugin=j['peer_trace'])

def verify():
    rows=[case(n) for n in ['silent','control','delayed','prompt']]
    origin=json.loads((D.parent/'menu/runs/origin/guest.json').read_bytes())
    check(rows[0]['ramfs']==origin['ramfs'],'baseline changed')
    check(len({r['trace_plugin'] for r in rows})==1,'observer mismatch')
    check(rows[2]['receive_latency_us']>2900000 and rows[3]['receive_latency_us']<500000,'delay control')
    return rows

if __name__=='__main__':
    print(json.dumps(verify(),indent=2))
