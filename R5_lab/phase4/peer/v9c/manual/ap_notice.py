"""Match the two independent 4.00 Tv report paths in retained dual-board logs.

The 80830450 handler can exit without posting a local 1a6 event. The
80020002 consumer is instrumented separately; never infer it from a free.
"""
from collections import Counter
from pathlib import Path
import argparse
import json
import mmap
import struct
import sys
from ap_lock import module_base
from appfw_paths import review

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pair/offline"))
from traffic import decode


SRC, DIRECT, NOTIFY = 0x90030001, 0x80830450, 0x80020002
NAMES = {0x200e: "tv", 0x201b: "av", 0x2036: "iso", 0x201d: "meter"}


def correlate(rows, lines, base):
    observed = []
    for row in rows:
        if row["src"] != SRC or row["dst"] not in (NOTIFY, DIRECT):
            continue
        if not row["read"] or row["rc"] != 0:
            continue
        payload = bytes.fromhex(row["data"])
        if len(payload) < 8:
            continue
        tag, second = struct.unpack_from("<II", payload)
        if row["dst"] == DIRECT and tag == 1:
            key = "tv"
            word = second
        elif row["dst"] == NOTIFY and tag & 0xffff == 6 and tag >> 16 in NAMES:
            if len(payload) < (16 if tag >> 16 == 0x200e else 12):
                continue
            key = NAMES[tag >> 16]
            word = struct.unpack_from("<I", payload, 8)[0]
        else:
            continue
        record = dict(t=row["t"], read=row["read"], seq=row["seq"], key=key,
                      queue=f'{row["dst"]:x}', op=f"{tag:08x}", word=f"{word:08x}",
                      prefix=payload.hex())
        if key == "tv":
            # The direct path has two halfwords. The 200e AppFw callback
            # uses a halfword at +8 and a full denominator at +12.
            den = word >> 16 if row["dst"] == DIRECT else struct.unpack_from("<I", payload, 12)[0]
            record.update(numerator=word & 0xffff, denominator=den)
        observed.append(record)

    pending, gaps, gates = [], [], []
    index = 0
    observed.sort(key=lambda v: v["read"])
    for line in lines:
        v = line.split()
        if len(v) < 4 or not v[0].isdigit():
            continue
        t, name = int(v[0]), v[2]
        if name.startswith("tv_notice_"):
            gates.append(dict(t=t, name=name, w0=int(v[3], 16) & 0xffffffff))
            continue
        if name == "consume" and len(v) >= 8 and int(v[3], 16) in NAMES:
            queue, part = "80020002", "consume"
            # The existing observer reads 16 bytes only at the Tv site.
            words = v[4:8] if v[3] == "200e" else v[4:7]
        elif (name == "free" and len(v) >= 11 and v[10] == "1"
              and v[6] == "90030001" and v[3] in ("80830450", "80020002")):
            if v[3] == "80830450":
                if v[7] != "00000001" or int(v[9], 16)-base != 0x3543370:
                    continue
            elif int(v[7], 16) >> 16 not in NAMES:
                continue
            queue, part, words = v[3], "free", v[7:9]
        else:
            continue
        while index < len(observed) and observed[index]["read"] <= t:
            pending.append(observed[index])
            index += 1
        prefix = b"".join(struct.pack("<I", int(w, 16)) for w in words).hex()
        candidates = [row for row in pending if row["queue"] == queue
                      and row["prefix"].startswith(prefix) and part not in row]
        if len(candidates) != 1:
            gaps.append(dict(t=t, event=part, queue=queue, candidates=len(candidates)))
        else:
            row = candidates[0]
            row[part] = t
            if part == "free":
                pending.remove(row)
                if queue == "80830450":
                    row["gate_observations"] = [g for g in gates if row["read"] <= g["t"] <= t]
        if queue == "80830450" and part == "free":
            gates.clear()
    counts = Counter(f'{v["queue"]}_{v["key"]}_{part}'
                     for v in observed for part in ("consume", "free") if part in v)
    return dict(records=observed, counts=dict(counts), unmatched=gaps)


def inspect(folder):
    folder = Path(folder)
    rows, _ = decode(folder)
    lines = (folder / "osal.tsv").read_text(errors="replace").splitlines()
    base = module_base(lines)
    if base is None:
        raise ValueError("no known AppFw signature")
    result = json.loads((folder / "result.json").read_bytes())
    report = correlate(rows, lines, base)
    fw = next(Path(__file__).resolve().parents[5].glob("*_A7R5_4.00"))
    with (fw / "fs/nflasha15/lib/appFw.so").open("rb") as f, mmap.mmap(
            f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        symbols = review(data)
    for m in report["records"]:
        if m["key"] != "iso" or "consume" not in m:
            continue
        code = int(m["word"], 16) & 0xffff
        if 7 <= code <= 47:
            m.update(iso_model_index=code-6, iso_static_rate=symbols["iso_values"][code-6])
    return dict(run=folder.name, observer=result.get("observer"), base=hex(base),
                **report,
                limit="Only decoded packets. A free is not an internal event post. "
                      "ISO values are table conversions, not measured gain. "
                      "No direction of causality between dial and Tv is implied.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(inspect(parser.parse_args().folder), indent=2))
