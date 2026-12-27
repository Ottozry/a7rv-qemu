"""Read the original 4.00 UPM event and verify its local enum definitions."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import struct
from power_path import inspect as examine_power


def sections(b):
    if b[:6]!=b"\x7fELF\x02\x01":
        raise ValueError("expected ELF64 LE")
    off=struct.unpack_from("<Q",b,40)[0]
    size,count,strings=struct.unpack_from("<HHH",b,58)
    entries=[struct.unpack_from("<II4QII2Q",b,off+i*size) for i in range(count)]
    area=lambda e:b[e[4]:e[4]+e[5]]
    names=area(entries[strings])
    return {names[e[0]:].split(b"\0",1)[0].decode():area(e) for e in entries}


def local_codes():
    lib=next(Path(__file__).resolve().parents[5].glob("*_A7R5_4.00/fs/nflasha15"))
    source=(lib/"scenario/AVBB_SCN_START_AUDIO.so").read_bytes()
    sec=sections(source)
    abbrev,di,ds=[sec[n] for n in (".debug_abbrev",".debug_info",".debug_str")]
    # DW_TAG_enumerator with DW_AT_name (strp), DW_AT_const_value (data1).
    if abbrev[552:561]!=bytes.fromhex("2a2800030e1c0b0000"):
        raise ValueError("changed enum abbreviation")
    codes={}
    for addr in range(0x1a82,0x1c40):
        if di[addr]!=42:
            continue
        name=struct.unpack_from("<I",di,addr+1)[0]
        text=ds[name:].split(b"\0",1)[0]
        if not text.startswith((b"OFF_BY_",b"OFF_TYPE_",b"OFF_REBOOT",b"OFF_NOREBOOT")):
            continue
        codes[text.decode()]=dict(value=di[addr+5],debug_info=f"{addr:x}",debug_str=f"{name:x}")
    if any(codes[k]["value"]!=n for k,n in (("OFF_BY_KEY",7),("OFF_BY_APO1",8),
           ("OFF_BY_APO2",9),("OFF_TYPE_DEFAULT",26),("OFF_NOREBOOT",33))):
        raise ValueError("unknown UPM enums")
    with (lib/"lib/appFw.so").open("rb") as stream:
        # 35b211c calls 35ae2cc to translate model reason -> UPM reason.
        header=stream.read(64)
        ph=struct.unpack_from("<Q",header,32)[0]
        size,count=struct.unpack_from("<HH",header,54)
        for i in range(count):
            stream.seek(ph+i*size)
            kind,_,off,va,_,length=struct.unpack_from("<II4Q",stream.read(size))
            if kind==1 and va<=0x5698838 and 0x5698838+53*16<=va+length:
                stream.seek(off+0x5698838-va)
                break
        else:
            raise ValueError("reason map outside ELF loadable segments")
        mapping={}
        for i in range(53):
            model,wire=struct.unpack_from("<II",stream.read(16))
            mapping[wire]=model
    if any(mapping.get(j)!=k for j,k in ((7,14),(8,17),(9,18))):
        raise ValueError("unexpected AppFw reason map")
    return codes,mapping,hashlib.sha256(source).hexdigest()


def inspect(folder):
    folder=Path(folder)
    p=examine_power(folder)
    codes,mapping,sha=local_codes()
    events=[]
    with (folder/"osal.tsv").open() as f:
        for line in f:
            v=line.split()
            if (len(v)<8 or v[2]!="upm_off_factor" or v[4]!="80920021"
                    or not v[-1].startswith("data=1:920141,")):
                continue
            _,factor,kind,wake,*_=[int(x,16) for x in v[-1][7:].split(",")]
            event=dict(t=int(v[0]),factor=factor,type=kind,reboot=wake,model=mapping.get(factor))
            event["enum"]={k:c for k,c in codes.items() if (
                (k.startswith("OFF_BY_") and c["value"]==factor)
                or (k.startswith("OFF_TYPE_") and c["value"]==kind)
                or (k.startswith(("OFF_REBOOT","OFF_NOREBOOT")) and c["value"]==wake))}
            events.append(event)
    with (folder/"ap.log").open(errors="replace") as f:
        transitions=[v.strip() for v in f if "open screen:" in v and "shutdown" in v]
    return dict(run=folder.name,observer=p["observer"],appfw=p["appfw"],
                enum_source="fs/nflasha15/scenario/AVBB_SCN_START_AUDIO.so",
                enum_source_sha256=sha,boot_probe=p["probes"],
                physical_power=[r for r in p["observations"] if r["key"]=="2"],
                events=events,shutdown_pages=transitions,
                limit="A UPM event identifies an off reason. The exact timer owner and "
                "power depth are not inferred. The default and unknown type share 0x1a.")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    print(json.dumps(inspect(parser.parse_args().folder),indent=2))
