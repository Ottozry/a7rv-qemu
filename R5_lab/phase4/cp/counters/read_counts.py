"""Read only intact R5_CP_COUNT records from a virtual machine serial file."""
from pathlib import Path
import argparse
from collections import Counter
import json
import re

def scan(text):
    pattern=r"R5_CP_COUNT ([A-Za-z0-9_.+-]+) accepted=(\d+) released=(\d+) retained=(\d+) inflight=(\d+) rejected=(\d+) faulted=([01])$"
    snapshots=[]
    diagnostics=[]
    rows=text.splitlines()
    for i,row in enumerate(rows,1):
        if 'R5_CP_COUNT ' not in row:continue
        m=re.search(pattern,row)
        if not m:
            diagnostics.append([i,'incomplete'])
            continue
        a,r,n,f,s,fault=map(int,m.groups()[1:])
        if a!=r+n+f or (n!=0)!=(fault!=0):
            diagnostics.append([i,'inconsistent'])
            continue
        snap=dict(line=i,label=m[1],accepted=a,released=r,retained=n,inflight=f,rejected=s,faulted=fault)
        if snapshots and any(snap[k]<snapshots[-1][k] for k in ('accepted','released','retained','rejected','faulted')):
            diagnostics.append([i,'counter regression'])
            continue
        snapshots.append(snap)
    log_re=re.compile(r'VIRTUAL_CP_SKIPPED [^\r\n]*? bytes=(\d+) [^\r\n]*? sequence=(\d+) released=1 CP_business_complete=0')
    rows_by_seq={int(m[2]):int(m[1]) for m in log_re.finditer(text)}
    summary=dict(samples=snapshots,discarded=diagnostics,debugfs_ready='R5_CP_COUNTERS ready=1' in text,
                 length_counts_of_intact_notifications=dict(sorted(Counter(rows_by_seq.values()).items())),
                 highest_sequence_seen=max(rows_by_seq,default=None),
                 snapshot_unavailable=text.count('R5_CP_COUNT_UNAVAILABLE'),
                 snapshot_unstable=text.count('R5_CP_COUNT_MOVING'),
                 cp_business_reply_confirmed=False)
    return summary

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log',type=Path)
    args=parser.parse_args()
    print(json.dumps(scan(args.log.read_text(encoding='utf-8',errors='replace')),indent=2))
