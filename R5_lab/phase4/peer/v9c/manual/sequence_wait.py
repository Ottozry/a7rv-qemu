"""Read-only 4.00 AppFw queue and worker correlation for manual shooting.

Each entry is a site execution or a return address observed on a waiting
stack. An observed constructor alone does not prove queue execution.
"""
from pathlib import Path
import argparse
import json
import mmap
import re
import struct

from ap_lock import module_base
from appfw_paths import review, require
from trace_manual import signed

MAIN_WAIT = [0x30bfa9c, 0x33d5660, 0x33e785c, 0x33f1f70, 0x3255fa0]
CHILD_WAIT = [0x3180f00, 0x352bdd8, 0x3558a04, 0x35654d0,
              0x35072e8, 0x33d69ac, 0x34f57d4]
POST_WAIT = [0x30bfa9c, 0x33d5660, 0x33e78f4, 0x33f1f70, 0x3255fa0]
SET_OUT = [0x3180f00, 0x352bdd8, 0x3558a04, 0x35656ac,
           0x35073e8, 0x33e7870, 0x33f1f70, 0x3255fa0]
HANDLERS = {
    0x34ab894: "tv", 0x348e1a8: "iris", 0x348e3b4: "iso",
    0x33d6870: "imaging_before_out", 0x33cf298: "bb_before_out",
    0x33df440: "imaging_after_out", 0x33d58cc: "bb_after_out",
}


def queue_signatures(data):
    inc = Path(__file__).with_name("ap-queue-sites.inc").read_text(encoding="ascii")
    sites = re.findall(r'\{0x([0-9a-f]+),(\d+),"([^"]+)",\{([^}]*)\}', inc)
    require(len(sites) == 5, "expected five dispatch observations")
    ph = struct.unpack_from("<Q", data, 32)[0]
    size, count = struct.unpack_from("<HH", data, 54)
    spans = []
    for i in range(count):
        typ, flags, start, va, _, length = struct.unpack_from("<II4Q", data, ph + size*i)
        if typ == 1 and flags & 1:
            spans.append((start, va, length))
    for addr, n, label, opcodes in sites:
        pc = int(addr, 16)
        sig = b"".join(struct.pack("<I", int(w, 0)) for w in opcodes.split(","))
        require(len(sig) == 4*int(n), "changed trace: "+label)
        matches = [va+i for start, va, length in spans
                   for i in range((pc-va)%4096, length-len(sig)+1, 4096)
                   if data[start+i:start+i+len(sig)] == sig]
        require(matches == [pc], f"ambiguous signature {label}: {matches}")


def static_check():
    parent = Path(__file__).resolve().parents[5]
    fw = next(parent.glob("*_A7R5_4.00"))
    path = fw / "fs/nflasha15/lib/appFw.so"
    with path.open("rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as data:
        review(data)
        queue_signatures(data)
        # Only 4.00. .text is mapped at its file offsets.
        for pc, word in (
            (0x33e7828, 0x97ffb76f), (0x33e7848, 0x97ffb767),
            (0x33e7858, 0x97ffb77c), (0x33d565c, 0x97f3a966),
            (0x30bfbf8, 0x17ffff83), (0x30bfa98, 0x97986ca6),
            (0x34f57d0, 0xd63f0020), (0x3255f9c, 0xd63f0020),
            (0x33e78c0, 0x97ffb749), (0x33e78e0, 0x97ffb741),
            (0x33e78f0, 0x97ffb756), (0x33e786c, 0x94047ed4),
            (0x3191724, 0xb9001a60)
        ):
            require(struct.unpack_from("<I", data, pc)[0] == word, f"changed at {pc:x}")
        sh = struct.unpack_from("<Q", data, 40)[0]
        size, count = struct.unpack_from("<HH", data, 58)
        need = {0x5925db0: 0x33d6870, 0x591d728: 0x33cf298,
                0x5971140: 0x33df440, 0x5960de8: 0x33d58cc,
                0x595f178: 0x59006d0, 0x59006f0: 0x33cf208,
                0x5930f28: 0x590b0b0, 0x590b0d0: 0x348e3b4}
        found = {}
        for i in range(count):
            s = struct.unpack_from("<II4QII2Q", data, sh + size*i)
            if s[1] != 4 or s[9] != 24:
                continue
            for loc, info, target in struct.iter_unpack("<QQq", data[s[4]:s[4]+s[5]]):
                if loc in need and info == 1027:  # R_AARCH64_RELATIVE
                    found[loc] = target
        require(need == found, "changed subordinate task table")
    return {f"{k:x}": f"{v:x}" for k, v in sorted(found.items())}


def queue_events(lines, base, jobs):
    # SP survives a call and a task migration across vCPUs. The two call
    # sites use distinct stacks. Never pair across a second call or a
    # mismatched object. The callback is a tail branch, not a completion.
    opening, dispatch, gaps = {}, [], []
    def set_handler(target, row):
        if 0x16d0000 <= target <= 0x3710000:
            row["handler"] = f"{target:x}"
            if target in HANDLERS:
                row["kind"] = HANDLERS[target]
    for line in lines:
        v = line.split()
        if len(v) < 13 or not v[0].isdigit():
            continue
        name = v[2]
        if name not in ("sequence_call", "sequence_return", "child_call",
                        "child_callback", "child_return"):
            continue
        scope, op = name.split("_")
        t = int(v[0])
        sp = v[6]
        k = scope, sp
        if op == "call":
            if k in opening:
                opening.pop(k)["superseded_at"] = t
            row = dict(t=t, scope=scope, sp=sp)
            if scope == "sequence":
                row.update(obj=v[8])
                set_handler(int(v[4], 16)-base, row)
                for job in reversed(jobs):
                    if job["t"] > t or job["obj"] != row["obj"]:
                        continue
                    if job["kind"] == row.get("kind") and "dispatch" not in job:
                        row["created"] = job["t"]
                        row["arg"] = job["arg"]
                        job["dispatch"] = t
                    break
            else:
                row.update(obj=v[3], wrapper=v[7])
                row["is_async_wrapper"] = int(v[4], 16)-base == 0x59006e0
            opening[k] = row
            dispatch.append(row)
            continue
        if k not in opening:
            gaps.append(dict(t=t, name=name, sp=sp, reason="no_open_call"))
            continue
        row = opening[k]
        if op == "callback":
            if ("callback" in row or not row.get("is_async_wrapper")
                    or int(v[5], 16)-base != 0x34f57d4):
                gaps.append(dict(t=t, name=name, sp=sp, reason="unmatched_callback"))
                continue
            row["callback"] = t
            set_handler(int(v[4], 16)-base, row)
            continue
        opening.pop(k)
        match = row["obj"] == v[8] if scope == "sequence" else row["wrapper"] == v[7]
        if match:
            row["ret"] = t
        else:
            gaps.append(dict(t=t, name=name, sp=sp, reason="changed_caller_object"))
    return dict(dispatch=dispatch, unmatched=gaps,
                open=[v["t"] for v in opening.values()])


def correlate(lines, base):
    jobs, pending, waits, synchronous, unmatched = [], {}, [], [], []
    for s in lines:
        v = s.split()
        if len(v) < 5 or not v[0].isdigit():
            continue
        t, event = int(v[0]), v[2]
        if event in ("tv_sequence", "iris_sequence", "iso_sequence") and len(v) >= 13:
            obj = v[7]
            if obj in pending:
                pending[obj]["pointer_reused"] = t
            task = dict(t=t, kind=event.split("_")[0], obj=obj,
                        arg=signed(int(v[3], 16)))
            jobs.append(task)
            pending[obj] = task
        elif event in ("tv_execute", "iris_execute") and len(v) >= 13:
            obj = v[3]
            lr = int(v[5], 16) - base
            if obj in pending and pending[obj]["kind"] == event.split("_")[0]:
                pending.pop(obj).update(execute=t, caller=f"{lr:x}")
            else:
                unmatched.append(dict(t=t, event=event, obj=obj, caller=f"{lr:x}"))
        elif event == "futex":
            chain = [int(q, 16) - base for q in v[5:]]
            chain = [pc for pc in chain if 0x16d0000 <= pc <= 0x3710000]
            for label, pattern in (("sequence_worker_wait", MAIN_WAIT),
                                   ("child_3003_wait", CHILD_WAIT),
                                   ("set_out_3012_wait", SET_OUT),
                                   ("after_set_out_worker_wait", POST_WAIT)):
                if chain[:len(pattern)] == pattern:
                    waits.append(dict(t=t, label=label, sp=v[4],
                                      pcs=[f"{pc:x}" for pc in chain]))
        elif event == "send" and len(v) >= 11 and v[3] == "90030001" and v[10] == "1":
            if v[7] in ("30030000", "30120000", "40730005",
                        "401c0005", "40280005", "40290005"):
                synchronous.append(dict(t=t, op=v[7], token=v[8]))
        elif event == "req3003_exit":
            synchronous.append(dict(t=t, op="3003_exit"))
    return dict(objects=jobs, observed_waits=waits, sends_and_returns=synchronous,
                unpaired_executions=unmatched, worker=queue_events(lines, base, jobs))


def inspect(folder):
    folder = Path(folder)
    result = json.loads((folder / "result.json").read_bytes())
    lines = (folder / "osal.tsv").read_text(errors="replace").splitlines()
    base = module_base(lines)
    require(base is not None, "no known AppFw signature")
    return dict(run=folder.name, observer=result.get("observer"), appfw=hex(base),
                task_table=static_check(), **correlate(lines, base),
                limit="Pointer matching ends on reuse. The optional dispatch trace identifies "
                      "ISO via its virtual callback. An unpaired object does not prove its "
                      "queue state. A child return precedes its completion post.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(inspect(parser.parse_args().folder), indent=2))
