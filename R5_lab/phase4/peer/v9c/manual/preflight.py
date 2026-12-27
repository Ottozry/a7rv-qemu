"""Offline audit of the 4.00 CP switch wiring and selected firmware sites.

No VM launch, firmware modification, guest execution or build tool. Run from
any directory with python -B preflight.py. This checks the default source
mask only. Confirm the electrical state using the next scheduled run.
"""
import argparse
import ast
import mmap
from pathlib import Path
import re
import struct
import sys

HERE = Path(__file__).resolve().parent
PEER = HERE.parents[1]
sys.path.insert(0, str(PEER / "v9"))
from factory9 import factory


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def mask_expr(expr):
    """Accept only the constant shift/or operations in cp_inputs9."""
    def read(node):
        if isinstance(node, ast.Constant) and type(node.value) is int:
            check(0 <= node.value <= 0xffffffff, "invalid mask constant")
            return node.value
        if isinstance(node, ast.BinOp):
            a, b = read(node.left), read(node.right)
            if isinstance(node.op, ast.BitOr):
                return a | b
            if isinstance(node.op, ast.LShift) and b < 32:
                return a << b
        raise ValueError("unrecognized source mask; review the device code")
    text = re.sub(r"\b(0x[0-9a-fA-F]+|[0-9]+)[uU]\b", r"\1", expr)
    return read(ast.parse("("+text+")", mode="eval").body)


def factory_field(b, group, item):
    groups = struct.unpack_from("<I", b, 16)[0]
    check(group < groups, "missing BK4 group")
    n, first = struct.unpack_from("<HI", b, 256 + 6*group)
    check(item < n, "missing BK4 field")
    tag = struct.unpack_from("<I", b, 258 + 6*(groups+first+item))[0]
    size, offset = tag >> 24, tag & 0xffffff
    check(size in (1, 2, 4, 8), "unexpected BK4 field size")
    return int.from_bytes(b[offset:offset+size], "little")


def verify_image(fw):
    image = fw / "fs/nflasha8/cpapp-b.bin"
    with image.open("rb") as fp:
        def rd(address, n):
            fp.seek(address - 0x108000)
            return fp.read(n)
        # Check the CP GPIO initial selector, four low-input branches
        # and the captured FG0 receiver before trusting the wiring table.
        for addr, sig in {
            0x4414ae: "40f23b74c0f2f90404f1d200",
            0x44150a: "04f1ce0066f32bf448f6e009",
            0x44152a: "04f1d00066f31bf448f6f408",
            0x44166e: "74f31ef6a0b1", 0x4416da: "74f3e8f5a0b1",
            0x4417be: "74f376f5a0b1", 0x441830: "74f33df5a0b1",
            0x8302d6: "05f288fde0694078",
            0xa97d90: "1321012808bf1b210198002e18bf6d4280e82201",
        }.items():
            check(rd(addr, len(sig)//2).hex() == sig, f"CP code mismatch at {addr:x}")
        for table, op, entry, write, sig in (
            (0x10ff770, 0x401c, 0x33e19d, 0x33e1ae, "ccf8d422"),
            (0x10ff874, 0x4028, 0x33ec01, 0x33ec24, "c0f8c012"),
            (0x10ff888, 0x4029, 0x33ed59, 0x33ed6c, "c4f8ec12"),
            (0x10ffa40, 0x403c, 0x33e1fd, 0x33e208, "82f89412"),
        ):
            check(struct.unpack("<II", rd(table, 8)) == (op, entry), f"wrong CP op {op:x}")
            check(rd(write, 4).hex() == sig, f"CP writer mismatch at {write:x}")
        check(struct.unpack("<6I",rd(0x10a6fb0,24)) == (30,31,28,29,20,21), "CP jog map")


def verify_ap(fw):
    """Match both the instruction signature and page offset, as the plugin does."""
    records = []
    for file, count in (('ap-sites.inc', 10), ('ap-lock-sites.inc', 3),
                        ('ap-sequence-sites.inc', 3), ('ap-power-sites.inc', 5),
                        ('ap-queue-sites.inc', 5), ('ap-notice-sites.inc', 3),
                        ('ap-deliver-sites.inc', 14), ('ap-timer-sites.inc', 9)):
        sites = (HERE / file).read_text(encoding='ascii')
        parsed = re.findall(r'\{0x([0-9a-f]+),(\d+),"([^"]+)",\{([^}]*)\}', sites)
        check(len(parsed) == count, 'review manual AP sites in '+file)
        records.extend(parsed)
    path = fw / 'fs/nflasha15/lib/appFw.so'
    with path.open('rb') as stream, mmap.mmap(stream.fileno(),0,access=mmap.ACCESS_READ) as data:
        check(data[:6] == b'\x7fELF\x02\x01', 'expected ELF64 LE')
        ph = struct.unpack_from('<Q',data,32)[0]
        size, num = struct.unpack_from('<HH',data,54)
        spans = []
        for j in range(num):
            kind,flags,start,va,_,length = struct.unpack_from('<II4Q',data,ph+size*j)
            if kind == 1 and flags & 1:
                spans.append((start,va,length))
        for loc,n,name,words in records:
            pc = int(loc,16)
            sig = b''.join(struct.pack('<I',int(w,0)) for w in words.split(','))
            check(len(sig) == 4*int(n), 'length mismatch for '+name)
            check((pc & 4095) + len(sig) <= 4096, 'page-crossing trace at '+name)
            hits = [va+i for start,va,length in spans
                    for i in range((pc-va)%4096, length-len(sig)+1,4096)
                    if data[start+i:start+i+len(sig)] == sig]
            check(hits == [pc], f'{name} unexpected executable matches {hits}')
    print('4.00 AppFw manual sites unique at page offsets:',len(records))


def audit(pad):
    fw = next(PEER.parents[2].glob("*_A7R5_4.00"))
    verify_image(fw)
    verify_ap(fw)
    b = factory()[0xef000:]
    check(factory_field(b,0xbb,0) == 0x150001, "new FG profile")
    text = pad.read_text(encoding="utf-8")
    method = text.split("cp_inputs9(unsigned bank)", 1)[1].split("default:", 1)[0]
    pat = r"case\s+(\d+)\s*:\s*return\s+([^;]+);"
    masks = {int(k):mask_expr(value) for k,value in re.findall(pat,method)}
    check(17 in masks and not (masks[17] & (3<<3)), "missing bank or shared IRQ pin")
    print("4.00 CP driver, BK4 and command handlers verified")
    idle = True
    for i, (name, code) in enumerate((("AEL","7090"),("AF_ON","0f000004"),
                                      ("S1","1f1"),("S2","a7"))):
        item = 0x809 + 2*i
        bank = factory_field(b,0xf9,item)
        bit = factory_field(b,0xf9,item+1)
        check(bank == 17 and bit == (7,6,13,14)[i], "changed switch wiring")
        high = bool(masks[bank] & 1<<bit)
        print(f"{name:5s} CP{bank}.{bit:<2d} raw={code:<8s} BK4=0xf9{item:04x}"
              f" idle={'pull-up' if high else 'MISSING pull-up'}")
        idle &= high
    return idle


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pad", type=Path, default=HERE.parent/"pair/cp-pad.inc")
    args = parser.parse_args()
    raise SystemExit(0 if audit(args.pad) else 1)
