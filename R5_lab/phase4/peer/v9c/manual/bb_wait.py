"""Find the first unfinished 0141 request in AppFw's BB after-set-out task.

Reads one archived experiment. Transport completion, optional 1141 reply,
AP wait, original handler return and queue completion are separate events.
"""
from pathlib import Path
import argparse
import json
from ap_lock import module_base
from ap_notice import decode
from osd_wait import active_tail
from sequence_wait import queue_events

SERVICE = 0x92840747
REQ = 0x0141200d
REPLY = 0x1141200d
WAIT = (0x351fe28, 0x35221e0, 0x35016b8, 0x33d5b14, 0x34f57d4)


def word(m):
    return int.from_bytes(bytes.fromhex(m["data"])[:4], "little")


def msg(m):
    return {k: m[k] for k in ("seq", "t", "read", "ret", "rc", "n", "data")}


def correlate(rows, lines, base, horizon):
    """Match endpoint reuse conservatively, including the original call stack."""
    worker = queue_events(lines, base, [])
    children = [v for v in worker["dispatch"] if v.get("kind") == "bb_after_out"]
    packets = [m for m in rows if m["src"] == SERVICE or m["dst"] == SERVICE]
    ops = []
    for i, q in enumerate(packets):
        if q["dst"] != SERVICE or word(q) != REQ or q["n"] != 8:
            continue
        ep = q["src"]
        previous = next((m["t"] for m in reversed(packets[:i]) if m["src"] == ep), 0)
        stop = next((m["t"] for m in packets[i+1:] if m["src"] == ep), horizon+1)
        state = dict(endpoint=f"{ep:08x}", request=msg(q))
        # The OSAL wait can start before the descriptor reaches the wire.
        # Bound it by the AP send site, not an arbitrary early time window.
        for line in lines:
            v = line.split()
            if (len(v) >= 11 and v[0].isdigit() and previous < int(v[0]) <= q["t"]
                    and v[2:4] == ["send", "92840747"] and v[6] == state["endpoint"]
                    and v[7:9] == ["0141200d", "80010008"] and v[10] == "1"
                    and int(v[9], 16)-base == 0x3520a54):
                state["send_site"] = int(v[0])
        ops.append(state)
        possible = [m for m in packets[i+1:] if m["dst"] == ep and m["t"] < stop]
        state["arrivals"] = [msg(m) for m in possible]
        matched = [m for m in possible if word(m) == REPLY and m["n"] == 12]
        if len(matched) == 1:
            state["reply"] = msg(matched[0])
            state["duration_us"] = matched[0]["t"] - q["t"]
        for line in lines:
            v = line.split()
            if (len(v) < 5 or v[3] != state["endpoint"] or not v[0].isdigit()
                    or not state.get("send_site", q["t"]) <= int(v[0]) < stop):
                continue
            t = int(v[0])
            if v[2] == "wait" and len(v) >= 10 and int(v[9], 16)-base == WAIT[0]:
                state["wait"] = dict(t=t, timeout=v[5])
            if v[2] == "recv":
                chain = [int(pc, 16)-base for pc in v[5:]]
                chain = [pc for pc in chain if 0x16d0000 <= pc <= 0x3710000]
                if tuple(chain[:len(WAIT)]) != WAIT:
                    continue
                state["stack"] = dict(t=t, sp=v[4], pcs=[f"{v:x}" for v in chain])
                if state.get("wait", {}).get("timeout") == "ffffffff" and not possible:
                    state["no_reply_through_us"] = max(0, min(horizon, stop-1)-t)
                same = [child for child in children
                        if child["callback"] <= t <= child.get("ret", stop)
                        and 0 < int(child["sp"],16) - int(v[4],16) < 0x4000]
                if len(same) == 1:
                    state["child"] = same[0]
            if (v[2] == "free" and len(v) >= 11 and v[10] == "1"
                    and v[6] == "92840747" and int(v[9],16)-base == 0x351fe48):
                state["free"] = dict(t=t, op=v[7])
    return ops


def inspect(folder):
    folder = Path(folder)
    lines = (folder / "osal.tsv").read_text(errors="replace").splitlines()
    base = module_base(lines)
    if base is None:
        raise ValueError("no known AppFw signature")
    result = json.loads((folder / "result.json").read_bytes())
    rows, _ = decode(folder)
    horizon = min(active_tail(folder / f"{side}-bus.tsv") for side in ("ap","cp"))
    return dict(run=folder.name, observer=result.get("observer"), base=hex(base),
                horizon=horizon, transactions=correlate(rows, lines, base, horizon),
                limit="No reply means no decoded matching descriptor in the recorded "
                      "window. An AP wait probe alone is not proof of a blocked call.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(inspect(parser.parse_args().folder), indent=2))
