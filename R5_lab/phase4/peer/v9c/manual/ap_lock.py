"""Read-only manual lane vs 3003 serialisation report. One completed run.

The 4.00 AppFw +355882c routine locks at +35589cc. It runs
osal_snd_msg at +35589d8 and, for a synchronous request, waits for the
response at +3558a00. It unlocks at +3558a2c. A transport ACK and a
return from the synchronous routine are distinct evidence.
"""
from pathlib import Path
import argparse
import json
import re

from trace_manual import traced, signed


def module_base(lines):
    offsets = {"tv_m": 0x1b708b0, "input": 0x1800da4, "av_m": 0x1b706a0,
               "req3003_call": 0x3565490, "tv_pack": 0x3562014,
               "tv_control":0x2775248, "infra_enter":0x35589c0,
               "infra_locked":0x35589d0, "infra_exit":0x3558a30}
    found = set()
    for line in lines:
        m = re.fullmatch(r"# match (\w+) addr=([0-9a-f]+)",line)
        if m and m[1] in offsets:
            found.add(int(m[2],16) - offsets[m[1]])
    if len(found) > 1:
        raise ValueError("inconsistent AppFw bases or ambiguous probe signature")
    return next(iter(found),None)


# Message addresses are calculated from the original caller SP. The
# generic sender pushes 0xa0 bytes. The AV helper tail-calls it after
# popping its own frame. The ISO builder uses FP = SP+0x40.
BUILDERS = {"req3003_call": (0x38, 24), "tv_pack": (0x20, 12),
            "av_pack": (0x20, 32), "iso_pack": (0x60, 16)}


def staged_locks(events, builders):
    intervals=[]
    pending={}
    for e in events:
        if not e["name"].startswith("infra_"):
            continue
        key=(e["sp"],e["buf"],e["size"])
        if e["name"]=="infra_enter":
            # Reusing SP and the same temporary packet later in the run
            # must never associate an old builder with a new request.
            item=dict(enter=e["t"],sp=key[0],buf=key[1],size=key[2])
            pending[key]=item
            intervals.append(item)
        elif key in pending:
            if e["name"]=="infra_locked":
                pending[key]["locked"]=e["t"]
            else:
                pending.pop(key)["exit"]=e["t"]
    for build in builders:
        off,size=BUILDERS[build["name"]]
        sp=build["sp"]
        first=next((v for v in intervals if v["enter"]>=build["t"] and
                    int(v["sp"],16)==sp-0xa0),None)
        if first and int(first["buf"],16)==sp+off and first["size"]==size:
            first.update(builder=build["name"],built=build["t"])
    for item in intervals:
        item["sends"]=[]
        if "locked" not in item:
            continue
        # Only one thread owns this mutex. Keep other transport calls out.
        item["sends"]=[e["op"] for e in events if e["name"]=="send"
                       and e["shared_path"] and
                       item["locked"]<=e["t"]<item.get("exit",1<<63)]
    return intervals


def inspect(folder):
    folder = Path(folder)
    result = traced(folder)
    lines = (folder / "osal.tsv").read_text(errors="replace").splitlines()
    base = module_base(lines)
    events,builders = [],[]
    def add(t, name, **fields):
        events.append(dict(t=int(t), name=name, **fields))
    for event in result["events"]:
        name = event["source"]
        if name == "ap_stage":
            events.append({k:v for k,v in event.items() if k!="source"})
        if name == "dial_fields":
            add(event["t"],"model_before",handler=event["name"],**event["fields"])
        if name == "ap_command":
            add(event["t"], name, key=event["key"], arg=event["arg"],
                seq=event["seq"], read=event["read"], ret=event["ret"])
        if name == "cp_request_write":
            add(event["t"], name, key=event["key"], value=event["value"], pc=event["pc"])
        if name in ("cp_feedback","ap_consume"):
            add(event["t"],name,key=event["key"],op=event["op"])
    for line in lines:
        v = line.split()
        if len(v)<5 or not v[0].isdigit():
            continue
        name = v[2]
        if name in BUILDERS and len(v)>=13:
            builders.append(dict(name=name,t=int(v[0]),sp=int(v[6],16)))
        if name == "futex" and base is not None:
            stack = [int(r,16)-base for r in v[5:]]
            chain = [pc for pc in stack if 0x16d0000 <= pc <= 0x3710000]
            if chain[:4] == [0x3180f00,0x352bdd8,0x3558a04,0x35654d0]:
                add(v[0],"req3003_future_wait",offsets=[hex(j) for j in chain])
        elif name == "send" and len(v)>10 and v[3]=="90030001" and v[10]=="1":
            add(v[0],"send",op=v[7],token=v[8],
                shared_path=base is not None and int(v[9],16)==base+0x35589dc)
        elif (name == "free" and len(v)>10 and v[3]=="80020002"
              and v[6]=="90030001" and v[7].startswith("3003")
              and v[7].endswith("01") and v[10]=="1"):
            add(v[0],"req3003_reply_free",op=v[7],token=v[8])
        elif name in ("tv_control","tv_coarse"):
            add(v[0],name,arg=signed(int(v[4],16)))
        elif (name in ("infra_enter","infra_locked","infra_exit")
              and len(v)>=13 and v[10]=="90030001"):
            add(v[0],name,sp=v[6],buf=v[11],size=int(v[12],16))
    events.sort(key=lambda e:e["t"])
    txs = [e for e in events if e["name"]=="send" and e["op"]=="30030000"]
    windows = []
    for index, tx in enumerate(txs):
        end = txs[index+1]["t"] if index+1<len(txs) else 1<<63
        later = [e for e in events if tx["t"] < e["t"] < end]
        windows.append(dict(send=tx["t"],token=tx["token"],
            future_wait=[e["t"] for e in later if e["name"]=="req3003_future_wait"],
            reply_free=[e["t"] for e in later if e["name"]=="req3003_reply_free"
                        and e["token"]==tx["token"]],
            exit_sites=[e["t"] for e in later if e["name"]=="req3003_exit"],
            later_sends=sum(e["name"]=="send" for e in later),
            tv_model=[e["arg"] for e in later if e["name"]=="tv_model"],
            tv_sequence=[e["arg"] for e in later if e["name"]=="tv_sequence"],
            tv_execute=[e["t"] for e in later if e["name"]=="tv_execute"],
            tv_pack=[e["arg"] for e in later if e["name"]=="tv_pack"]))
    return dict(run=folder.name,appfw=hex(base) if base is not None else None,
                windows=windows, locks=staged_locks(events,builders), events=events,
                limit="Missing probes are not negative proof. No evidence of exposure application from a model value alone.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    print(json.dumps(inspect(parser.parse_args().folder),indent=2))
