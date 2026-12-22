"""Run four fixed Sony ILCE-7RM5 4.00 BusyBox cases in a private ARM64 machine.

Only pinned executables and libraries are accepted. Guest I/O is restricted to
in-memory file bytes and two output buffers. Linux itself is not emulated.
"""
import hashlib
import json
import struct
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1] / "固件解包_A7R5_4.00" / "fs" / "nflasha7"
sys.path.insert(0, str(HERE / "_deps"))
import unicorn as uc
from unicorn import arm64_const as arm

SOURCES = {
    "/bin/busybox": ("bin/busybox", "c3297a7086efe9a001c39fa98d74d125992cf3225cf353ab6ff2238d827c7799"),
    "/lib/ld-linux-aarch64.so.1": ("lib/ld-2.25.so", "90b4fe734ba7faa08d4591b1363bff478e7bde399a821fc0b2d021c062a58a9a"),
    "/lib/libc.so.6": ("lib/libc-2.25.so", "f9104526eb7e5d2ea533c1a209bb0b83e69367f569e4c966895c8e106e6382c9"),
    "/lib/libcrypt.so.1": ("lib/libcrypt-2.25.so", "5e8476cab62694f2b158f1806b794c8d32cbe2d89cfd410181118f5af8af27d8"),
}
VERSION = "BusyBox v1.34.1 (2024-07-17 18:09:30 JST)"
CASES = [
    ("version", ["--help"], 0, VERSION + " multi-call binary."),
    ("echo", ["echo", "R5_400_STOCK_BUSYBOX_OK"], 0, "R5_400_STOCK_BUSYBOX_OK\n"),
    ("multiply", ["expr", "9504", "*", "6336"], 0, f"{9504 * 6336}\n"),
    ("negative_control", ["false"], 1, ""),
]
PAGE = 4096
LD_BASE = 0x60000000
TOP = 0x7F000000
MASK = (1 << 64) - 1


def align(n):
    return (n + PAGE - 1) & -PAGE


def checked_sources():
    blobs = {}
    for guest, (path, expected) in SOURCES.items():
        data = (ROOT / path).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise RuntimeError(f"Unexpected original file {path}")
        blobs[guest] = data
    return blobs


class BusyBox:
    def __init__(self):
        self.files = checked_sources()
        self.vm = uc.Uc(uc.UC_ARCH_ARM64, uc.UC_MODE_ARM)
        self.fds = {}
        self.streams = {1: bytearray(), 2: bytearray()}
        self.redir = {1: 1, 2: 2}
        self.syscalls = Counter()
        self.opened = []
        self.heap = 0x500000
        self.next_map = 0x12000000
        self.status = None
        self.entered = False

    def image(self, path, base):
        data = self.files[path]
        entry, offset = struct.unpack_from("<QQ", data, 24)
        size, count = struct.unpack_from("<HH", data, 54)
        for i in range(count):
            kind, flags, start, va, _, used, length, _ = struct.unpack_from(
                "<IIQQQQQQ", data, offset + i * size)
            if kind != 1:  # PT_LOAD
                continue
            page = va & -PAGE
            prot = (flags & 2) | (flags & 1) << 2 | (flags & 4) >> 2
            self.vm.mem_map(base + page, align(va + length) - page, prot)
            self.vm.mem_write(base + va, data[start:start + used])
        return base + entry

    def stack(self, args, main):
        self.vm.mem_map(TOP - (1 << 20), 1 << 20, 3)
        sp = TOP

        def put(data):
            nonlocal sp
            sp -= len(data)
            self.vm.mem_write(sp, data)
            return sp

        argv = [put(x.encode() + b"\0") for x in ["/bin/busybox", *args]]
        words = [
            len(argv), *argv, 0, put(b"LANG=C\0"), 0,
            3, 0x400040, 4, 56, 5, 8, 6, PAGE, 7, LD_BASE, 8, 0, 9, main,
            11, 1000, 12, 1000, 13, 1000, 14, 1000,
            15, put(b"aarch64\0"), 16, 3, 17, 100, 23, 0,
            25, put(bytes(range(16))), 31, argv[0], 0, 0,
        ]
        sp = (sp - 8 * len(words)) & -16
        self.vm.mem_write(sp, struct.pack(f"<{len(words)}Q", *words))
        self.vm.reg_write(arm.UC_ARM64_REG_SP, sp)

    def path(self, addr):
        name = bytearray()
        while len(name) < 512:
            char = self.vm.mem_read(addr + len(name), 1)
            if not char[0]:
                return name.decode("ascii")
            name.extend(char)
        raise RuntimeError("Overlong guest pathname")

    def mmap(self, addr, length, prot, flags, fd, offset):
        n = align(length)
        if not 0 < n <= 8 << 20 or prot & ~7 or prot & 6 == 6:
            raise RuntimeError("Unsupported guest mapping")
        if flags & 16:  # MAP_FIXED in ld.so's reserved region
            if addr < 0x12000000 or addr + n > self.next_map:
                raise RuntimeError("Unexpected mapping range")
            self.vm.mem_unmap(addr, n)
        else:
            addr = self.next_map
            self.next_map += n
            if self.next_map > 0x14000000:
                raise RuntimeError("Guest mapping limit")
        self.vm.mem_map(addr, n, prot)
        if not flags & 32:  # file-backed
            path, _ = self.fds[fd]
            self.vm.mem_write(addr, self.files[path][offset:offset + n])
        return addr

    def syscall(self, no, a, b, c, d, e, f):
        if no == 214:  # brk
            if self.heap < a <= 0x700000:
                if align(a) > align(self.heap):
                    self.vm.mem_map(align(self.heap), align(a) - align(self.heap), 3)
                self.heap = a
            return self.heap
        if no == 222:
            return self.mmap(a, b, c, d, e, f)
        if no == 226:  # mprotect
            if c & ~7 or c & 6 == 6:
                raise RuntimeError("Unexpected protection")
            self.vm.mem_protect(a, align(b), c)
            return 0
        if no == 215:  # munmap
            self.vm.mem_unmap(a, align(b))
            return 0
        if no == 56:  # openat
            path = self.path(b)
            if path not in ("/lib/libc.so.6", "/lib/libcrypt.so.1") or c & 3:
                return -2
            self.opened.append(path)
            fd = next(i for i in range(3, 16) if i not in self.fds)
            self.fds[fd] = (path, 0)
            return fd
        if no == 57:
            del self.fds[a]
            return 0
        if no == 63:  # read
            path, off = self.fds[a]
            data = self.files[path][off:off+c]
            self.vm.mem_write(b, data)
            self.fds[a] = (path, off + len(data))
            return len(data)
        if no in (48, 79):  # optional paths missing in this fixture
            return -2
        if no == 80:  # fstat
            buf = bytearray(128)
            if a in self.fds:
                p, _ = self.fds[a]
                ino, mode, size = 100 + list(self.files).index(p), 0o100444, len(self.files[p])
            else:
                ino, mode, size = a, 0o10600, 0
            struct.pack_into("<QQII", buf, 0, 1, ino, mode, 1)
            struct.pack_into("<QIIQ", buf, 48, size, PAGE, 0, (size + 511) // 512)
            self.vm.mem_write(b, bytes(buf))
            return 0
        if no == 64:
            a = self.redir[a]
            if a not in self.streams or len(self.streams[a]) + c > 32768:
                raise RuntimeError("Guest output limit")
            self.streams[a].extend(self.vm.mem_read(b, c))
            return c
        if no == 29:
            return -25  # ENOTTY
        if no in (93, 94):
            self.status = a & 255
            self.vm.emu_stop()
            return 0
        if no == 160:  # uname for the loader. Explicitly synthetic.
            fields = [b"Linux", b"busybox-lab", b"5.0.0-synthetic", b"no-kernel", b"aarch64", b""]
            self.vm.mem_write(a, b"".join(x.ljust(65, b"\0") for x in fields))
            return 0
        if no in (174, 175, 176, 177):
            return 1000
        if no == 24 and a in self.streams and b in self.streams:  # dup3
            self.redir[b] = self.redir[a]
            return b
        if no in (144, 146) and a == 1000:  # reassert the same synthetic IDs
            return 0
        raise RuntimeError(f"Unexpected syscall {no}")

    def interrupt(self, vm, interrupt, _):
        if interrupt != 2:
            raise RuntimeError(f"Unexpected interrupt {interrupt}")
        no = vm.reg_read(arm.UC_ARM64_REG_X8)
        self.syscalls[no] += 1
        if sum(self.syscalls.values()) > 512:
            raise RuntimeError("Guest syscall limit")
        args = [vm.reg_read(arm.UC_ARM64_REG_X0 + i) for i in range(6)]
        result = self.syscall(no, *args)
        vm.reg_write(arm.UC_ARM64_REG_X0, result & MASK)

    def reached(self, *_):
        self.entered = True

    def run(self, args):
        if args not in [case[1] for case in CASES]:
            raise ValueError("Only the fixed BusyBox cases are accepted")
        main = self.image("/bin/busybox", 0)
        start = self.image("/lib/ld-linux-aarch64.so.1", LD_BASE)
        self.stack(args, main)
        self.vm.hook_add(uc.UC_HOOK_INTR, self.interrupt)
        self.vm.hook_add(uc.UC_HOOK_CODE, self.reached, begin=main, end=main)
        try:
            self.vm.emu_start(start, 0, timeout=5_000_000, count=3_000_000)
            if self.status is None:
                raise RuntimeError("No normal exit within time/instruction limit")
        except Exception:
            print("PC", hex(self.vm.reg_read(arm.UC_ARM64_REG_PC)),
                  "syscalls", self.syscalls, "opened", self.opened, "streams", self.streams)
            raise
        return {
            "argv": ["/bin/busybox", *args], "entry_reached": self.entered,
            "opened": self.opened, "exit": self.status,
            "stdout": self.streams[1].decode(), "stderr": self.streams[2].decode(),
            "syscalls": dict(sorted(self.syscalls.items())),
        }


def main():
    if len(sys.argv) != 1:
        raise SystemExit("This test accepts no guest paths or arguments")
    results = {
        "scope": "ILCE-7RM5 4.00 original ARM64 BusyBox + ld.so + two libraries",
        "kernel_executed": False,
        "os": "minimal in-memory syscall model, synthetic uname",
        "engine": f"Unicorn {uc.__version__}",
        "limits_per_case": {"timeout_seconds": 5, "instructions": 3_000_000, "syscalls": 512},
        "sha256": {path: digest for path, digest in SOURCES.values()},
        "tests": {},
    }
    for name, args, code, expected in CASES:
        test = BusyBox().run(args)
        actual = test["stdout"]
        if name == "version":
            actual = actual.partition("\n")[0]
        test["expected_exit"] = code
        test["pass"] = (
            test["entry_reached"] and test["exit"] == code and
            sorted(test["opened"]) == ["/lib/libc.so.6", "/lib/libcrypt.so.1"]
            and not test["stderr"] and actual == expected
        )
        results["tests"][name] = test
        print("PASS" if test["pass"] else "FAIL", name, "exit", test["exit"], actual.strip())
    results["passed"] = all(t["pass"] for t in results["tests"].values())
    (HERE / "result.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return 0 if results["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
