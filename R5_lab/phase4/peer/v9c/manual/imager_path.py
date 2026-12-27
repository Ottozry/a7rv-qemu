"""Read-only IMX451 analysis of CP 4.00 and the local P2S device.

Only whole wire segments are decoded. A matching request, shadow copy,
packer load and serial write are stronger evidence than timing alone.
No event in this report proves that a scene or ISP used the setting.
"""
from collections import Counter
from pathlib import Path
import argparse
import hashlib
import json
import re
import struct

SHADOW = 0x1184b8e
SIG = {
    (0x131290, 0x13149a): "7326b4e9e7bdcf89ab7c3f0eb434597eb9e07020e56cdf3871f2efaf56416bd6",
    (0x131618, 0x131708): "a58a8cbfcba519dff4617c1fe2856caefa2359fd69c4af4092bc5598cf391f74",
    (0x384574, 0x3845fa): "ece23b448865e640750c1dba1846b00bc65fb56bc4cbda1cd7def5248aac9d40",
    (0x95ed46, 0x95eda6): "221fb7134c73ebf8c0462ccdadb29c46cc6351cd6d6118ae630a6820a806d3e5",
    (0x95edd8, 0x95ee9a): "9dafee91000073cb76ad70eaaffd45f0657327c03bef759509fc3207cfac2def",
    (0x38391c, 0x3839c0): "a05b9adcffb9ebaf20b230cf13b59399dd4add8294e2900814b118072d82b9ed",
    (0x3831cc, 0x3832c0): "afefe147d335cbb4f67c96d118ef7222df5763b9089183c097931cee7b9c476f",
    (0x38363a, 0x3836d6): "dc1b8069315ce60fb4ea45d383345fc201627b24453a498656bf6467b03466cc",
    (0x960342, 0x960388): "1f5f46a795efed038429609130657058669b8997d826e52eaea81ec4619c37ec",
    (0x4aff2a, 0x4b0058): "8fddd03a93c47da111b89fb3d1baf06e08172fa10ca3013f3fb26579d2f9c2d8",
    (0xada85a, 0xada8b8): "db6f0b42f143d8c13751817f174322d958e50a7a40b1d62294e61eb5059627b4",
    (0x95cd8a, 0x95ce5a): "32cd92f7d6263fedffd704a9607e0215c3fe9ad73b82d7eef95c266d3f43b0cb",
}
EXP = {0x38325a: 0x12, 0x383276: 0x13, 0x383280: 0x16, 0x38329c: 0x17,
       0x3832a6: 0x14, 0x3832be: 0x15}
GAIN = {0x38367e: 0x2e, 0x383696: 0x2f, 0x3836a0: 0x30, 0x3836b4: 0x31,
        0x3836d2: 0x2d}
WIRE = re.compile(r"SENSOR tx=(\d+) time=(\d+) host_us=(\d+) wire=([a-fA-F0-9]+)")


def verify():
    fw = next(Path(__file__).resolve().parents[5].glob("*_A7R5_4.00"))
    with (fw / "fs/nflasha8/cpapp-b.bin").open("rb") as f:
        def part(a, n):
            f.seek(a - 0x108000)
            return f.read(n)
        for (lo, hi), sha in SIG.items():
            if hashlib.sha256(part(lo, hi-lo)).hexdigest() != sha:
                raise ValueError(f"unknown firmware range {lo:x}..{hi:x}")
        for reg in (*EXP.values(), *GAIN.values()):
            if int.from_bytes(part(SHADOW + 4*reg, 2), "little") != reg:
                raise ValueError(f"unknown shadow mapping for {reg:02x}")
        lut = struct.unpack("<256H", part(0xea5b36, 512))
        if any(x != round(65536*(2**(i/256)-1)) for i, x in enumerate(lut)):
            raise ValueError("AGD lookup table differs")
        return lut


def encode_agd(agc, ca, ce, lut):
    """Integer CP 960342 conversion within its positive non-overflow domain."""
    if not 0 <= ca <= ce <= 4096:
        return None
    n = 4096 - min(ce, max(ca, agc))
    mult = (65536 | lut[n & 255]) << (n >> 8)
    if (mult >> 1) + (4095 << 16) >= 0x80000000 or mult >= 0x80000000:
        return None
    return 4095 - (((mult >> 1) + (4095 << 16)) // mult)


def segments(text):
    """A bounded exceptions.log line can end mid-byte, even after good writes."""
    buf = bytes.fromhex(text[:len(text) & ~1])
    i, writes = 0, {}
    while i < len(buf):
        if buf[i] == 0:
            if not i:
                raise ValueError("empty transfer")
            return writes, False
        if buf[i] != 0x81:
            raise ValueError("missing segment marker")
        if i + 5 > len(buf):
            break
        length, op = buf[i+1], buf[i+2]
        start = int.from_bytes(buf[i+3:i+5], "big")
        n = length - 3
        if (n <= 0 or op not in (0x81, 0x82) or (op == 0x82 and n % 4)
                or start+(n if op == 0x81 else n//4) > 65536):
            raise ValueError("invalid serial segment")
        end = i+2+length
        if end > len(buf):
            break
        if op == 0x81:
            writes.update(enumerate(buf[i+5:end], start))
        i = end
    return writes, True


def registers(r):
    out = {}
    for reg, name, mask in ((0x12, "svr", 15), (0x14, "spl", 15), (0x16, "shr", 63),
                            (0x2e, "agd0", 15), (0x30, "agd1", 15)):
        if reg in r and reg+1 in r:
            out[name] = r[reg] | ((r[reg+1] & mask) << 8)
    if 0x2d in r:
        out["mconv"] = r[0x2d] & 1
    return out


def auxiliary(r):
    """SetExposure_ZAF / SetRead_ZAF, not a replacement for the main bank."""
    bank = {}
    for a, b in ((0x1f, 0x12), (0x21, 0x14), (0x23, 0x16),
                 (0x3a, 0x2e), (0x3c, 0x30)):
        for j in (0, 1):
            if a+j in r:
                bank[b+j] = r[a+j]
    return registers(bank)


def read_cp(lines):
    for line in lines:
        if " imx_" not in line:
            continue
        v = line.split()
        if len(v) != 11 or v[3] not in ("imx_R", "imx_W"):
            raise ValueError(f"bad observer record {line[:100]}")
        yield dict(tick=int(v[0]), cpu=int(v[1]), task=v[2], store=v[3]=="imx_W",
                   pc=int(v[4], 16), va=int(v[5], 16), data=int(v[6], 16),
                   t=int(v[7]), shift=int(v[9]))


def looks_like(row, reg, store, offset=2):
    return (row["va"] == SHADOW + 4*reg + offset and row["store"] == store
            and row["shift"] == (0 if offset else 1))


def window(rows, regs, lut, mode):
    """One unambiguous call and corresponding hardware bytes, never value alone."""
    ex = mode == "exp"
    stores = EXP if ex else GAIN
    init = 0x3831cc if ex else 0x38363a
    starts = [r for r in rows if r["pc"] == init and not r["store"]]
    if len(starts) != 1:
        return {"calls": len(starts)}
    s = starts[0]
    block = [r for r in rows if r["task"] == s["task"] and r["cpu"] == s["cpu"]
             and r["t"] >= s["t"]]
    needed = ([0x3831cc, 0x3831d2, 0x3831da, 0x3831dc, 0x3831de, 0x3831e8,
               0x38321a, 0x38321e, 0x383222] if ex else
              [0x38363a, 0x383642, 0x38364a, 0x3836b6])
    subset = [r for r in block if r["pc"] in needed or r["pc"] in stores]
    out = dict(calls=1, t=s["t"], task=s["task"], tick=s["tick"], cpu=s["cpu"])
    if (len(subset) != len(needed)+len(stores)
            or [r["pc"] for r in subset if not r["store"]] != needed
            or [r["pc"] for r in subset if r["store"]] != list(stores)):
        return dict(out, gap="incomplete_or_reordered_accesses")
    m = {r["pc"]:r for r in subset}
    values = {k:r["data"] for k,r in m.items()}
    if any(not looks_like(m[pc], reg, True) for pc, reg in stores.items()):
        return dict(out, gap="shadow_address")
    out["stored"] = subset[-1]["t"]
    if ex:
        base = m[0x38321e]["va"] - 0xc6
        if (m[0x38321a]["va"] != base+0xe4 or m[0x383222]["va"] != base+0xc2
                or m[0x3831de]["va"] != s["va"]+6 or m[0x3831e8]["va"] != s["va"]+4):
            return dict(out, gap="descriptor_or_request_address")
        out.update(request=f'{s["va"]:x}', descriptor=f'{base:x}',
                   c2=values[0x383222], c6=values[0x38321e], e4=values[0x38321a],
                   shr=s["data"], svr=values[0x3831e8], spl=values[0x3831de])
        if [values[i] for i in (0x3831d2,0x3831da,0x3831dc)] != [65535,255,255]:
            return dict(out, gap="non_default_override")
        out["in_bounds"] = out["c2"] <= out["shr"] <= out["c6"] - out["e4"]
        out["c6_minus_shr"] = out["c6"] - out["shr"]
        expect = {k:out[k] for k in ("svr","spl","shr")}
    else:
        base = m[0x383642]["va"] - 0xca
        if m[0x38364a]["va"] != base+0xce or m[0x3836b6]["va"] != s["va"]+4:
            return dict(out, gap="descriptor_or_request_address")
        out.update(request=f'{s["va"]-2:x}', descriptor=f'{base:x}',
                   agc=s["data"], ca=values[0x383642], ce=values[0x38364a],
                   mconv=values[0x3836b6])
        out["agd"] = encode_agd(out["agc"], out["ca"], out["ce"], lut)
        expect = {"agd0":out["agd"], "agd1":out["agd"], "mconv":out["mconv"]}
    shadow = {reg:values[pc] for pc,reg in stores.items()}
    out["shadow_matches"] = registers(shadow) == expect
    # SetRead only owns bit 0 in R2d. Keep whole-byte differences visible.
    raw_diff = {f"{k:02x}":[v,regs.get(k)] for k,v in shadow.items() if regs.get(k) != v}
    if raw_diff:
        out["wire_byte_diffs"] = raw_diff
    onwire = registers(regs)
    out["wire_matches"] = all(onwire.get(k) == v for k,v in registers(shadow).items())
    if ex:
        packed = [r for r in block if r["pc"] in (0x95ed92,0x95ed94)
                  and r["t"] >= out["stored"] and r["va"] >= SHADOW+4*0x12]
        wanted = [(reg, offset, shadow[reg] if offset else reg)
                  for reg in sorted(shadow) for offset in (2,0)]
        out["packer_matches"] = (len(packed) == len(wanted) and all(
            looks_like(r, reg, False, off) and r["data"] == val
            and r["pc"] == (0x95ed92 if off else 0x95ed94)
            for r,(reg,off,val) in zip(packed,wanted)))
        if out["packer_matches"]:
            out["packed"] = packed[-1]["t"]
    return out


def setup(rows):
    """Reconstruct ImagerDrvParam setup separately for each mode and CPU."""
    current, items = {}, []
    for r in rows:
        pc = r["pc"]
        if not 0x1312b2 <= pc <= 0x13148a:
            continue
        k = (r["cpu"], r["task"])
        if pc == 0x1312b2:
            current[k] = {}
        if k not in current:
            continue
        current[k][pc] = r
        if pc != 0x13148a:
            continue
        c = current.pop(k)
        reads = [0x1312b8,0x13137e,0x131382,0x13138e,0x13139a]
        if not all(pc in c for pc in reads+[0x1313b4,0x1313b8]):
            continue
        base = c[0x1313b4]["va"]-0xc6
        div, raw, flag, v, scale = [c[pc]["data"] for pc in reads]
        factor = raw if flag else 1
        rows_per_mode = v * scale * factor // div if div else None
        fields = {f'{x["va"] - base:x}': x["data"] for x in c.values() if x["store"]}
        items.append(dict(cpu=k[0],task=k[1],t=r["t"],descriptor=f"{base:x}",
                          source_v=v, scale=scale, raw=raw, flag=flag, divisor=div,
                          computed=rows_per_mode, fields=fields,
                          matches=fields.get("c6")==fields.get("c8")==rows_per_mode))
    return items


def serial(lines, records, lut):
    """Do not associate a SetExposure call with a later repeated packet."""
    s = Counter()
    main, unresolved, clocks = [], [], []
    index, skip, last, period = 0, 0, 0, None
    for line in lines:
        if "SGC frame=" in line:
            clock = re.search(r"SGC frame=(\d+) .* H=(\d+) V=(\d+) guest_ns=(\d+)", line)
            if clock:
                number, h, v, tm = map(int, clock.groups())
                clocks.append(dict(frame=number, h=h, v=v, time_ns=tm))
                period = (h,v)
            continue
        m = WIRE.search(line)
        if not m:
            continue
        n, ts, t = map(int, m.groups()[:3])
        regs, cut = segments(m[4])
        s["transfers"] += 1
        s["truncated_log_lines"] += int(cut)
        if last and n != last+1:
            unresolved.append(dict(tx=n, previous=last, gap="transfer_sequence"))
        last = n
        if not all(k in regs for k in EXP.values()):
            continue
        hi = index
        while hi < len(records) and records[hi]["t"] <= t:
            hi += 1
        block = records[index:hi]
        index = hi
        mainreg = registers(regs)
        exp = window(block, regs, lut, "exp")
        gain = window(block, regs, lut, "gain")
        q = dict(tx=n, time_ns=ts, t=t, main=mainreg, zaf=auxiliary(regs),
                 exp=exp, gain=gain, cut_tail=cut)
        main.append(q)
        s["main_segments"] += 1
        if period:
            q["sgc_h"],q["sgc_v"] = period
        if "c6" in exp and period:
            q["v_equals_2c6"] = period[1] == 2*exp["c6"]
            s["v_equals_2c6"] += int(q["v_equals_2c6"])
        # Run this predictor from wire bytes alone. Never reset it to make
        # it agree with task observations. It applies only to this observed
        # mode and complete, sequential P2S logs.
        q["svr_predicts_slot"] = skip == 0
        skip = mainreg["svr"] if not skip else skip-1
        s["predicted_slots"] += int(q["svr_predicts_slot"])
        s["exp_calls"] += exp["calls"]
        s["gain_calls"] += gain["calls"]
        if q["svr_predicts_slot"] != bool(exp["calls"]):
            unresolved.append(dict(tx=n,gap="svr_vs_set_exposure"))
        if exp.get("shadow_matches") and exp.get("packer_matches") and exp.get("wire_matches"):
            s["exp_shadow_packer_wire"] += 1
        elif exp["calls"]:
            unresolved.append(dict(tx=n,gap="exposure_evidence_incomplete"))
        if gain.get("shadow_matches") and gain.get("wire_matches"):
            s["gain_shadow_wire"] += 1
        elif gain["calls"]:
            unresolved.append(dict(tx=n,gap="gain_evidence_incomplete"))
        if not exp["calls"]:
            reset = [r for r in block if r["pc"] == 0x95f486 and looks_like(r,0x16,True)]
            if len(reset)==1 and reset[0]["data"]==regs[0x16]:
                q["mode_default_16"] = reset[0]["data"]
                s["mode_default_16"] += 1
    return dict(counts=dict(s), clocks=clocks, packets=main, unresolved=unresolved)


def inspect(folder):
    folder = Path(folder)
    lut = verify()
    with (folder/"cp.tsv").open() as f:
        records = sorted(read_cp(f), key=lambda r:r["t"])
    with (folder/"exceptions.log").open(errors="replace") as f:
        report = serial(f, records, lut)
    active = {k["exp"]["descriptor"] for k in report["packets"] if "descriptor" in k["exp"]}
    cfg = setup(records)
    modes = [q for q in cfg if q["descriptor"] in active]
    hashes = {n:hashlib.sha256((folder/n).read_bytes()).hexdigest()
              for n in ("result.json","cp.tsv","exceptions.log")}
    return dict(run=folder.name,sha256=hashes,verified_code_ranges=len(SIG),
                verified_lut_entries=len(lut),setup_modes=len(cfg),active_setup=modes,
                **report,limit="Only full wire segments are decoded. A cut tail limits "
                "claims to observed segments. Slot prediction checks the SVR cadence here, "
                "not generic SPL timing. C6 minus SHR is a coarse count. No statement "
                "about calibrated integration, live pixels, or actual ISP consumption.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(inspect(parser.parse_args().folder),indent=2))
