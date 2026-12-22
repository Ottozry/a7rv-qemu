"""Read the three address windows from the local verified R5 av-cam board table."""
from pathlib import Path
import struct,hashlib,json
D=Path(__file__).resolve().parent
fw=D.parents[3]/'固件解包_A7R5_4.00'
src=fw/'fs/nflasha3/av-cam.bin'
b=src.read_bytes()
h=hashlib.sha256(b).hexdigest()
if h+'  fs/nflasha3/av-cam.bin' not in (fw/'SHA256SUMS.txt').read_text(encoding='utf-8-sig').splitlines():
    raise ValueError('original AV image changed')
key=struct.pack('<QQQ',0x400000000,0,0x100000000)
if b.count(key)!=1:raise ValueError('ambiguous first physical region')
base=b.index(key)
maps=[struct.unpack_from('<QQQ',b,base+32*i) for i in range(3)]
if (base!=0x32ded0 or struct.unpack_from('<QQQ',b,base+96)!=(0,0,0)
    or maps[1]!=(0x500000000,0x100000000,0x100000000)
    or maps[2]!=(0xfe000000,0x3fe000000,0x6c0000)):raise ValueError('region layout')
(D/'regions.h').write_text(''.join('{'+','.join(hex(x)+'ULL' for x in row)+'},\n' for row in maps))
(D/'regions.json').write_text(json.dumps(dict(source_sha256=h,offset=hex(base),
                    columns=['physical','bus','length'],windows=[[hex(x) for x in row] for row in maps]),indent=2)+'\n')
