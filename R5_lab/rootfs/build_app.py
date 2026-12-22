"""Read Sony 4.00 ext2 directly, assemble the RAM-only application experiment."""
import json
import mmap
import stat
from struct import unpack_from

import build
from build import BASE, FS, OUT, Item, check, digest

IMAGE = FS.parent / "tar/0700_part_image/dev/nflasha15"
IMAGE_SHA = "197fc934db37ed9b88701ae7fd2e866126f63e098f6d45e3fd767618af638fa5"
META_SHA = "a02b76b289b234ddf9a6089082c0f9fb044a7d3aa5a47f31d040cf9ae7efa8b2"


def walk_image(raw):
    """Read the fixed ext2 image without materialising case-sensitive paths on NTFS."""
    return inspect_ext2(raw, IMAGE_SHA, 2048, "usr")


def inspect_ext2(raw, expected_sha, group_inodes, root):
    """Read one of the known 4.00 images after checking identity and geometry."""
    check(digest(raw) == expected_sha, "unexpected ext2 image")
    blocksize = 1024 << unpack_from("<I", raw, 1024 + 24)[0]
    per_group = unpack_from("<I", raw, 1024 + 40)[0]
    isize = unpack_from("<H", raw, 1024 + 88)[0]
    check((blocksize, per_group, isize) == (1024, group_inodes, 128), "ext2 layout")
    items = {}

    def read_inode(ino):
        group, index = divmod(ino - 1, per_group)
        table = unpack_from("<I", raw, 2 * blocksize + 32 * group + 8)[0]
        offset = table * blocksize + index * isize
        mode, uid, size = unpack_from("<HHI", raw, offset)
        gid = unpack_from("<H", raw, offset + 24)[0]
        base = offset + 40
        if stat.S_ISLNK(mode) and size <= 60:
            return Item(mode, bytes(raw[base:base + size]), uid, gid)
        content = bytearray()

        def append_block(block, level):
            start = block * blocksize
            if block == 0:
                extent = blocksize * ((blocksize // 4) ** level)
                content.extend(bytes(min(size - len(content), extent)))
            elif level == 0:
                content.extend(raw[start:start + min(blocksize, size - len(content))])
            else:
                for j in unpack_from("<256I", raw, start):
                    if len(content) >= size:
                        break
                    append_block(j, level - 1)

        for k, b in enumerate(unpack_from("<15I", raw, base)):
            if len(content) >= size:
                break
            append_block(b, max(0, k - 11))
        check(len(content) == size, f"short read on inode {ino}")
        return Item(mode, bytes(content), uid, gid)

    def visit(name, ino):
        node = read_inode(ino)
        check(name not in items, name)
        if not stat.S_ISDIR(node.mode):
            items[name] = node
            return
        items[name] = Item(node.mode, b"", node.uid, node.gid)
        offset = 0
        while offset < len(node.data):
            child, width, length = unpack_from("<IHB", node.data, offset)
            check(8 + length <= width <= len(node.data) - offset, f"dir {name}")
            if child:
                filename = node.data[offset + 8:offset + 8 + length].decode()
                if filename not in (".", ".."):
                    visit(name + "/" + filename, child)
            offset += width

    visit(root, 2)
    return items


def application():
    manifest = (FS / "nflasha15_manifest.json").read_bytes()
    check(digest(manifest) == META_SHA, "unexpected application metadata")
    rows = json.loads(manifest.decode("utf-8-sig"))["entries_meta"]
    with IMAGE.open("rb") as handle:
        with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as raw:
            items = walk_image(raw)
    check(len(rows) == len(items) == 1043, "application count")
    for record in rows:
        n = "usr" + record["path"]
        inode = items[n]
        if record["kind"] == "file":
            check(digest(inode.data) == record["sha256"], n)
        elif record["kind"] == "symlink":
            check(inode.data == record["link_target"].encode(), n)
        else:
            check(record["kind"] == "dir" and not inode.data, n)
        check((inode.mode, inode.uid, inode.gid, len(inode.data)) ==
              (int(record["mode"], 8), record["uid"], record["gid"], record["size"]), n)
    return items


def assemble():
    base = build.original()
    app = application()
    # The two directory entries mirror mount points, not files. At /usr, use
    # the uid/gid of the mounted partition's root as seen by an actual guest.
    check(base.keys() & app.keys() == {"usr", "usr/lib"}, "mount collision")
    extra = build.probe()
    prefix = extra["init"].data
    check(prefix.endswith(b"\nidle\n"), "probe no longer ends in idle")
    tail = (BASE / "app-tail.sh").read_text(encoding="ascii").strip().encode("ascii")
    extra["init"] = Item(stat.S_IFREG | 0o755, prefix[:-5] + tail + b"\n")
    files = {**base, **app, **extra}
    check(len(files) == 1199, "merged count")
    OUT.mkdir(exist_ok=True)
    path = OUT / "app.cpio"
    encoded = build.encode(files)
    build.verify(encoded, files)
    expected = digest(encoded)
    path.write_bytes(encoded)
    del encoded
    with path.open("rb") as handle:
        with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as raw:
            build.verify(raw, files)
            check(digest(raw) == expected, "readback digest")
    report = {
        "source": "ILCE-7RM5 4.00 nflasha7 + nflasha15 as /usr",
        "root_manifest_sha256": build.MANIFEST_HASH,
        "app_manifest_sha256": META_SHA,
        "app_ext2_sha256": IMAGE_SHA,
        "original_files": sum(stat.S_ISREG(e.mode) for e in [*base.values(), *app.values()]),
        "original_symlinks": sum(stat.S_ISLNK(e.mode) for e in files.values()),
        "lab_additions": list(extra),
        "lab_init_sha256": digest(extra["init"].data),
        "archive": path.name,
        "size": path.stat().st_size,
        "entries": len(files),
        "sha256": expected,
        "readback_verified": True,
    }
    text = json.dumps(report, indent=2)
    (OUT / "app.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    assemble()
