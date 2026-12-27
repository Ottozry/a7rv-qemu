"""Decode archived AP-to-CP RGBA4444 display layers with no compositing."""
import hashlib,struct,zlib,sys,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from liro import layer
def chunk(tag,data):
    return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data))
def png(frame):
    if len(frame)!=614400:raise ValueError('size')
    pixels=bytearray()
    for i,(word,)in enumerate(struct.iter_unpack('<H',frame)):
        if i%640==0:pixels.append(0)
        pixels.extend(((word>>12)*17,(word>>8&15)*17,(word>>4&15)*17,(word&15)*17))
    ihdr=struct.pack('>2I5B',640,480,8,6,0,0,0)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',ihdr)+chunk(b'IDAT',zlib.compress(pixels,6))+chunk(b'IEND',b'')
def inspect(folder,filename):
    raw=(folder/filename).read_bytes()
    frame=layer(raw)
    sig=hashlib.sha256(frame).hexdigest()
    serial=struct.unpack_from('<I',raw,32)[0]
    ap=(folder/'ap.log').read_text(encoding='utf8',errors='replace')
    key=rf'R5_LAYER9 t=(\d+) n=(\d+) addr=(83d000000|83d140000) serial={serial} saved=1 sha256={sig}'
    hit=re.search(key,ap)
    readback=any('READBACK ' in l and sig in l for l in (folder/'gpe.log').open())
    if not hit:raise ValueError('no DMA receipt for '+filename)
    image=png(frame)
    return dict(run=folder.name,file=filename,serial=serial,addr=hit[3],t=int(hit[1]),
        transfer=int(hit[2]),gpe_draw=readback,layer_sha256=sig,
        png_sha256=hashlib.sha256(image).hexdigest()),image
