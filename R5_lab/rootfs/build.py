"""Reconstruct two noninteractive, in-memory ARM64 Linux initramfs probes."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import posixpath
import stat

BASE = Path(__file__).resolve().parent
FS = BASE.parents[1] / "固件解包_A7R5_4.00" / "fs"
OUT = BASE / "out"
MANIFEST_HASH = "a4b8a319fae7bcaa19e64297b6736d8d59252634546d9759d22e97396361240d"
MINIMAL = set("""
. dev bin proc lib version.txt
bin/busybox bin/sh bin/ash lib/ld-2.25.so lib/ld-linux-aarch64.so.1
lib/libc-2.25.so lib/libc.so.6 lib/libcrypt-2.25.so lib/libcrypt.so.1
""".split())


@dataclass(frozen=True)
class Item:
    mode: int
    data: bytes = b""
    uid: int = 0
    gid: int = 0
    major: int = 0
    minor: int = 0


def check(test, label):
    if not test:
        raise ValueError(label)


def digest(b):
    return sha256(b).hexdigest()


def original():
    raw = (FS / "nflasha7_manifest.json").read_bytes()
    check(digest(raw) == MANIFEST_HASH, "Unexpected 4.00 rootfs manifest")
    entries = json.loads(raw.decode("utf-8-sig"))["entries_meta"]
    items = {}
    for e in entries:
        name = e["path"].lstrip("/") or "."
        mode = int(e["mode"], 8)
        check(name not in items and ".." not in PurePosixPath(name).parts, name)
        if e["kind"] == "file":
            data = (FS / "nflasha7" / name).read_bytes()
            check(digest(data) == e["sha256"] and stat.S_ISREG(mode), name)
        elif e["kind"] == "symlink":
            data = e["link_target"].encode("utf-8")
            check(stat.S_ISLNK(mode), name)
        else:
            data = b""
            check(e["kind"] == "dir" and stat.S_ISDIR(mode), name)
        check(len(data) == e["size"], name)
        items[name] = Item(mode, data, e["uid"], e["gid"])
    check(len(items) == 155 and MINIMAL <= items.keys(), "Incomplete root tree")
    return items


def probe():
    script = (BASE / "probe-init.sh").read_text(encoding="ascii").encode("ascii")
    check(script.startswith(b"#!/bin/busybox sh\n"), "Probe interpreter")
    return {
        "init": Item(stat.S_IFREG | 0o755, script.rstrip(b"\n") + b"\n"),
        "dev/console": Item(stat.S_IFCHR | 0o600, major=5, minor=1),
        "dev/null": Item(stat.S_IFCHR | 0o666, major=1, minor=3),
    }


def encode(files):
    buf = bytearray()

    def append(block):
        buf.extend(block)
        buf.extend(b"\x00" * (-len(buf) % 4))

    # Linux unpacks directories before their children. Use stable inode numbers
    # and zero timestamps to keep the archive reproducible across host machines.
    rows = sorted(files.items(), key=lambda p: (p[0].count("/"), p[0]))
    rows.append(("TRAILER!!!", Item(0)))
    for index, (name, item) in enumerate(rows, 1):
        key = name.encode("utf-8") + b"\x00"
        nlinks = 2 if stat.S_ISDIR(item.mode) else 1
        fields = (index, item.mode, item.uid, item.gid, nlinks, 0, len(item.data),
                  0, 0, item.major, item.minor, len(key), 0)
        append(b"070701" + b"".join(b"%08x" % v for v in fields) + key)
        append(item.data)
    buf.extend(b"\x00" * (-len(buf) % 512))
    return bytes(buf)


def verify(archive, files):
    # Parse bytes from the finished archive. No extraction onto the host.
    position = 0
    seen = set()
    while position < len(archive):
        header = archive[position:position + 110]
        check(header[:6] == b"070701", f"newc header at {position}")
        fields = [int(header[k:k + 8], 16) for k in range(6, 110, 8)]
        _, mode, uid, gid, _, _, size, _, _, major, minor, length, _ = fields
        position += 110
        key = archive[position:position + length]
        check(key.endswith(b"\x00"), "unterminated path")
        name = key[:-1].decode()
        position = (position + length + 3) & ~3
        data = archive[position:position + size]
        position = (position + size + 3) & ~3
        if name == "TRAILER!!!":
            check(not any(archive[position:]) and size == 0, "bad trailer")
            break
        check(name not in seen and name in files, name)
        check(name == "." or str(PurePosixPath(name).parent) in seen, name)
        check(files[name] == Item(mode, data, uid, gid, major, minor), name)
        if stat.S_ISLNK(mode):
            target = posixpath.normpath(posixpath.join(posixpath.dirname(name), data.decode()))
            check(target in files, f"missing target for {name}")
        seen.add(name)
    else:
        raise ValueError("missing newc trailer")
    check(seen == files.keys(), "incomplete archive")


def build():
    original_items = original()
    extras = probe()
    check(not extras.keys() & original_items.keys(), "collision with vendor path")
    OUT.mkdir(exist_ok=True)
    report = {"source": "ILCE-7RM5 4.00 nflasha7", "manifest_sha256": MANIFEST_HASH,
              "lab_init_sha256": digest(extras["init"].data),
              "busybox_sha256": digest(original_items["bin/busybox"].data),
              "archives": {}}
    for filename, names in (("probe.cpio", MINIMAL), ("full.cpio", original_items)):
        selected = {n: original_items[n] for n in names}
        files = {**selected, **extras}
        path = OUT / filename
        data = encode(files)
        verify(data, files)
        path.write_bytes(data)
        verify(path.read_bytes(), files)
        modes = Counter(stat.S_IFMT(entry.mode) for entry in selected.values())
        report["archives"][filename] = {
            "size": len(data), "sha256": digest(data),
            "original_files": modes[stat.S_IFREG],
            "original_links": modes[stat.S_IFLNK],
            "original_dirs": modes[stat.S_IFDIR],
            "lab_additions": list(extras),
            "readback_verified": True,
        }
    text = json.dumps(report, ensure_ascii=False, indent=2)
    (OUT / "build.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    build()
