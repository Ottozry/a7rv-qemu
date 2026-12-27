"""Read-only consistency checks on the public v0.9 evidence, Python 3.10+.
No guest code, original firmware, network, unmanaged subprocesses or private traces.
These checks cannot authenticate the archive or reconstruct missing hardware logs.
"""
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "R5_lab/phase4/peer/proof/v9c/checkpoint-166"
RUN = "166-stock-tour"


def check(condition, detail):
    if not condition:
        raise SystemExit(f"FAIL: {detail}")


def read(name):
    return json.loads((BASE / (name + ".json")).read_text(encoding="utf-8"))


def rows(name):
    with (BASE / (name + ".tsv")).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def main():
    acceptance = read("acceptance")
    check(acceptance["run"] == RUN and len(acceptance["checks"]) == 11 and
          all(v is True for v in acceptance["checks"].values()), "reported acceptance")
    for key, want in acceptance["versions"].items():
        folder = "system" if key in ("system", "rpc") else "proof"
        f = BASE / folder / (key + ".json")
        check(hashlib.sha256(f.read_bytes()).hexdigest() == want, f.name)
    checked = 0
    for path, info in read("build-inputs")["source"].items():
        if path.startswith(("R5_lab/phase4/peer/v9c/", "R5_lab/phase4/peer/v9/")):
            source = (ROOT / path).resolve()
            check(ROOT in source.parents and source.is_file(), path)
            check(hashlib.sha256(source.read_bytes()).hexdigest() == info["sha256"], path)
            checked += 1
    check(checked > 200, "incomplete source list")
    print(f"11 reported checks | 9 report hashes | {checked} source hashes")
    system = read("system/system")
    check(system["name"] == RUN and system["result"] == acceptance["same_instance_result_sha256"],
          "instance")
    windows = rows("system/windows")
    streak = best = 0
    previous = None
    for w in windows:
        start, end = int(w["host_start_us"]), int(w["host_end_us"])
        check(w["run"] == RUN and end > start, "window")
        if start != previous:
            streak = 0
        if w["eligible"] == "1":
            check(int(w["ppi30_0"]) > 0 and min(int(w[f"resumes_{n}"]) for n in range(4)) > 0,
                  "missing timer or core")
            streak += end - start
        else:
            streak = 0
        previous = end
        best = max(streak, best)
    check(best == 681184239 == system["scheduler"]["uninterrupted_observed_us"], "duration")
    tasks = rows("system/tasks")
    observed = sum(int(t["start_count"]) + int(t["restore_windows"]) > 0 for t in tasks)
    check(len(tasks) == 277 and observed == 259, "task coverage")
    print(f"{best/1e6:.3f} host s | {observed}/277 task slots")
    calls = read("system/rpc")["lens"]
    check(len(calls) == 5, "RPC count")
    for record in calls:
        req, rep = record["request"], record["reply"]
        send, wait, free = record["ap_calls"]
        check([x["op"] for x in (send, wait, free)] == ["send", "wait", "free"], "AP call")
        check(req["dst"] == rep["src"] == "0x912503d0" and req["src"] == rep["dst"] ==
              wait["dst"] == free["dst"] and req["data"].startswith("04000000") and
              req["n"] == rep["n"] == 8 and rep["data"] == "0400000000000000", "RPC endpoints")
        check(send["t"] <= wait["t"] < rep["t"] < rep["read"] <= free["t"] and
              req["t"] < req["read"] <= req["ret"] < rep["t"], "RPC order")
        check(record["ap_matched"] and record["task_to_dma"] and
              any(x[3] == rep["ptr"] for x in record["task_108_loads"]), "task 108 pointer")
    exposure = read("proof/exposure")
    osd = exposure["osd"]
    check(osd["requests"] == 2879 and osd["replies"] == osd["ends"] ==
          osd["all_read_and_returned"] == 2878, "OSD")
    print("5 RPCs | 2878 OSD handshakes")
    with Path(__file__).with_name("hardware-events.tsv").open(encoding="utf-8", newline="") as stream:
        events = list(csv.DictReader(stream, delimiter="\t"))
    check(len(events) == 48, "hardware event count")
    for i, call in enumerate(calls, 1):
        for key in ("request_edge", "reply_edge"):
            edge = call[key]
            parts = [e for e in events if e["detail"].startswith(f"RPC{i} {key} / ")]
            check(len(parts) == 3 and sorted(int(e["host_us"]) for e in parts) ==
                  [edge["tx"], edge["rx"], edge["irq"]], f"RPC {i} edge times")
            check(any(e["source"] == edge["receiver"] + "-bus.tsv" and
                      f'edge 0 {edge["level"]} ' in e["detail"] for e in parts), "GPIO edge")
    dsi = [e for e in events if "DSI packet=" in e["detail"]]
    check([e["detail"].split("op=")[1][:2] for e in dsi] == ["28", "10", "11", "29"],
          "DSI state sequence")
    check(int(dsi[3]["device_ns"]) - int(dsi[2]["device_ns"]) == 5988270, "DSI wake to on")
    contact = exposure["manual"][0]["contact"]
    check([int(e["host_us"]) for e in events if "R5CP9 FG " in e["detail"]] ==
          [contact["start"], contact["fg0"]], "dial contact")
    print("48 hardware records | 10 GPIO edges | DSI state order | FG0 timestamps")
    sensor = read("proof/sensor")
    pairs = sensor["pairs"]
    scans = read("proof/irq/scan-166")["scans"]
    check(len(pairs) == sensor["verified_dma_pairs"] == 379 and len(scans) == 751, "DMA/LCD")
    latest = {}
    j = 0
    for scan in scans:
        while j < len(pairs) and pairs[j]["us"] <= scan["us"]:
            latest[pairs[j]["addr"]] = pairs[j]
            j += 1
        q = latest[scan["src"]]
        check(q["frame"] == scan["frame"] and q["us"] == scan["same_slot_dst_us"],
              f"slot at scan {scan['n']}")
        check(scan["field"] == scan["lcd"]["field"] and
              scan["stamp"] == scan["expected_wire"] == scan["lcd"]["wire"], "panel fingerprint")
    check(sum(bool(x["scene_visible"]) for x in scans) == 717 and
          sum(bool(x.get("paired_bytes")) for x in scans) == 7, "scene visibility or byte pairs")
    captures = {x["n"]: x for x in read("proof/display")["captures"]}
    samples = read("samples")
    check(len(samples) == 20, "panel samples")
    for row in samples:
        n = row["n"]
        check(row["rgb"] == captures[n]["sha256"] and
              row["source"] == captures[n]["source_frame"], f"sample {n}")
    print("379 dual DMA pairs | 751 scans | 717 visible | 20 sample metadata records")
    meter = read("proof/irq/meter-live-166")["rows"]
    check(len(meter) == 753 and all(x["gate_match"] and x["slot_tag_match"] for x in meter),
          "meter phase/tag")
    fresh = [x for x in meter if x["state"] == "fresh"]
    old = [x for x in meter if x["state"] == "retained"]
    check(len(fresh) == 380 and sum(x["published"] and x["measured"] for x in fresh) == 378
          and len(old) == 372 and not any(x["published"] or x["measured"] for x in old), "meter")
    adc = {x["adc"]["frame"]: x["adc"] for x in sensor["series"]}
    for n, scene, before, after in [(87, 12288, 102, 87), (103, 4096, 54, 57)]:
        check(adc[n]["lux_q12"] == scene and adc[n+4]["lines"] == before and
              adc[n+6]["lines"] == after, f"light step {n}")
    for n, lines in [(141, 133), (143, 105)]:
        x = next(t["input"] for t in sensor["series"] if t["input"]["frame"] == adc[n]["staged"])
        check(x["tx"] == adc[n]["tx"] and x["lines"] == adc[n]["lines"], "ADC pipeline")
        check(x["agd"] == 2059 and lines == x["lines"] == 1144*(x["svr"]+1-x["spl"])-x["shr"],
              f"manual frame {n}")
    print("378 fresh meter decisions | 372 retained reads skipped | M 133 -> 105 lines")
    print("PASS: public records agree. No raw trace replay or VM startup.")


if __name__ == "__main__":
    main()
