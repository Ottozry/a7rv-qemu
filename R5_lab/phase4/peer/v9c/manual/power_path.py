"""Offline FRONT boot diagnostic, one ILCE-7RM5 4.00 session at a time.

Do not infer a key value from the absence of an input callback. The
cross-board initial reports predate the normal AppFw UI event stream.
All PCs in stack checks are return addresses, not function entries.
"""
from pathlib import Path
import argparse
import json
import struct

from preflight import factory, PEER, check
from ap_lock import module_base
from osd_wait import decode


def wiring():
    fw = next(PEER.parents[2].glob("*_A7R5_4.00")) / "fs"
    for image, base, markers in [
        ("nflasha8/cpapp-b.bin", 0x108000, {
            0xbd4740: "0a7f497f0023c370", 0xbd4764: "02460120487501f1",
            0xbd48b2: "427d183002f00102", 0x536c0c: "08eb8c02936898f8",
            0x536c84: "55f81f2c9bf90c10", 0x536d4c: "002009b155f8070c",
            0x536d7c: "01f062fa9bf80d00",
        }),
        ("nflasha15/lib/appFw.so", 0, {
            0x2101e9c: "78feff97160040b9", 0x2101f94: "df3a007180020054",
            0x2101fec: "87ec359492c01e94", 0x21020e4: "01084c39c1fdff34",
            0x21038f4: "c0018052a0d302b9", 0x2102ffc: "c1470054e00313aa",
            0x25f9c88: "20008052bf970139", 0x371dc80: "0100000002000000",
            0x17fde6c: "a13f40b9a2230191",
        }),
    ]:
        with (fw / image).open("rb") as f:
            for pc, sig in markers.items():
                f.seek(pc - base)
                check(f.read(8).hex() == sig, f"{image} unexpected at 0x{pc:x}")
    b = factory()
    rows = []
    for i in range(30, 37):
        q = struct.unpack_from("<16I", b, 0x15d514+24+i*64)
        check(q[1:3] == (4, 0x6000) and q[3] < 16 and q[4] in (0, 1),
              f"FRONT key row {i} changed")
        rows.append(dict(row=i, bit=q[3], inactive=q[4], key=f"{q[9]:x}"))
    check(rows[0]["key"] == "2", "physical power key changed")
    mask = sum(i["inactive"] << i["bit"] for i in rows)
    return rows, mask


def inspect(folder):
    folder = Path(folder)
    build = json.loads((folder / "result.json").read_bytes())
    keys, idle = wiring()
    packets, _ = decode(folder)
    reports = []
    cache = {}
    for m in packets:
        if m["side"] != "cp" or m["src"] != 0x00410025 or m["dst"] != 0x807a0020:
            continue
        buf = bytes.fromhex(m["data"] or "")
        if len(buf) < 12:
            continue
        code, _, status = struct.unpack_from("<III", buf)
        key = f"{code:x}"
        if not any(key == r["key"] for r in keys):
            continue
        rec = dict(t=m["t"], seq=m["seq"], key=key, status=status,
                   read=m.get("read"), ret=m.get("ret"), rc=m.get("rc"))
        reports.append(rec)
        cache.setdefault(key, status)
    lines = (folder / "osal.tsv").read_text(errors="replace").splitlines()
    base = module_base(lines)
    markers, stacks, screens = [], [], []
    for line in lines:
        v = line.split()
        if len(v) < 4 or not v[0].isdigit():
            continue
        if v[2] == "ui" and v[3] == "result" and len(v) > 6:
            if not screens or screens[-1]["id"] != v[6]:
                screens.append({"t": int(v[0]), "id": v[6]})
        if v[2].startswith("boot_") and len(v) >= 13:
            markers.append(dict(t=int(v[0]), label=v[2], x0=v[3], x1=v[4],
                                w20=int(v[8], 16) & 0xffffffff,
                                w21=int(v[9], 16) & 0xffffffff))
        if v[2] not in ("futex", "semwait") or base is None:
            continue
        pc = [int(i, 16) - base for i in v[5:]]
        if 0x2101ff0 in pc and 0x21020f0 in pc:
            role = "shutdown_factor_0e_branch"
        elif 0x2102fc4 in pc and 0x25f9c94 in pc:
            role = "power_key_query"
        elif 0x2101e9c in pc and 0x21020f0 in pc:
            role = "shutdown_event_factor_query"
        else:
            continue
        stacks.append(dict(t=int(v[0]), event=role, pcs=[f"{p:x}" for p in pc
                                                         if 0x16a0000 <= p < 0x3710000]))
    log = (folder / "ap.log").read_text(errors="replace")
    return dict(run=folder.name, executable=build.get("executable"),
                observer=build.get("observer"), appfw=hex(base) if base else None,
                boot_seed=build.get("ap_boot", {}).get("power_on", {}).get("sha256"),
                idle_word=f"{idle:04x}", contacts=keys, observations=reports,
                first_reports=cache, no_initial_report=[row["key"] for row in keys
                                                        if row["key"] not in cache],
                probes=markers, stacks=stacks, ui_transitions=screens,
                open_screen=[s.strip() for s in log.splitlines() if "open screen:" in s][:8])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(json.dumps(inspect(args.folder), indent=2))
