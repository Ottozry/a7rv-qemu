"""Read-only trace of one 4.00 board run. No mixed sessions or guest calls.

Use python -B trace_manual.py path/to/a-completed-run. Events use the same
host monotonic microsecond clock. Correlation is conservative: AP polls,
CP receipt, CP change, CP feedback and device application stay separate.
The short bus tap records only the beginning of 4063 compound payloads.
"""
from pathlib import Path
import argparse
import json
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pair/offline"))
from traffic import decode


# CP +10ff770, +10ff874, +10ff888, +10ffa40. Values are dial requests,
# not optical aperture, integration time or effective sensor gain.
DRIVE = {0x401c: "tv", 0x4028: "av", 0x4029: "iso", 0x403c: "shift"}
WRITERS = {(0x33e1ae, 0x157ace4): "tv", (0x33ec24, 0x157acd0): "av",
           (0x33ed6c, 0x157acfc): "iso", (0x33e208, 0x157aca4): "shift"}
MODES = {(0x33dfbc, 0x157abe0): "scene", (0x33e02e, 0x157b764): "iscene",
         (0x33e532, 0x157accc): "iris_drive", (0x33e57e, 0x157ace0): "shutter_drive",
         (0x340ef6, 0x157ad4c): "manual_exposure_mode"}
# 4b8d38..4b8dc0 passes 164eef0 to 898548. The original routine copies
# 0xdbc bytes from 157aa10 at 898568. A copy alone is no AE decision.
SNAPSHOT = {base + addr - 0x157aa10:key
            for base in (0x164eef0, 0x1653c68, 0x16589e0)
            for (_,addr),key in WRITERS.items()}
COPY_SITES = range(0x5f51bc, 0x5f5500)
ARGUMENTS = {"tv_model": (4, 32), "av_model": (4, 32),
             "tv_sequence": (3, 32), "av_sequence": (3, 32),
             "iris_sequence": (3,32), "iso_sequence": (3,32),
             "tv_pack": (4, 8), "av_pack": (4, 32)}
MARKERS = {"tv_execute", "iris_execute", "iso_pack", "req3003_call", "req3003_exit"}
NOTIFY = {0x201b: "av", 0x200e: "tv", 0x2036: "iso", 0x201d: "meter"}
CONTACTS = {0x1f1: "S1", 0xa7: "S2", 0x7090: "AEL", 0x0f000004: "AF_ON"}
INPUTS = {0x1000001c: "front", 0x10000013: "rear_left",
          0x10000016: "rear_right", 0x1000001d: "control",
          0x71ca: "selector", 0x1af: "right", 0x1ac: "ok", 0x1ab: "menu"}


def signed(value, width=32):
    mask = (1 << width) - 1
    i = value & mask
    return i - (1 << width) if i >> (width - 1) else i


def traced(folder):
    folder = Path(folder)
    if not (folder / "result.json").is_file():
        raise ValueError(f"missing completed run metadata in {folder}")
    events = []
    def add(t, source, **info):
        events.append(dict(t=int(t), source=source, **info))

    for line in (folder / "actions.tsv").read_text().splitlines():
        v = line.split()
        if len(v) >= 3 and v[1] in ("test", "switch"):
            add(v[0], "contact", key=v[2])
    for line in (folder / "exceptions.log").read_text(errors="replace").splitlines():
        if "R5CP9 FG " in line:
            data = dict(re.findall(r"(\w+)=([-\da-f]+)", line))
            add(data.pop("host_us"), "fg0", **data)

    rows, _ = decode(folder)
    for item in rows:
        payload = bytes.fromhex(item["data"])
        if len(payload) < 4:
            continue
        word = int.from_bytes(payload[:4], "little")
        src, dst = item["src"], item["dst"]
        op = word >> 16
        fields = dict(seq=item["seq"], read=item["read"], ret=item["ret"],
                      rc=item["rc"], packet=item["data"], size=item["n"])
        if (item["side"] == "cp" and dst == 0x807a0020 and src == 0x90040193
                and word in CONTACTS and len(payload) >= 12):
            add(item["t"], "cp_contact", key=CONTACTS[word], code=hex(word),
                level=int.from_bytes(payload[8:12], "little"), **fields)
        elif item["side"] == "cp" and dst == 0x811b02aa and len(payload) >= 12:
            if (word | 0x10000000) not in INPUTS:
                continue
            add(item["t"], "cp_dial", channel=hex(word), sender=hex(src),
                amount=signed(int.from_bytes(payload[4:8], "little")), **fields)
        elif (src, dst) == (0x80020002, 0x90030001) and word & 255 == 5:
            if op in DRIVE and len(payload) >= 9:
                arg = payload[8] if op == 0x4029 else signed(payload[8], 8)
                details={}
                if op==0x4028 and len(payload)>=14:
                    # 355bcf8 clears the step and moves the alternate
                    # input to +12. Never use the pack site's W1 alone.
                    details=dict(iris_mode=payload[9],iris_body_12=int.from_bytes(payload[12:14],"little"))
                add(item["t"], "ap_command", key=DRIVE[op], op=hex(op), arg=arg, **details, **fields)
            elif op == 0x4063:
                add(item["t"], "ap_batch_prefix", **fields)
        elif (src, dst) == (0x90030001, 0x80020002) and word & 255 == 6 and op in NOTIFY:
            add(item["t"], "cp_feedback", key=NOTIFY[op], op=hex(op), **fields)

    previous = {}
    with (folder / "cp.tsv").open() as log:
        for row in log:
            v = row.split()
            if len(v) < 7:
                continue
            if v[3] == "reference" and v[4] in ("a97d6a", "a97d8e", "a97db0"):
                add(v[6], "cp_ring_task", task=v[2], pc=v[4])
                continue
            if len(v) < 8 or v[3] not in ("pig_W", "manual_W","pig_R","manual_R"):
                continue
            pc, addr = int(v[4], 16), int(v[5], 16)
            if (pc,addr) in MODES and v[3].endswith("_W"):
                name,key = "cp_mode_write", MODES[pc,addr]
            elif (pc,addr) in WRITERS and v[3].endswith("_W"):
                name,key = "cp_request_write", WRITERS[pc,addr]
            elif addr in SNAPSHOT and pc not in COPY_SITES:
                name,key = "cp_snapshot_" + v[3][-1], SNAPSHOT[addr]
            else:
                continue
            value = signed(int(v[6], 16))
            add(v[7], name, key=key, task=v[2], pc=v[4],
                address=v[5], value=value, prior_observation=previous.get((name,key)))
            previous[name,key] = value

    repeats = {}
    with (folder / "osal.tsv").open() as log:
        for row in log:
            v = row.split()
            if len(v) < 5 or not v[0].isdigit():
                continue
            name = v[2]
            if name == "input" and len(v) >= 7 and int(v[3],16) in CONTACTS:
                key = CONTACTS[int(v[3],16)]
                if v[5] == v[6] == "1":
                    d = repeats.setdefault(key, dict(first=int(v[0]), count=0))
                    d.update(last=int(v[0]), count=d["count"] + 1)
                else:
                    add(v[0], "ap_contact", key=key, code=v[3], value=v[5], previous=v[6])
            elif name == "input" and len(v) >= 7 and int(v[3],16) in INPUTS:
                add(v[0], "ap_input", key=INPUTS[int(v[3],16)],
                    code=v[3], value=signed(int(v[5],16)), previous=v[6])
            elif name == "dial_args":
                add(v[0], name, assignment=v[3], step=signed(int(v[4],16)), kind=v[5])
            elif name in ("av_m", "tv_m", "av", "tv", "tv_step"):
                add(v[0], "ap_handler", name=name, step=signed(int(v[4],16)))
            elif name == "dial_fields":
                add(v[0], name, name=v[3], fields=dict(t.split("=",1) for t in v[4:] if "=" in t))
            elif name in ARGUMENTS:
                index, width = ARGUMENTS[name]
                add(v[0], "ap_stage", name=name, arg=signed(int(v[index],16), width))
            elif name in MARKERS:
                add(v[0], "ap_stage", name=name)
            elif name == "consume" and int(v[3],16) in NOTIFY:
                add(v[0], "ap_consume", key=NOTIFY[int(v[3],16)], op=v[3], words=v[4:])

    events.sort(key=lambda e:e["t"])
    fg_links = []
    edges = [e for e in events if e["source"] == "fg0" and "edge" in e]
    for j, edge in enumerate(edges):
        stop = edges[j+1]["t"] if j+1 < len(edges) else 1 << 63
        cursor = edge["t"]
        link = {"edge": edge["edge"], "direction": int(edge["delta"]), "start": cursor}
        for name, pred in [
            ("fg0", lambda e: e.get("sampled") == edge["edge"]),
            ("cp_dial", lambda e: e["channel"] == "0x13" and e["sender"] == "0x90bb02f4"
              and e["amount"] * link["direction"] > 0 and e["read"] and e["ret"] and e["rc"] == 0),
            ("ap_input", lambda e: e["code"] == "10000013" and e["value"] == link["raw"]),
            ("dial_args", lambda e: e["assignment"] == "528" and e["kind"] == "1"
              and e["step"] * link["direction"] > 0),
            ("ap_handler", lambda e: e["name"] == "tv_m" and e["step"] == link["steps"]),
        ]:
            hit = next((e for e in events if cursor <= e["t"] < stop and e["source"] == name and pred(e)), None)
            if hit is None:
                link["missing"] = name
                break
            cursor = hit["t"]
            link[name] = cursor
            if name == "cp_dial":
                cursor = max(hit["read"], cursor)
                link.update(raw=hit["amount"], seq=hit["seq"])
            if name == "dial_args":
                link["steps"] = hit["step"]
        fg_links.append(link)
    return dict(run=folder.name, fg_to_handler=fg_links, ap_repeats=repeats, events=events,
                limit="Request writes and AP handlers do not establish sensor application.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    print(json.dumps(traced(parser.parse_args().run), indent=2))
