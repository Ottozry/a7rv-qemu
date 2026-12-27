"""Rebuild the CP VPH configuration mask map from the local ILCE-7RM5 image.

This runs offline only. Emit addresses and masks, never code or initial values.
The fixed-offset leaf helpers are the trust boundary. Disregard register-indexed
arrays and high-level diagnostic readers outside the driver accessor range.
"""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
PEER = HERE.parents[1]
sys.path.insert(0, str(PEER / "v7/_deps"))
import capstone

BASE = 0x108000
EXPECTED = "3269bf62426339791fcfbe8529698cd4accbe6c3d2ea61cd7c368a90ab7ee7c8"


def scan(data):
    if sha256(data).hexdigest() != EXPECTED:
        raise ValueError("4.00 cpapp-b.bin required")
    dis = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    fields, stats = {}, Counter()
    # All simple accessors use a MOVW/MOVS immediately before MOVT.
    # Matching the complete sequence avoids interpreting literals as addresses.
    for m in re.finditer(rb"\xCF\xF2\x2A[\x40-\x4f]", data[0xb76960-BASE:0xb81000-BASE]):
        q = m.start() + 0xb76960
        if q & 1:
            continue
        reg = next(dis.disasm_lite(data[q-BASE:q-BASE+4], q))[3]
        if reg in ("r2, #0xf42a", "ip, #0xf42a"):
            stats["indexed"] += 1
            continue
        for prev in (4, 2):
            start = q - prev
            seq = list(dis.disasm_lite(data[start-BASE:q-BASE+24], start))
            if (len(seq) >= 4 and seq[1][0] == q and
                    seq[0][2] in ("movs", "movw", "mov.w") and
                    seq[0][3].split(",")[0] == reg.split(",")[0]):
                break
        else:
            raise ValueError(hex(q))
        addr = int(seq[0][3].split("#")[1], 0)
        if addr & 3 or addr > 0xfffc:
            raise ValueError(hex(addr))
        if addr < 0x100:
            stats["low"] += 1
            continue
        body = []
        for _, _, op, args in seq[2:]:
            if op == "bx" and args == "lr":
                break
            body.append((op, args))
        else:
            raise ValueError(("non-leaf", hex(q)))
        shape = tuple(op for op, _ in body)
        mask = 0
        if shape == ("str",):
            mask = 0xffffffff
        elif shape == ("ldr", "bfi", "str"):
            shift, width = (int(z, 0) for z in re.findall(r"#(\w+)", body[1][1]))
            mask = ((1 << width) - 1) << shift
        elif shape == ("ldr", "bic", "orr.w", "str"):
            mask = int(body[1][1].split("#")[1], 0)
            assert mask == (0xffffffff << int(body[2][1].split("#")[1], 0)) & 0xffffffff
        elif shape == ("ldr", "pkhbt", "str"):
            mask = {"r0, r0, r2": 0x0000ffff, "r0, r2, r0, lsl #0x10": 0xffff0000}[body[1][1]]
        elif not (shape[0] == "ldr" and len(shape) <= 2 and
                  (len(shape) == 1 or shape[1] in ("ubfx", "bfc", "lsrs", "and", "uxtb", "uxth"))):
            raise ValueError((hex(q), body))
        fields[addr] = fields.get(addr, 0) | mask
        stats["fixed"] += 1
    if sum(stats.values()) != 2306 or stats["indexed"] != 7:
        raise ValueError(dict(stats))
    return fields, stats


def render(fields):
    rows = ["/* Generated offline by vph_table.py from 4.00. No guest data. */"]
    for addr, mask in sorted(fields.items()):
        rows.append(f"    [0x{addr:04x}/4] = 0x{mask:08x}u," if mask else
                    f"    [0x{addr:04x}/4] = VPH_RO_C,")
    return "\n".join(rows) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--write", action="store_true", help="rebuild vph-mask.inc")
    args = parser.parse_args()
    fields, stats = scan(args.image.read_bytes())
    out = HERE / "vph-mask.inc"
    artifact = render(fields)
    if args.write:
        out.write_bytes(artifact.encode("ascii"))
    if out.read_text(encoding="ascii") != artifact:
        raise SystemExit("VPH map differs")
    print(dict(stats), "registers", len(fields), "read_only", sum(x == 0 for x in fields.values()),
          "sha256", sha256(artifact.encode("ascii")).hexdigest())


if __name__ == "__main__":
    main()
