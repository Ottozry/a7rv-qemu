"""Correlate the 4.00 AV widget exchange with the AppFw UI queue offline.

The AV caller issues a 2001 on an ephemeral source. Its receive has no
timeout. A separate CP 7001 precedes the AV-side work and the fixed-source
2002. Transport returns and AP UI progress are recorded independently.
This script cannot prove a pixel transfer or a hardware completion on CP.
"""
from pathlib import Path
import argparse
from bisect import bisect_right
from collections import defaultdict
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pair/offline"))
from traffic import decode

PEER = 0x9281074e
AV = 0x8280074d


def verify_av(image):
    # These signatures only identify the observed instruction sequence.
    # Do not use these offsets on a different AV build.
    av = Path(image).read_bytes()
    for pc, signature in (
        (0x2e6e74, "5b000094e0030191"),  # bl 2e6fe0
        (0x2e701c, "2800845208000079"),  # 2001
        (0x2e7034, "02008012e81ff597"),  # w2 = -1 then receive
        (0x2e6ec0, "e1a30091e0fcff97"),  # bl 2e6244
        (0x2e6f18, "4800845208000079"),  # 2002
        (0x2e6f24, "a0010094e103132a"),  # send then pass w19
        (0x2e6fb4, "7c010094e0030091"),  # local send
    ):
        if av[pc:pc+8].hex() != signature:
            raise ValueError(f"Unexpected AV code at {pc:x}")
    return 7


def short(m):
    return {name: m.get(name) for name in ("t", "seq", "read", "ret", "rc")}


def exchanges(rows):
    result, unmatched = [], []
    current = None
    for m in rows:
        if m["dst"] != PEER and m["src"] != PEER:
            continue
        op = int.from_bytes(bytes.fromhex(m["data"] or "")[:2], "little")
        if (op == 0x2001 and m["side"] == "ap" and m["dst"] == PEER
                and m["n"] == 8):
            if current:
                # A 2002 has no per-request token. Never attach an older
                # reply to a newer request if the trace has a gap.
                current["superseded_by"] = m["seq"]
            current = {"src": f'{m["src"]:08x}', "request": short(m)}
            result.append(current)
        elif (op == 0x7001 and m["side"] == "cp" and m["src"] == PEER
              and m["n"] == 32):
            if (not current or "reply" in current
                    or m["dst"] != int(current["src"], 16)):
                unmatched.append({"reply": short(m)})
                continue
            current["reply"] = short(m)
            raw = bytes.fromhex(m["data"])
            if len(raw) >= 12:
                current["reply_word8"] = f'{int.from_bytes(raw[8:12], "little"):08x}'
            current["request_to_reply_us"] = m["t"] - current["request"]["t"]
        elif (op == 0x2002 and m["side"] == "ap" and m["src"] == AV
              and m["dst"] == PEER and m["n"] == 8):
            if not current or "reply" not in current:
                unmatched.append({"end": short(m)})
                current = None
                continue
            current["end"] = short(m)
            current["reply_to_end_us"] = m["t"] - current["reply"]["t"]
            current = None
        else:
            unmatched.append({"other": short(m), "op": op})
    return result, unmatched


def tail_requests(rows):
    """Heuristic temporary endpoints only. Not all senders expect a reply."""
    pending = {}
    for m in rows:
        if m["side"] == "ap" and m["src"] & 0xff00 == 0x6100:
            pending[m["src"]] = m
        elif m["side"] == "cp":
            pending.pop(m["dst"], None)
    return [dict(short(m), src=f'{m["src"]:08x}', dst=f'{m["dst"]:08x}',
                 prefix=m["data"]) for m in sorted(pending.values(),
                                                    key=lambda v: v["t"])]


def active_tail(path):
    """Last local bus action. Include link edges, exclude disconnect logs."""
    with path.open("rb") as f:
        f.seek(0, 2)
        remaining = f.tell()
        suffix = b""
        while remaining:
            n = min(remaining, 16384)
            remaining -= n
            f.seek(remaining)
            rows = (f.read(n) + suffix).split(b"\n")
            if remaining:
                suffix = rows.pop(0)
            for line in reversed(rows):
                cols = line.split()
                if len(cols) > 1 and cols[0].isdigit() and cols[1] in (
                        b"tx", b"rx", b"W", b"R", b"edge"):
                    return int(cols[0])
    return 0


def unread_tail(packets):
    pending = []
    for m in reversed(packets):
        if m["side"] != "ap":
            continue
        if m.get("read") or m.get("ret"):
            break
        pending.append(m)
    if not pending:
        return None
    first = pending[-1]
    return dict(count=len(pending), first_seq=first["seq"], first_t=first["t"],
                first_dst=f'{first["dst"]:08x}', last_t=pending[0]["t"])


def inspect(folder):
    folder = Path(folder)
    build = json.loads((folder/"result.json").read_bytes())
    packets, _ = decode(folder)
    pairs, unmatched = exchanges(packets)
    # A CP stall can leave the link receiving edges long after its last
    # descriptor. Keep the two horizons separate. An open request at EOF
    # does not establish that its receiver task still ran.
    last = {s: active_tail(folder / f"{s}-bus.tsv") for s in ("ap", "cp")}
    horizon = min(last.values())
    desc_end = min(max((m["t"] for m in packets if m["side"] == side),
                       default=0) for side in ("ap", "cp"))
    ui = []
    by_stack = defaultdict(list)
    for line in (folder/"osal.tsv").read_text(errors="replace").splitlines():
        q = line.split()
        if len(q) > 4 and q[2:4] == ["recv", "5503e0"]:
            ui.append((int(q[0]), q[4]))
    ui.sort()
    ticks = [a for a, sp in ui]
    for a, sp in ui:
        by_stack[sp].append(a)
    for pair in pairs:
        t = pair["request"]["t"]
        i = bisect_right(ticks, t)
        if i:
            pair["ui_recv_before"], pair["ui_sp"] = ui[i - 1]
            same = by_stack[pair["ui_sp"]]
            k = bisect_right(same, t)
            pair["ui_recv_after"] = same[k] if k < len(same) else None
        if "end" not in pair:
            pair["missing"] = "2002" if "reply" in pair else "7001"
            if "superseded_by" not in pair:
                stamp = pair.get("reply", pair["request"])["t"]
                pair["wait_lower_bound_us"] = max(0, horizon - stamp)
    closed = [p for p in pairs if "end" in p]
    waits = sorted(p["request_to_reply_us"] for p in pairs if "reply" in p)
    first_open = next((p for p in pairs if "missing" in p), None)
    return {
        "run": folder.name, "executable": build.get("executable"),
        "observer": build.get("observer"), "requests": len(pairs),
        "replies": len(waits), "ends": len(closed),
        "request_to_reply_p95_us": waits[(95*len(waits)-1)//100] if waits else None,
        "max_request_to_reply_us": max(waits, default=None),
        "first_open_seq": first_open["request"]["seq"] if first_open else None,
        "first_missing": first_open.get("missing") if first_open else None,
        "common_trace_horizon": horizon,
        "common_descriptor_horizon": desc_end, "last_bus_action": last,
        "unread_ap_descriptor_tail": unread_tail(packets),
        "temporary_endpoints_without_return_not_proof_of_wait": tail_requests(packets),
        "unmatched": unmatched, "exchanges": pairs
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--av", type=Path)
    parser.add_argument("--detail", action="store_true")
    args = parser.parse_args()
    report = inspect(args.folder)
    if args.av:
        report["av_sites_verified"] = verify_av(args.av)
    if not args.detail:
        report["exchanges"] = [pair for pair in report["exchanges"]
                               if "end" not in pair or
                               pair.get("request_to_reply_us", 0) >= 1000000]
    print(json.dumps(report, indent=2))
