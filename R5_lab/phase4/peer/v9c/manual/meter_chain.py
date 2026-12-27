"""Correlate instrumented YDET bins, the CP double buffer and CAM_AE.

All timestamps are host microseconds. Only nonzero bins of the copied
vectors are required because zero reads are sampled earlier. A candidate
shift is a numerical match, not direct observation of AA9508's arguments.
"""
import re
from bisect import bisect_left
from collections import defaultdict


def moments(values):
    h=0
    for x in values:
        h=(h*33+x)&0xffffffff
    return sum(values),sum(i*x for i,x in enumerate(values)),f"{h:08x}"


def norms(values):
    # CP aa9508 shift, 414466 invokes 410050(R1=40,R2=16) on
    # non-empty histograms with totals greater than 32768 in this mode.
    total=sum(values)
    if not total:
        return
    for shift in range(16):
        n=total<<shift
        if n<=32768 or n>0x80000000:
            continue
        reciprocal=0x80000000//n
        yield shift,[(((v<<shift)*reciprocal)&0xffffffff)>>15 for v in values]


def sample(rows,idx,start,stop):
    events=rows.get(idx,())
    j=bisect_left(events,(start,))
    k=bisect_left(events,(stop,))
    return events[j:k]


def vector(events,base,target):
    pending={i:v for i,v in enumerate(target) if v}
    if not pending:
        return
    first=None
    seen=set()
    for t,addr,value in events:
        delta=addr-base
        if not (0<=delta<4*len(target)) or delta%4:
            continue
        idx=delta//4
        if idx in seen or value!=target[idx]:
            return
        if not value:
            continue
        seen.add(idx)
        if first is None:
            first=t
        del pending[idx]
        if not pending:
            return dict(start=first,end=t,nonzero=len(seen),base=f"{base:x}")


def reads(log):
    rows=defaultdict(list)
    for ln in log:
        if " meter_" not in ln:
            continue
        v=ln.split()
        if len(v)<10 or v[8]!="2":
            continue
        addr=int(v[5],16)
        if v[2]=="19d9834" and v[3]=="meter_R" and 0xf3c3a700<=addr<0xf3c3a7a0:
            label="hw"
        elif (v[2],v[3]) in (("19d9834","meter_W"),("19d9784","meter_R")) and 0x18d25dc<=addr<0x18d27c4:
            label="buffer_"+v[3][-1]
        elif v[2]=="19d9784" and v[3]=="meter_W" and 0x172aa00<=addr<0x172aaa0:
            label="normalized"
        elif v[2]=="19d82e4" and v[3]=="meter_W" and 0x172a734<=addr<0x172a7d4:
            label="ae_W"
        elif v[2]=="19d82e4" and v[4]=="845a4a" and v[3]=="meter_R":
            label="ae_R"
        elif (v[2]=="19d82e4" and v[3]=="meter_W" and v[4] in ("5f51f0","5f51f8")
              and (0x1f37b6c<=addr<0x1f37bec or 0x1f38468<=addr<0x1f384e8)):
            label="ae_out"
        else:
            continue
        rows[label].append((int(v[7]),addr,int(v[6],16)))
    # The logged same-microsecond order must survive sorting.
    for events in rows.values():
        events.sort(key=lambda v:v[0])
    return rows


def associate(rows,events):
    result=[]
    for i,e in enumerate(events):
        t=e["host_us"]
        stop=events[i+1]["host_us"] if i<len(events)-1 else 1<<63
        r=dict(frame=e["frame"],t=t,hash=e["hash"],count=e["count"],moment=e["moment"])
        result.append(r)
        hw=sample(rows,"hw",t,stop)
        if len(hw)<40 or [a for _,a,_ in hw[:40]]!=list(range(0xf3c3a700,0xf3c3a7a0,4)):
            r["gap"]="no_complete_40_bin_read"
            continue
        values=[v for _,a,v in hw[:40]]
        if moments(values)!=(e["count"],e["moment"],e["hash"]):
            r["gap"]="mmio_does_not_match"
            continue
        r.update(read_start=hw[0][0],read_end=hw[39][0])
        writes=sample(rows,"buffer_W",hw[0][0],stop)
        banks=[a for a in (0x18d25dc,0x18d2724) if vector(writes,a,values)]
        if len(banks)!=1:
            r["gap"]="no_unique_bank"
            continue
        bank=banks[0]
        r["write"]=vector(writes,bank,values)
        rd=vector(sample(rows,"buffer_R",r["write"]["end"],stop),bank,values)
        if not rd:
            r["gap"]="no_driver_read"
            continue
        r["driver"]=rd
        # 86955e copies the first 32 slots to one of two frame records.
        # This is separate evidence when the 845a4a sample has been capped.
        # Do not upgrade this to a directly observed calculation.
        dest=sample(rows,"ae_out",rd["end"],stop)
        outmatches=[]
        for shift,points in norms(values):
            for bank in (0x1f37b6c,0x1f38468):
                match=vector(dest,bank,points[:32])
                if match:
                    outmatches.append((shift,points[:32],match))
        if len({tuple(v) for _,v,_ in outmatches})==1:
            written=min((m for _,_,m in outmatches),key=lambda w:w["end"])
            r["cam_ae_86955e"]=dict(written,possible_shifts=sorted({s for s,_,_ in outmatches}),
                                     hash32=moments(outmatches[0][1])[2])
        choices=[]
        normalized=sample(rows,"normalized",rd["end"],stop)
        for shift,points in norms(values):
            match=vector(normalized,0x172aa00,points)
            if match:
                choices.append((shift,points,match))
        if len({tuple(v) for _,v,_ in choices})!=1:
            r["gap"]="no_unique_normalized_vector"
            continue
        _,points,m=choices[0]
        r.update(normalized=m,possible_shifts=[a for a,_,_ in choices],
                 normalized_hash=moments(points)[2])
        mirror=vector(sample(rows,"ae_W",m["end"],stop),0x172a734,points)
        if not mirror:
            r["gap"]="no_cam_ae_buffer"
            continue
        r["cam_ae_copy"]=mirror
        ae=vector(sample(rows,"ae_R",mirror["end"],stop),0x172a734,points[:14])
        if not ae:
            r["gap"]="no_cam_ae_845a4a_nonzero"
            continue
        r["cam_ae_845a4a"]=ae
    return result


def parse_y(line):
    a=dict(re.findall(r"(\w+)=(\w+)",line))
    return {k:a[k] if k=="hash" else int(a[k])
            for k in ("host_us","frame","count","moment","hash")}
