"""Summarize AP LIRO ADC first conversions from existing logs only.

Run numbers are cumulative. Missing initial ADC activity is explicitly
excluded, so an earlier abort cannot be mistaken for an ADC timeout.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

PEER=Path(__file__).resolve().parents[2]


def conversion(folder):
    gpe=folder/'gpe.log'
    actions=folder/'actions.tsv'
    liro=folder/'liro.tsv'
    if not all(i.exists() for i in (folder/'result.json',gpe,actions,liro)):
        return None
    with gpe.open(errors='replace') as fp:
        head=fp.read(60000)
    if 'ADC_START unit=1 n=1 ' not in head:
        return None
    second='ADC_START unit=1 n=2 ' in head
    frame=any(s.split()[1:2]==['frame'] for s in actions.read_text().splitlines())
    start=None
    log={}
    with liro.open(errors='replace') as fp:
        for line in fp:
            row=line.split()
            if len(row)<5:
                continue
            t=int(row[0])
            if start is not None and row[2:4]==['B','2e9300']:
                log['timeout_us']=t-start
            if len(row)<8 or row[2] not in ('W','R'):
                continue
            addr=int(row[5],16)
            if row[2]=='W' and addr==0xf1041004 and row[7]=='1':
                if start is not None:
                    break
                start=t
            if start is None:
                continue
            if row[2]=='R' and addr==0xf1041004:
                log.setdefault('start_read_us',t-start)
            if addr==0xf104100c and int(row[7],16)&1:
                log.setdefault('irq_status_us' if row[2]=='R' else 'irq_ack_us',t-start)
            if row[2]=='W' and addr==0xf1041044 and row[7]=='0':
                log.setdefault('shutdown_us',t-start)
    return dict(run=folder.name,first_start=start,second=second,frame=frame,**log)


def sample(low,high):
    folders=[]
    for base in ('v9b','v9c'):
        for folder in (PEER/base/'runs').glob('*-*'):
            rid=folder.name.partition('-')[0]
            if rid.isdigit() and low<=int(rid)<=high:
                folders.append((int(rid),folder))
    runs=[]
    for _,folder in sorted(folders):
        row=conversion(folder)
        if row is not None:
            runs.append(row)
    counts=Counter((r['second'],r['frame']) for r in runs)
    return dict(range=[low,high],selected=len(runs),
        summary=[dict(second=k[0],frame=k[1],count=v) for k,v in sorted(counts.items())],
        runs=runs,limit='Only logged ADC1 starts are included. Times are host microseconds, not guest clock deadlines.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--low',type=int,default=60)
    parser.add_argument('--high',type=int,default=144)
    args=parser.parse_args()
    print(json.dumps(sample(args.low,args.high),indent=2))
