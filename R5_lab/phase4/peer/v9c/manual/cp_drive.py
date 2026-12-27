"""Offline 4.00 exposure request, CP data and CAM_AE evidence.

Input files remain unchanged. The instrumented CAM_AE fields describe a
request and a possible override, not actual sensor integration or gain.
"""
from collections import defaultdict
from pathlib import Path
import argparse
import json
from trace_manual import SNAPSHOT, WRITERS, signed, traced

CAM_BIZ_RCV = "19d90a4"
CAM_AE = "19d82e4"
READERS = {0x860d36: "iso", 0x8613d2: "av", 0x861c06: "tv"}
INTERNAL = {
    0x860d3a: ("iso", "copy", 32), 0x860d54: ("iso", "override", 32),
    0x8613d8: ("av", "delta", 16), 0x8613e0: ("av", "remember", 32),
    0x86142a: ("av", "override", 16), 0x861c02: ("tv", "previous", 32),
    0x861c0c: ("tv", "delta", 8), 0x861c14: ("tv", "remember", 32),
    0x861c28: ("tv", "override", 8), 0x861c3a: ("tv", "clear", 8),
}


def read_cp(file):
    tables = defaultdict(list)
    with file.open() as f:
        for line in f:
            v = line.split()
            if len(v) < 8 or v[3] not in ("pig_R", "pig_W", "ae_R", "ae_W"):
                continue
            task, pc, addr = v[2], int(v[4], 16), int(v[5], 16)
            width = 32
            if (task == CAM_BIZ_RCV and v[3].endswith("_W")
                    and (pc, addr) in WRITERS):
                key, stage = WRITERS[pc, addr], "write"
            elif (task == CAM_AE and v[3].endswith("_R") and pc in READERS
                  and SNAPSHOT.get(addr) == READERS[pc]):
                key, stage = READERS[pc], "read"
            elif task == CAM_AE and pc in INTERNAL:
                key, stage, width = INTERNAL[pc]
                if v[3][-1] != ("R" if stage == "previous" else "W"):
                    continue
            else:
                continue
            stream = v[3].split("_")[0]
            row = dict(t=int(v[7]), task=task, pc=v[4], address=v[5], key=key,
                       tick=int(v[0]), cpu=int(v[1]),
                       stage=stage, value=signed(int(v[6], 16), width))
            if stream == "ae" and len(v) >= 10:
                row["occurrence"] = int(v[9])
            tables[pc, stream].append(row)
    # The dedicated observer and generic trace can report the same CPU
    # instruction with different clock stamps. Select one stream per PC.
    records, sources = [], {}
    for pc in sorted({pc for pc, label in tables}):
        source = "ae" if (pc, "ae") in tables else "pig"
        sources[f"{pc:x}"] = source
        records.extend(tables[pc, source])
    return sorted(records, key=lambda e: e["t"]), sources


def correlate(events, records):
    drive = []
    feedback = []
    for e in events:
        if e["source"] in ("ap_command", "ap_batch_prefix"):
            drive.append(e)
        if e["source"] in ("cp_feedback", "ap_consume"):
            feedback.append(e)
    links = []
    for i, cmd in enumerate(drive):
        if cmd["source"] != "ap_command" or cmd["key"] not in ("tv", "av", "iso"):
            continue
        key = cmd["key"]
        stop = next((e["t"] for e in drive[i+1:]
                     if e.get("key") == key or e["source"] == "ap_batch_prefix"),
                    1 << 63)
        token = int.from_bytes(bytes.fromhex(cmd["packet"])[4:8], "little")
        link = dict(t=cmd["t"], key=key, op=cmd["op"], seq=cmd["seq"],
                    arg=cmd["arg"], token=f"{token:08x}",
                    read=cmd["read"], ret=cmd["ret"], rc=cmd["rc"])
        links.append(link)
        if not cmd["read"] or cmd["rc"] != 0:
            link["gap"] = "incomplete_transport"
            continue
        writes = [v for v in records if v["key"] == key and v["stage"] == "write"]
        candidates = [v for v in writes if cmd["read"] <= v["t"] < stop]
        if len(candidates) != 1:
            link["gap"] = "no_write" if not candidates else "ambiguous_write"
            continue
        w = candidates[0]
        link["writer"] = w
        prev = next((v for v in reversed(writes) if v["t"] < cmd["t"]), None)
        if key == "iso":
            link["accepted_arg_matches"] = w["value"] == cmd["arg"]
        elif prev:
            link["observed_accumulator_delta"] = signed(w["value"]-prev["value"])
            link["accepted_arg_matches"] = link["observed_accumulator_delta"] == cmd["arg"]
        if link.get("accepted_arg_matches") is False:
            link["gap"] = "writer_value_mismatch"
            continue
        samples = [v for v in records if v["key"] == key and v["stage"] == "read"]
        before = next((v for v in reversed(samples) if v["t"] < cmd["t"]), None)
        after = next((v for v in samples if w["t"] < v["t"] < stop
                      and v["value"] == w["value"]), None)
        if not after:
            link["gap"] = "matching_cam_ae_read_not_observed"
            continue
        link["reader"] = after
        if before:
            link["before"] = before
        if not before or after["value"] == before["value"]:
            link["gap"] = "no_observed_input_change"
            continue
        end = next((v["t"] for v in samples if v["t"] > after["t"]), stop)
        # The next unchanged read may have been omitted. Mandatory stores
        # and reads have matching per-PC counters on the same CPU. Optional
        # branches have separate counts, so restrict them to the same tick.
        def same_invocation(v):
            if v.get("cpu") != after.get("cpu"):
                return False
            if (v["stage"] in ("copy", "delta", "remember")
                    and "occurrence" in after and "occurrence" in v):
                return v["occurrence"] == after["occurrence"]
            return v.get("tick") == after.get("tick")

        link["nearby_cam_ae_stores"] = [
            v for v in records if v["key"] == key
            and v["stage"] in ("copy", "delta", "remember", "override", "clear")
            and after["t"] <= v["t"] < min(end, stop) and same_invocation(v)][:8]
    return links, feedback


def inspect(folder):
    folder = Path(folder)
    raw = traced(folder)
    result = json.loads((folder / "result.json").read_bytes())
    records, sources = read_cp(folder / "cp.tsv")
    links, feedback = correlate(raw["events"], records)
    changes = []
    previous, counts = {}, defaultdict(int)
    for v in records:
        name = v["key"] + "_" + v["stage"]
        counts[name] += 1
        if v["stage"] == "write" or previous.get(name) != v["value"]:
            changes.append(v)
        previous[name] = v["value"]
    return dict(run=folder.name, observer=result.get("observer"), sources=sources,
                counts=counts, cp_observations=changes, links=links,
                batch_prefixes=[e["t"] for e in raw["events"]
                                if e["source"] == "ap_batch_prefix"],
                feedback=feedback, fg_to_handler=raw["fg_to_handler"],
                limit="Samples may be sparse. A batch prefix is not a decoded command. "
                      "A match in one transaction window is not final device application.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(inspect(parser.parse_args().folder), indent=2))
