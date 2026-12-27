"""Reconstruct observed 4.00 Tv result changes, without running guest code.

The locally converted value, the VD mirror and both CP-to-AP paths have
different lifetimes. A matching value does not identify its cause.
"""
from collections import Counter
from pathlib import Path
import argparse
import json
import struct
from ap_notice import inspect as notice_report

RAW = 0x1729fd0
RESULT = 0x1f0b6ec
MIRROR = 0x1f1190c
TV_NUM_PC, TV_DEN_PC = 0x85e904, 0x85e910
REPORT_NUM_PC, REPORT_DEN_PC = 0x893094, 0x893096


def check_firmware():
    fw = next(Path(__file__).resolve().parents[5].glob("*_A7R5_4.00"))
    signatures = {
        0x834946: "4af63000c0f2f0107047",
        0x83495a: "49f66c60c0f272107047",
        0x834a36: "40f65020c0f2f1107047",
        0x31ef82: "b5f864010a90",
        0x31f33e: "0bf56d600bf6b8620bf6bc63",
        0x31f354: "40f136f3",
        0x33aa34: "00eb4003b0f5805f18d842f27f00",
        0x33aa4a: "1da3001233f810e0",
        0x33aa5a: "aefb03304fead00c0ceb8c00aeeb4000f0b1",
        0x33aa70: "42f67f70181ac31700eb136040f6d0730012c0f2d50353f82040",
        0x33aaa2: "28b14ff00a0e05e00124e64602e04ff0010e6446a1f800e01460d0bd",
        0x85fa2a: "05f087fc",
        0x865358: "d5f66af337f80a0c288000982060",
        0x863e50: "40f6e86294f8fb59204691f5b0e9",
        0x85e900: "b9f8b81ea8f8da10d9f8bc1ea8f8dc10c8f8e010",
        0x893094: "02804380",
    }
    with (fw / "fs/nflasha8/cpapp-b.bin").open("rb") as f:
        for pc, expected in signatures.items():
            f.seek(pc - 0x108000)
            if f.read(len(expected)//2).hex() != expected:
                raise ValueError(f"unknown CP code at {pc:x}")
        f.seek(0x33aac0 - 0x108000)
        slow = struct.unpack("<16H", f.read(32))
        f.seek(0xd50fd0 - 0x108000)
        fast = struct.unpack("<51I", f.read(204))
    return len(signatures), slow, fast


def decode_time(raw, slow, fast):
    """Diagnostic table lookup at CP 33aa30. Never used as a device input."""
    is_fast = raw > 0x1000
    n = 3*raw - (0x2f7f if is_fast else 0x207f)
    index = (n + (255 if n < 0 else 0)) >> 8
    table = fast if is_fast else slow
    if not 0 <= index < len(table):
        return None
    val = table[index]
    a, b = (1, val//10) if val % 10 == 0 else (10, val)
    num, den = (a,b) if is_fast else (b,a)
    return dict(index=index, table="fast" if is_fast else "slow",
                numerator=num, denominator=den)


def field(address, size, value, target, length):
    if address <= target and target + length <= address + size:
        return value >> (8 * (target-address)) & ((1 << (8*length))-1)
    return None


def observations(lines, tables=None):
    counts, last, changed, blocks = Counter(), {}, [], {}
    pair, outgoing, incoming, conversions = {}, {}, {}, []
    previous = {}
    for line in lines:
        if " edge_" not in line and " block " not in line:
            continue
        v = line.split()
        if len(v) < 6:
            continue
        if v[3] == "block" and v[4] in (
                "31ea40","31ec42","31ef6e","31f30e","31f33c","85fa22","86533c"):
            blocks[v[4]] = int(v[5])
            continue
        if len(v) < 11 or v[3] not in ("edge_R", "edge_W"):
            continue
        pc, addr, val = map(lambda x: int(x,16), v[4:7])
        size = 1 << int(v[9])
        write = v[3] == "edge_W"
        task = v[2]
        def put(stage, value, **extra):
            if value is None:
                return
            counts[stage] += 1
            if last.get(stage) == (value, task, pc, extra):
                return
            last[stage] = (value, task, pc, extra)
            changed.append(dict(t=int(v[7]), tick=int(v[0]), task=task, pc=v[4],
                                addr=v[5], stage=stage, value=value, **extra))
        if write:
            put("tv_input_write", field(addr, size, val, RAW, 2))
            den = field(addr, size, val, RESULT, 4)
            put("tv_computed_write", den)
            put("vd_mirror_write", field(addr, size, val, MIRROR, 4))
            if pc == 0x865364 and den is not None and task in incoming:
                e = incoming.pop(task)
                e.update(store=int(v[7]), denominator=den)
                expected = e.get("lookup")
                if expected is not None:
                    e["denominator_matches"] = expected["denominator"] == den
                counts["paired_inputs"] += 1
                if e.get("denominator_matches"):
                    counts["matched_denominator"] += 1
                if previous.get(task) != (e["raw"],den):
                    previous[task] = (e["raw"],den)
                    conversions.append(e)
        if not write and pc == 0x31ef82:
            put("converter_input", val, expected_address=(addr==RAW))
            if addr == RAW and size == 2:
                event = dict(t=int(v[7]), task=task, raw=val)
                if tables:
                    event["lookup"] = decode_time(val,*tables)
                incoming[task] = event
        if not write and pc == 0x85e908 and addr == MIRROR:
            put("vd_read", val)
        if not write:
            continue
        if pc == TV_NUM_PC:
            pair[task] = (addr, val)
        if pc == TV_DEN_PC:
            n = pair.pop(task, None)
            if n and addr == n[0]+6:
                put("vd_result", val, numerator=n[1])
        if pc == REPORT_NUM_PC and addr == 0x1579088:
            outgoing[task] = val
        if pc == REPORT_DEN_PC and addr == 0x157908a and task in outgoing:
            put("direct_report", val, numerator=outgoing.pop(task))
    return dict(counts=dict(counts), blocks=blocks, changed=changed,
                changed_conversions=conversions)


def inspect(folder):
    folder = Path(folder)
    report = notice_report(folder)
    verified, slow, fast = check_firmware()
    with (folder / "cp.tsv").open() as f:
        cp = observations(f, (slow, fast))
    outgoing = [v for v in cp["changed"] if v["stage"] == "direct_report"]
    links = []
    for e in report["records"]:
        if e["key"] != "tv":
            continue
        record = {k:e[k] for k in ("t", "queue", "seq", "free", "consume", "numerator",
                                    "denominator") if k in e}
        links.append(record)
        if e["queue"] == "80830450":
            prior = next((v for v in reversed(outgoing) if v["t"]<=e["t"]), None)
            if (prior and prior["value"] == e["denominator"]
                    and prior["numerator"] == e["numerator"]):
                record["last_equal_report_us"] = prior["t"]
    return dict(run=folder.name, observer=report["observer"],
                verified_signatures=verified, **cp, ap_feedback=links,
                limit="Only instrumented accesses. Block counts are cumulative. "
                      "Unobserved stages remain unknown. Same-valued data do not prove "
                      "a specific source frame or a command changing the sensor.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(inspect(parser.parse_args().folder), indent=2))
