"""Validate one explicitly described offline packed-pixel buffer. No device reads."""
from __future__ import annotations
import argparse
from dataclasses import dataclass, asdict
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys
import zlib

MAX_BYTES = 128 * 1024 * 1024
MAX_DIMENSION = 32768


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    stride: int
    visible: tuple[int, int, int, int]
    format: str
    endian: str

    def validate(self):
        if len(self.visible) != 4:
            raise ValueError("visible requires x, y, width and height")
        x, y, w, h = self.visible
        if any(type(n) is not int for n in (self.width, self.height, self.stride, x, y, w, h)):
            raise ValueError("geometry must use integers")
        if not (1 <= self.width <= MAX_DIMENSION and 1 <= self.height <= MAX_DIMENSION):
            raise ValueError("invalid canvas size")
        if x < 0 or y < 0 or min(w, h) <= 0 or x+w > self.width or y+h > self.height:
            raise ValueError("visible rectangle exceeds canvas")
        if self.endian not in ("little", "big"):
            raise ValueError("specify little or big packed-word byte order")
        match = re.fullmatch(r"(RGB|BGR)(565)|([AX](?:RGB|BGR)|(?:RGB|BGR)[AX])(4444|8888)", self.format)
        if not match:
            raise ValueError("unsupported channel layout")
        names, bits = (match[1], match[2]) if match[1] else (match[3], match[4])
        bits = [int(c) for c in bits]
        step = sum(bits)//8
        if self.stride < self.width*step or self.stride*self.height > MAX_BYTES:
            raise ValueError("invalid stride or frame larger than 128 MiB")
        offsets = {}
        shift = 0
        for channel, n in zip(names[::-1], bits[::-1]):
            mask = (1 << n)-1
            table = tuple((v*255 + mask//2)//mask for v in range(mask+1))
            offsets[channel] = (shift, mask, table)
            shift += n
        return step, offsets


def regular_bytes(path: Path, layout: Layout) -> bytes:
    layout.validate()
    if path.is_symlink() or (os.name == "nt" and (str(path).startswith("\\\\") or ":" in path.name)):
        raise ValueError("input must be a local ordinary file")
    target = path.resolve(strict=True)
    if os.name == "posix" and target.parts[1:2] in (("dev",), ("sys",), ("proc",)):
        raise ValueError("virtual device and process paths are not offline files")
    size = layout.stride*layout.height
    info = target.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size != size:
        raise ValueError(f"expected a regular file of exactly {size} bytes")
    with target.open("rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ValueError("expected an ordinary file")
        data = f.read(size+1)
    if len(data) != size:
        raise ValueError("file changed during read")
    return data


def rows(data: bytes, layout: Layout):
    """Yield visible RGBA8 rows using high-to-low bit names and explicit byte order."""
    step, offsets = layout.validate()
    if len(data) != layout.stride*layout.height:
        raise ValueError("frame length does not match stride times canvas height")
    x,y,w,h = layout.visible
    sr,mr,tr = offsets["R"]
    sg,mg,tg = offsets["G"]
    sb,mb,tb = offsets["B"]
    sa,ma,ta = offsets.get("A", (0,0,(255,)))
    pixel = struct.Struct(("<" if layout.endian=="little" else ">") + ("H" if step==2 else "I"))
    view = memoryview(data)
    for line in range(y,y+h):
        start = line*layout.stride + x*step
        out = bytearray(w*4)
        i = 0
        for (word,) in pixel.iter_unpack(view[start:start+w*step]):
            out[i] = tr[(word>>sr) & mr]
            out[i+1] = tg[(word>>sg) & mg]
            out[i+2] = tb[(word>>sb) & mb]
            out[i+3] = ta[(word>>sa) & ma]
            i += 4
        yield bytes(out)


def inspect(data: bytes, layout: Layout, *, compress=False):
    """Reject blank visible regions. Passing indicates variation only, never UI provenance."""
    nontransparent = 0
    distinct = False
    first = None
    visible_hash = hashlib.sha256()
    compressor = zlib.compressobj(6) if compress else None
    encoded = bytearray()
    words = struct.Struct(">I")
    for row in rows(data, layout):
        visible_hash.update(row)
        if compressor:
            encoded.extend(compressor.compress(b"\x00"+row))
        for (value,) in words.iter_unpack(row):
            if value & 255:
                nontransparent += 1
            else:
                value = 0  # RGB under zero alpha is not visible information.
            if first is None:
                first = value
            elif first != value:
                distinct = True
    if nontransparent == 0:
        raise ValueError("fully transparent visible area")
    if not distinct:
        raise ValueError("uniform visible area")
    if compressor:
        encoded.extend(compressor.flush())
    report = dict(layout=asdict(layout), frame_sha256=hashlib.sha256(data).hexdigest(),
                  rgba_sha256=visible_hash.hexdigest(), nontransparent_pixels=nontransparent,
                  visible_variation=True, menu_verified=False)
    return report, encoded


def write_png(path: Path, layout: Layout, encoded: bytearray):
    if path.suffix.lower() != ".png" or path.is_symlink() or path.exists():
        raise ValueError("provide a new .png path without an existing file")
    if os.name == "nt" and (str(path).startswith("\\\\") or ":" in path.name):
        raise ValueError("PNG output must be local")
    if os.name == "posix" and path.resolve().parts[1:2] in (("dev",), ("sys",), ("proc",)):
        raise ValueError("PNG output must be an ordinary file")
    _, _, w, h = layout.visible
    with path.open("xb") as f:
        def chunk(kind, payload):
            f.write(struct.pack(">I",len(payload)))
            f.write(kind)
            f.write(payload)
            f.write(struct.pack(">I",zlib.crc32(payload,zlib.crc32(kind))))
        f.write(b"\x89PNG\r\n\x1a\n")
        chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,6,0,0,0))
        chunk(b"IDAT",encoded)
        chunk(b"IEND",b"")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input",type=Path,help="one ordinary local raw frame file")
    for field in ("width","height","stride"):
        parser.add_argument("--"+field,required=True,type=int)
    parser.add_argument("--visible",required=True,nargs=4,type=int,metavar=("X","Y","W","H"))
    parser.add_argument("--format",required=True,help="packed word from high to low bits, e.g. RGB565, RGBA4444 or XRGB8888")
    parser.add_argument("--endian",required=True,choices=("little","big"))
    parser.add_argument("--png",type=Path,help="optional new output file for the visible rectangle only")
    args=parser.parse_args(argv)
    layout=Layout(args.width,args.height,args.stride,tuple(args.visible),args.format,args.endian)
    try:
        data=regular_bytes(args.input,layout)
        report,encoded=inspect(data,layout,compress=args.png is not None)
        if args.png:
            write_png(args.png,layout,encoded)
        print(json.dumps(report,ensure_ascii=False))
        return 0
    except (ValueError,OSError) as e:
        print(f"Rejected offline frame: {e}",file=sys.stderr)
        return 2

if __name__=="__main__":
    sys.exit(main())
