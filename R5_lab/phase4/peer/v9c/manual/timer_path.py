"""Read-only AppFw Power Save Start Time and UPM request correlation.

The sequence_boot defaults are applied without reading the menu getter.
Other sequences release an old handle and then submit their own request.
Timer selection, actual accepted registration and elapsed expiry differ.
"""
import argparse
import json
from pathlib import Path
import struct
from ap_lock import module_base


def seconds_table():
    """Decode the 4.00 signed byte switch and the selected MOV W2,#seconds."""
    lib=next(Path(__file__).resolve().parents[5].glob("*_A7R5_4.00/fs/nflasha15/lib/appFw.so"))
    with lib.open("rb") as f:
        f.seek(0x35b1848)
        if struct.unpack("<6I",f.read(24))!=(0xf000aee0,0x9105b000,0x38614800,
                                              0x10000061,0x8b208820,0xd61f0000):
            raise ValueError("changed APO1 seconds switch")
        f.seek(0x4b9016c)
        targets=[0x35b1860+4*n for n in struct.unpack("12b",f.read(12))]
        result={}
        for i,pc in enumerate(targets):
            if pc in (0x35b18e8,0x35b18d0):
                continue
            f.seek(pc)
            word,branch=struct.unpack("<II",f.read(8))
            if word & 0xffe0001f != 0x52800002:
                raise ValueError(f"timer case {i}: expected MOV W2")
            if pc!=0x35b1860 and branch!=(0x14000000|(((0x35b1864-pc-4)//4)&0x3ffffff)):
                raise ValueError(f"timer case {i}: unexpected branch")
            result[i]=(word>>5)&0xffff
        return result


def trace(lines, table, base=None):
    names=("x0","x1","lr","sp","x19","x20","x21","x23","x25","x26")
    data=[]
    for ln in lines:
        v=ln.split()
        if len(v)!=13 or not v[0].isdigit() or not v[2].startswith("off_"):
            continue
        data.append(dict(t=int(v[0]),probe=v[2][4:],
                         **dict(zip(names,(int(x,16) for x in v[3:])))))
    data.sort(key=lambda d:d["t"])
    sequence={}
    calls={}
    related={}
    all_calls=[]
    upm=[]
    timers=[]
    choices=[]
    def same_image(e,lr):
        return base is not None and e["lr"]==base+lr
    for e in data:
        t,stage,sp=e["t"],e["probe"],e["sp"]
        if stage=="pref":
            sequence[sp]=dict(pref_t=t,pref=e["x19"]&0xffffffff)
            choices.append(sequence[sp])
        elif stage=="apply" and sp in sequence:
            sequence[sp].update(apply_t=t,applied=e["x19"]&0xffffffff)
        elif stage=="commit":
            idx=e["x1"]&0xffffffff
            entry=dict(t=t,idx=idx,seconds=table.get(idx),sp=f"{sp:x}",
                       expected_caller=same_image(e,0x35166e8))
            calls[sp]=entry
            all_calls.append(entry)
            frame=(e["x0"]-sp,e["x19"]-sp)
            if frame==(0x80,0x88):
                entry["source"]="sequence_set_power_save_start_time"
                pref=sequence.pop(sp+0x40,None)
                if pref:
                    entry.update(pref)
                    entry["matches_choice"]=entry.get("applied")==idx
            elif frame==(0x150,0x170):
                entry["source"]="sequence_boot"
            else:
                entry["frame_offsets"]=frame
        elif stage=="upm" and e["x21"]==0x80924220:
            op=e["x25"]
            q=dict(t=t,op=f"{op:08x}",arg=e["x23"],expected_sender=same_image(e,0x35ade1c))
            upm.append(q)
            related[sp]=q
            if op==0x920118 and sp+0x90 in calls:
                entry=calls[sp+0x90]
                entry["request"]=q
                entry["matches_seconds"]=entry["seconds"]==q["arg"]
        elif stage=="ack" and sp in related:
            q=related.pop(sp)
            if q["op"]=="00920118" and sp+0x90 in calls:
                q["ack_t"]=t
                q["transport"]=e["x0"] & 0xffffffff
                q["expected_ack"]=same_image(e,0x35ade30)
            else:
                q.update(ack_t=t,transport=e["x0"]&0xffffffff)
        elif stage=="handle" and sp+0x30 in calls:
            q=calls[sp+0x30].get("request")
            if q and "ack_t" in q:
                q.update(handle_t=t,handle=f'{e["x1"]:x}')
        elif stage in ("done","ignored") and sp in calls:
            entry=calls.pop(sp)
            if stage=="ignored":
                entry["ignored"]=t
                continue
            entry.update(done_t=t,result=e["x0"]&0xffffffff,
                         expected_return=same_image(e,0x35b1888))
            q=entry.get("request",{})
            entry["registration_verified"]=bool(entry["expected_caller"] and
                entry["expected_return"] and entry.get("matches_seconds")
                and q.get("expected_sender") and q.get("expected_ack")
                and q.get("transport")==0 and entry["result"]==0
                and q.get("handle") not in (None,"0"))
        elif stage=="timer_ms":
            timers.append(dict(t=t,timer=e["x0"],milliseconds=e["x1"]&0xffffffff))
    return dict(choice=choices,commits=all_calls,upm=upm,separate_ms=timers,
                verified_seconds=[e["seconds"] for e in all_calls if e.get("registration_verified")])


def inspect(folder):
    folder=Path(folder)
    lines=(folder/"osal.tsv").read_text(errors="replace").splitlines()
    build=json.loads((folder/"result.json").read_bytes())
    base=module_base(lines)
    table=seconds_table()
    return dict(run=folder.name,observer=build.get("observer"),
                appfw=hex(base) if base is not None else None,seconds_table=table,
                **trace(lines,table,base),
                limit="A nonzero returned UPM handle confirms registration only. "
                "Cancellation, later expiry and cold-boot persistence require separate evidence.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    print(json.dumps(inspect(parser.parse_args().folder),indent=2))
