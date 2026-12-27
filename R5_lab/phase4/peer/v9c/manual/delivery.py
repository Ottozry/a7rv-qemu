"""Verify original exposure notifications within one retained run.

Packet receipt, callback entry, event queue handoff, and completed model
calls are distinct. No thread or UI callback is executed by this script.
"""
import argparse
from collections import defaultdict
from pathlib import Path
import json
import re
from ap_notice import inspect as notice


def delivered(notifications, lines):
    events = []
    for ln in lines:
        v = ln.split()
        if len(v) < 13 or not v[2].startswith("ex_"):
            continue
        _, key, stage = v[2].split("_",2)
        events.append(dict(t=int(v[0]),key=key,stage=stage,x0=int(v[3],16),
                           x1=int(v[4],16),lr=int(v[5],16),sp=int(v[6],16),
                           x19=int(v[7],16),x20=int(v[8],16),x23=int(v[10],16)))
    events.sort(key=lambda e:e["t"])
    if not events:
        return []
    out = []
    for n in notifications:
        if n.get("queue") != "80020002" or "consume" not in n:
            continue
        key = n["key"]
        row = dict(seq=n["seq"],key=key,entered=n["consume"])
        out.append(row)
        if "free" not in n:
            row["gap"] = "no_callback_end"
            continue
        posts = [e for e in events if n["consume"] <= e["t"] <= n["free"]
                 and e["key"] == key and e["stage"] in ("post","drop")]
        if len(posts) != 1:
            row["gap"] = "no_unique_event"
            continue
        post = posts[0]
        if post["stage"] == "drop":
            row["filtered"] = post["t"]
            continue
        obj = post["x0"]
        row.update(obj=f"{obj:x}",post=post["t"])
        # A reused allocation begins a new interval irrespective of event type.
        limit = next((e["t"] for e in events if e["t"] > post["t"]
                      and e["stage"] == "post" and e["x0"]==obj), 1<<63)
        matches = [e for e in events if post["t"]<=e["t"]<limit
                   and e["x20"]==obj and e["key"]==key]
        done = [e for e in matches if e["stage"] == "done"]
        if not obj or len(done)!=1:
            row["gap"] = "no_unique_model_return"
            continue
        row["done"] = done[0]["t"]
        matches = [e for e in matches if e["t"]<=row["done"]]
        if key == "tv":
            take = [e for e in matches if e["stage"]=="take"]
            if len(take)>1:
                row["gap"] = "no_unique_tv_dequeue"
                continue
            if take:
                row["take"] = take[0]["t"]
            # At 25c0a14 X20 is now the local copy. 2e2a6d8 subtracts
            # 0x20 below X29, 2e337ac passes X29+0xf0 as X1, 25c09b0
            # subtracts 0xa0, and 25c09c8 saves X1 in X20. These can
            # identify the same call even when the take probe crossed a
            # translation-block boundary. Do not infer it from time alone.
            data = [e for e in events if e["key"]=="tv" and e["stage"]=="data"
                    and row.get("take",row["post"])<=e["t"]<=row["done"]]
            if len(data)!=1:
                row["gap"]="no_unique_tv_copy"
                continue
            if not take:
                d,ret=data[0],done[0]
                if not (d["sp"]+0xa0==ret["sp"] and d["x20"]==ret["sp"]+0x110
                        and d["x19"]==d["sp"]+0x80
                        and d["lr"]-0x25c0a0c==ret["lr"]-0x2e337e8
                        and ret["lr"]-0x2e337e8==post["lr"]-0x35552f4):
                    row["gap"]="model_stack_mismatch"
                    continue
                row["same_call"]=dict(data_sp=f'{d["sp"]:x}',done_sp=f'{ret["sp"]:x}',
                                      local_copy=f'{d["x20"]:x}',data_t=d["t"])
            val=data[0]["x0"]
            row.update(numerator=val&0xffffffff,denominator=val>>32)
            row["matches"]=(row["numerator"]==n["numerator"]
                            and row["denominator"]==n["denominator"])
        elif key=="iso":
            index=[e for e in matches if e["stage"]=="index"]
            if len(index)!=1:
                row["gap"]="no_unique_iso_index"
                continue
            row.update(index=index[0]["x1"] & 0xffffffff)
            row["matches"]=row["index"]==n.get("iso_model_index")
        elif key=="meter":
            m=[e for e in matches if e["stage"] in ("model","2","done")]
            if [e["stage"] for e in m] != ["model","2","done"]:
                row["gap"]="no_unique_meter_write_sequence"
                continue
            row["model_fields"]=[e["x23"]&0xffffffff for e in m]
        if row.get("matches") is False:
            row["gap"]="model_value_differs"
    return out


CP = {
    "200e": ("tv", 0x892f66, 0x893240, 0x893242, 0x893250,
             {0x8932d0:"num",0x8932dc:"den"}),
    "2036": ("iso", 0x893f26, 0x893fa4, 0x893fa6, 0x893fb2,
             {0x893fe4:"code",0x893fea:"status"}),
    "201d": ("meter", 0x893932, 0x8939ce, 0x893932, 0x89394e,
             {pc:f"b{i}" for i,pc in enumerate(
                 (0x89399a,0x8939a2,0x8939a8,0x8939ae,0x8939b4,0x8939ba))}),
}


def cp_reports(lines):
    pending = {}
    rows = []
    for line in lines:
        if " rep_" not in line:
            continue
        v = line.split()
        if len(v)!=11 or v[8] not in CP:
            continue
        k,pc,val,t = (v[2],v[8]),int(v[4],16),int(v[6],16),int(v[7])
        key,start,old,new,passed,output=CP[v[8]]
        if pc==start:
            pending[k]=dict(t=t,key=key,task=v[2],tick=int(v[0]))
        if k not in pending:
            continue
        item=pending[k]
        if pc==old:
            item["prior"]=val
        if pc==new:
            item["frame"]=val
            rows.append(item)
        if "prior" in item and "frame" in item:
            item["delta"]=(item["frame"]-item["prior"]) & 0xffffffff
        if pc==passed:
            item["gate_write"]=t
            item["gate_value"]=val
        if pc in output and v[3]=="rep_W":
            item.setdefault("first_write",t)
            item[output[pc]]=val
        if key=="iso" and pc in (0x893f2e,0x893f3a,0x893f4a):
            item["source_iso" if pc==0x893f2e else "source_status"]=val
    return rows


def link_sender(rows, notifications, aggregate):
    """Bound candidates to the next same-task output and expose ambiguity."""
    for i,r in enumerate(rows):
        if "first_write" not in r:
            continue
        stop=next((x["t"] for x in rows[i+1:] if x["key"]==r["key"]),1<<63)
        msgs=[n for n in notifications if n["queue"]=="80020002" and n["key"]==r["key"]
              and r["first_write"]<=n["t"]<stop]
        batch=[m["seq"] for m in aggregate if r["first_write"]<=m["t"]<stop]
        if batch:
            r["possible_2040"]=batch
        if len(msgs)!=1:
            r["unpaired"]=len(msgs)
            continue
        msg=msgs[0]
        r["seq"]=msg["seq"]
        if r["key"]=="tv":
            r["matches"]=r.get("num")==msg["numerator"] and r.get("den")==msg["denominator"]
        elif r["key"]=="iso":
            b=bytes.fromhex(msg["prefix"])
            r["matches"]=r.get("code")==b[8] and r.get("status")==b[9]
        elif r["key"]=="meter":
            b=bytes.fromhex(msg["prefix"])
            r["matches"]=len(b)>=14 and all(r.get(f"b{i}")==b[8+i] for i in range(6))


def inspect(folder):
    folder=Path(folder)
    n=notice(folder)
    from traffic import decode
    msgs,_=decode(folder)
    aggregates=[dict(t=m["t"],seq=m["seq"],size=m["n"])
                for m in msgs if m["src"]==0x90030001 and m["dst"]==0x80020002
                and m["data"].startswith("06004020")]
    with (folder/"osal.tsv").open() as f:
        jobs=delivered(n["records"],f)
    with (folder/"cp.tsv").open() as f:
        decisions=cp_reports(f)
    link_sender(decisions,n["records"],aggregates)
    light=[]
    with (folder/"exceptions.log").open(errors="replace") as f:
        for ln in f:
            if "R5CP9 ADC frame=" not in ln:
                continue
            a={k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",ln)}
            if not light or light[-1]["lux_q12"]!=a["lux_q12"]:
                light.append({k:a.get(k) for k in ("host_us","frame","valid","lux_q12")})
    counts=defaultdict(int)
    for r in decisions:
        prefix=r["key"]+"_"
        counts[prefix+"tested"]+=1
        for k in ("gate_write","first_write","matches"):
            if r.get(k):
                counts[prefix+k]+=1
    for r in jobs:
        if "done" in r and "gap" not in r:
            counts[r["key"]+"_done"]+=1
    return dict(run=folder.name,observer=n["observer"],counts=counts,light=light,
                aggregates=aggregates,notifications=n["records"],events=jobs,
                sender=decisions,unmatched=n["unmatched"],
                limit="No model return is inferred from packet delivery. The 2040 payload "
                "has not been decoded. ADC transitions alone do not prove autoexposure. "
                "Missing observations can indicate a disabled or sampled probe.")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(inspect(parser.parse_args().folder),indent=2))
