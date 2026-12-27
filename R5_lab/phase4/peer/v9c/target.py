"""Prepare a bounded irradiance map for the CP optical input.
Only linear v0.8 uncompressed RGGB fixtures are supported. Raw pixels
are read from the active area. No JPEG thumbnail or display layer is used.
"""
from pathlib import Path
import argparse,hashlib,json,struct
import numpy as np
from PIL import Image

B=Path(__file__).resolve().parent
DEFAULT=B.parent/'proof/v8/samples/ARW/DSC00001.ARW'
BANK=B/'stimuli'
W,H=1728,904
def read_rg(path):
    size=path.stat().st_size
    with path.open('rb') as fd:
        if size>192*1024**2:raise ValueError('raw too large')
        h=fd.read(4096)
    if h[:4]!=b'II*\0':raise ValueError('little endian TIFF expected')
    def table(off):
        count=struct.unpack_from('<H',h,off)[0]
        if not 1<=count<=128 or off+2+count*12>len(h):raise ValueError('IFD length')
        return {tag:(kind,n,arg)for tag,kind,n,arg in struct.iter_unpack('<HHII',h[off+2:off+2+12*count])}
    def value(t,k):
        kind,n,x=t[k]
        if kind not in (3,4) or n!=1:raise ValueError(k)
        return x
    main=table(struct.unpack_from('<I',h,4)[0])
    t=table(value(main,330))
    if (value(t,258),value(t,259),value(t,262),value(t,277))!=(16,1,32803,1) or t[33422]!=(1,4,0x02010100):
        raise ValueError('expected single uncompressed 16-bit RGGB strip')
    def array(k,n,kind):
        if t[k][:2]!=(kind,n):raise ValueError('unexpected field')
        return struct.unpack_from('<'+('I' if kind==4 else 'H')*n,h,t[k][-1])
    w,r=value(t,256),value(t,257)
    dx,dy=array(0x74c7,2,4)
    cols,rows=array(0x74c8,2,4)
    black=array(0x7310,4,3)
    off=value(t,273)
    if (min(cols,rows)<2 or len(set(black))!=1 or black[0]>=16383 or
        (dx|dy|cols|rows)&1 or dx+cols>w or dy+rows>r or value(t,278)!=r or
        off<4096 or off+w*r*2>size or value(t,279)!=w*r*2):
        raise ValueError('ARW active area or strip')
    data=np.memmap(path,'<u2','r',off,(r,w))[dy:dy+rows,dx:dx+cols]
    if data.max()>16383:raise ValueError('not a 14-bit sensor value')
    # Average each 2x2 RGGB cell before resampling. Preserve linear light.
    total=data[::2,::2].astype(np.uint32)
    for y,x in ((0,1),(1,0),(1,1)):total+=data[y::2,x::2]
    linear=np.maximum(total.astype(np.float32)*0.25-black[0],0)*(4095/(16383-black[0]))
    return linear,dict(active=[cols,rows],black=black[0],offset=off)
def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('source',nargs='?',type=Path,default=DEFAULT)
    f=a.parse_args().source
    plane,details=read_rg(f)
    with f.open('rb')as h:source=hashlib.file_digest(h,'sha256').hexdigest()
    height,width=plane.shape
    ratio=min(width/W,height/H)
    box=((width-W*ratio)/2,(height-H*ratio)/2,(width+W*ratio)/2,(height+H*ratio)/2)
    pixels=np.asarray(Image.fromarray(plane).resize((W,H),Image.Resampling.BOX,box=box))
    buf=np.rint(pixels).clip(0,4095).astype('<u2').tobytes()
    digest=hashlib.sha256(buf).hexdigest()
    BANK.mkdir(exist_ok=True)
    raw=BANK/(digest+'.u12')
    if raw.exists() and raw.read_bytes()!=buf:raise ValueError('existing map changed')
    if not raw.exists():raw.write_bytes(buf)
    out=dict(sha256=digest,source_name=f.name,source_sha256=source,width=W,height=H,
             geometry=details,kind='linear monochrome 12-bit LE',motion='triangle pan +/- 80 columns')
    raw.with_suffix('.json').write_text(json.dumps(out,indent=2)+'\n',encoding='utf8')
    print(digest)
if __name__=='__main__':main()
