"""Uncompressed Sony ARW for the virtual ILCE-7RM5.

The exposed 14-bit RGGB plane is stored as little-endian words. A JPEG
preview, thumbnail and explicit Sony SubIFD describe the same exposure.
Only ordinary, public TIFF/Exif/Sony fields are emitted. No serial number,
private calibration, camera credentials or proprietary processing blocks.
"""
from datetime import datetime,timedelta,timezone
from io import BytesIO
import struct
from .disk import check
from .formats import MAX_RAW

BLACK,WHITE=512,16383
# Width, height of the physical-format raster, visible area and active offset.
LAYOUT={(9504,6336):(9600,6376,9568,6376,32,20),
        (6240,4160):(6304,4200,6272,4200,16,20)}
def shorts(*n):return 3,len(n),struct.pack('<'+'H'*len(n),*n)
def longs(*n):return 4,len(n),struct.pack('<'+'I'*len(n),*n)
def ascii8(s):return 2,len(s)+1,s.encode('ascii')+b'\0'
def rat(a,b,signed=False):
    return (10 if signed else 5,1,struct.pack('<ii' if signed else '<II',a,b))
def binary(data):return 7,len(data),bytes(data)

def ifd(dst,offset,tags,limit,link=0):
    """Build a sorted TIFF IFD inside its own bounded metadata region."""
    struct.pack_into('<H',dst,offset,len(tags))
    pos=offset+2
    tail=pos+len(tags)*12
    struct.pack_into('<I',dst,tail,link)
    extra=(tail+7)&~3
    check(extra<=limit,'IFD size')
    for key,(kind,count,data) in sorted(tags.items()):
        check(len(data)==count*{1:1,2:1,3:2,4:4,5:8,7:1,8:2,10:8}[kind],'bad TIFF field')
        struct.pack_into('<HHI',dst,pos,key,kind,count)
        if len(data)>4:
            check(extra+len(data)<=limit,'ARW metadata overflow')
            struct.pack_into('<I',dst,pos+8,extra)
            dst[extra:extra+len(data)]=data
            extra+=(len(data)+3)&~3
        else:dst[pos+8:pos+8+len(data)]=data
        pos+=12
    return extra

def preview(pic,size,q,settings=None):
    from PIL import Image
    view=pic.resize(size,Image.Resampling.LANCZOS,reducing_gap=2.5)
    out=BytesIO()
    metadata=b''
    if settings:
        from .codec import exif
        metadata=exif(view,*settings)
    view.save(out,'JPEG',quality=q,subsampling=1,progressive=False,exif=metadata)
    return out.getvalue()

def arw(cfa,photo,info,seconds,minutes):
    w,h=photo.size
    check((w,h) in LAYOUT and len(cfa)==w*h*2,'invalid ARW raster')
    rw,rh,visible,lines,left,top=LAYOUT[w,h]
    check(not (left|top)&1,'CFA phase')
    stamp=datetime.fromtimestamp(seconds,tz=timezone(timedelta(minutes=minutes)))
    date=stamp.strftime('%Y:%m:%d %H:%M:%S')
    zone=stamp.strftime('%z')
    _,_,av,tv,iso,bias=info[:6]
    thumb=preview(photo,(160,106),82)
    view=preview(photo,(1620,1080),88,(stamp,av,tv,iso,bias-15))
    # TIFF offsets are absolute within the file, including the MakerNote.
    small=4096
    full=(small+len(thumb)+511)&~511
    base=(full+len(view)+4095)&~4095
    strip=rw*rh*2
    check(base+strip<=MAX_RAW,'ARW file too large')
    dst=bytearray(base+strip)
    struct.pack_into('<2sHI',dst,0,b'II',42,8)
    maker=bytearray(192)
    maker[:12]=b'SONY DSC \0\0\0'
    end=ifd(maker,12,{0x2029:shorts(1),0xb000:(1,4,bytes([4,0,0,0])),
                      0xb001:shorts(390)},len(maker))
    ifd(dst,8,{254:longs(1),256:longs(1620),257:longs(1080),259:shorts(6),
        262:shorts(6),270:ascii8('Virtual capture - R5 Lab v0.8'),
        271:ascii8('SONY'),272:ascii8('ILCE-7RM5'),274:shorts(1),282:rat(350,1),
        283:rat(350,1),296:shorts(2),305:ascii8('R5 Lab v0.8 virtual ARW'),306:ascii8(date),
        330:longs(1024),513:longs(full),514:longs(len(view)),531:shorts(2),
        34665:longs(2048)},1024,3072)
    # BitsPerSample counts storage bits for TIFF. SonyRawFileType declares
    # the 14 meaningful bits. This keeps StripByteCounts exactly consistent.
    ifd(dst,1024,{254:longs(0),256:longs(rw),257:longs(rh),258:shorts(16),
        259:shorts(1),262:shorts(32803),273:longs(base),274:shorts(1),277:shorts(1),
        278:longs(rh),279:longs(strip),284:shorts(1),339:shorts(1),
        33421:shorts(2,2),33422:(1,4,b'\x00\x01\x01\x02'),
        0x7000:shorts(0),0x7038:longs(visible,lines),0x7310:shorts(*([BLACK]*4)),
        0x7313:(8,4,struct.pack('<4h',1024,1024,1024,1024)),
        0x74c7:longs(left,top),0x74c8:longs(w,h)},2048)
    ifd(dst,2048,{33434:rat(1,tv),33437:rat(av,100),34855:shorts(min(iso,65535)),
        34864:shorts(3),34867:longs(iso),36864:binary(b'0231'),36867:ascii8(date),
        36868:ascii8(date),36881:ascii8(zone[:3]+':'+zone[3:]),37121:binary([1,2,3,0]),
        37380:rat(bias-15,3,True),37386:rat(35,1),37500:binary(maker[:end]),
        40960:binary(b'0100'),40961:shorts(1),40962:longs(w),40963:longs(h),
        42036:ascii8('R5 Lab virtual 35mm F4')},3072)
    ifd(dst,3072,{259:shorts(6),274:shorts(1),282:rat(72,1),283:rat(72,1),
        296:shorts(2),513:longs(small),514:longs(len(thumb))},4096)
    dst[small:small+len(thumb)]=thumb
    dst[full:full+len(view)]=view
    # No extra field of view is invented. The small sensor margins extend
    # the nearest RGGB cell of the optical image. The readout tail is black.
    src=memoryview(cfa).cast('B')
    out=memoryview(dst)
    black=struct.pack('<H',BLACK)*(rw-visible)
    for y in range(rh):
        sy=y-top
        sy=sy%2 if sy<0 else h-2+sy%2 if sy>=h else sy
        line=src[sy*2*w:(sy+1)*2*w]
        begin=base+y*2*rw
        p=begin+left*2
        q=p+w*2
        out[begin:p]=bytes(line[:4])*(left//2)
        out[p:q]=line
        out[q:begin+visible*2]=bytes(line[-4:])*((visible-w-left)//2)
        out[begin+visible*2:begin+rw*2]=black
    return dst

def read_preview(parts):
    """Read just the bounded primary preview of a locally recorded ARW."""
    parts=iter(parts)
    data=bytearray(next(parts,b''))
    check(len(data)>=4096 and data[:8]==b'II*\0\x08\0\0\0','ARW header')
    def fields(start):
        n,=struct.unpack_from('<H',data,start)
        check(n<=64 and start+2+12*n<=4096,'bad ARW IFD')
        return {k:v for k,t,c,v in struct.iter_unpack('<HHII',data[start+2:start+2+12*n])
                if t==4 and c==1}
    main=fields(8)
    check(main.get(330)==1024,'missing Sony raster')
    offset,count=main.get(513,0),main.get(514,0)
    end=offset+count
    check(4096<=offset and count>4 and end<=4<<20,'ARW preview outside header')
    sensor=fields(1024)
    for (w,h),(rw,rh,*_) in LAYOUT.items():
        if (sensor.get(256),sensor.get(257))==(rw,rh):break
    else:raise ValueError('unknown ARW dimensions')
    for part in parts:
        data.extend(part)
        if len(data)>=end:break
    check(len(data)>=end and data[offset:offset+2]==b'\xff\xd8'
          and data[end-2:end]==b'\xff\xd9','missing ARW preview')
    return bytes(data[offset:end]),(w,h)
