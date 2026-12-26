"""JPEG hardware model for the v8 board. No GUI or screen capture API."""
from datetime import datetime,timedelta,timezone
import sys,io,struct,zlib,hashlib
from pathlib import Path
if sys.platform=='linux':
    sys.path.insert(0,str(Path(__file__).resolve().parent/'_linux'))
from PIL import Image
from .disk import check
from .formats import SIZES,PREVIEW,MAX_JPEG

SENSOR=640*480*3
SHAPES={(640,426),(568,426),(640,360),(426,426),(640,396),(640,268),(532,426),(640,346)}
def describe(blob):
    return dict(size=len(blob),sha256=hashlib.sha256(blob).hexdigest(),crc=zlib.crc32(blob))

def exif(photo,stamp,av,tv,iso,comp):
    """Little-endian TIFF, ExifIFD and a JPEG-compressed IFD1 preview."""
    k=min(160/photo.width,120/photo.height)
    thumb=photo.resize((round(k*photo.width),round(k*photo.height)),Image.Resampling.LANCZOS,reducing_gap=2.0)
    tile=Image.new('RGB',(160,120))
    tile.paste(thumb,((160-thumb.width)//2,(120-thumb.height)//2))
    image=io.BytesIO()
    tile.save(image,'JPEG',quality=85,subsampling=1)
    jpeg=image.getvalue()
    data=bytearray(b'II\x2a\x00\x08\x00\x00\x00')
    date=stamp.strftime('%Y:%m:%d %H:%M:%S')
    tz=stamp.strftime('%z')
    def short(i):return 3,1,struct.pack('<H',i)
    def long(i):return 4,1,struct.pack('<I',i)
    def text(s):return 2,len(s)+1,s.encode('ascii')+b'\0'
    def rat(a,b):return 5,1,struct.pack('<II',a,b)
    def pack_ifd(tags):
        start=len(data)
        data.extend(struct.pack('<H',len(tags))+bytes(12*len(tags)+4))
        ptr={}
        for i,(key,(kind,count,raw)) in enumerate(sorted(tags.items())):
            pos=start+2+12*i
            struct.pack_into('<HHI',data,pos,key,kind,count)
            ptr[key]=pos+8
            if len(raw)>4:
                struct.pack_into('<I',data,pos+8,len(data))
                data.extend(raw)
                if len(data)&1:data.append(0)
            else:data[pos+8:pos+8+len(raw)]=raw
        return ptr,start+2+len(tags)*12
    # JPEG dimensions are in SOF and ExifIFD Pixel[XY]Dimension. TIFF-only
    # ImageWidth and ImageLength are inappropriate in a JPEG's IFD0.
    tags,chain=pack_ifd({271:text('SONY'),
          272:text('ILCE-7RM5'),274:short(1),282:rat(350,1),283:rat(350,1),296:short(2),
          305:text('R5 Lab v0.8 virtual JPEG'),306:text(date),531:short(2),34665:long(0)})
    struct.pack_into('<I',data,tags[34665],len(data))
    pack_ifd({33434:rat(1,tv),33437:rat(av,100),34855:short(min(iso,65535)),
        34864:short(3),34867:long(iso),36864:(7,4,b'0231'),
        36867:text(date),36868:text(date),36881:text(tz[:3]+':'+tz[3:]),
        37121:(7,4,b'\1\2\3\0'),37380:(10,1,struct.pack('<ii',comp,3)),37386:rat(35,1),
        40960:(7,4,b'0100'),40961:short(1),40962:long(photo.width),40963:long(photo.height),
        42036:text('Virtual 35mm F4')})
    struct.pack_into('<I',data,chain,len(data))
    tags,_=pack_ifd({259:short(6),274:short(1),282:rat(72,1),283:rat(72,1),296:short(2),
                      513:long(0),514:long(len(jpeg))})
    struct.pack_into('<I',data,tags[513],len(data))
    return b'Exif\0\0'+bytes(data)+jpeg

def encode(rgb,info,seconds,minutes,*,photo=None,quality=94):
    w,h,av,tv,iso,bias,frame,crc,source,aspect,epoch,mode,crop=info
    check((w,h) in SHAPES and len(rgb)==SENSOR and zlib.crc32(rgb)==crc,'incomplete sensor frame')
    check(0<av<=6400 and 0<tv<=32000 and 0<iso<=1000000 and 0<=bias<=30,'exposure range')
    stamp=datetime.fromtimestamp(seconds,tz=timezone(timedelta(minutes=minutes)))
    if photo is None:
        image=Image.frombytes('RGB',(640,480),rgb)
        photo=image.crop(((640-w)//2,(480-h)//2,(640+w)//2,(480+h)//2))
    metadata=exif(photo,stamp,av,tv,iso,bias-15)
    initial=quality
    while True:
        out=io.BytesIO()
        photo.save(out,'JPEG',quality=quality,subsampling=1,progressive=False,exif=metadata)
        jpeg=out.getvalue()
        if len(jpeg)<=MAX_JPEG or quality<=32:break
        quality=max(32,quality-max(4,min(25,int((len(jpeg)/MAX_JPEG-1)*25))))
    check(len(jpeg)<=MAX_JPEG,'JPEG overflow')
    return jpeg,dict(width=photo.width,height=photo.height,aperture=av,shutter=tv,iso=iso,bias=bias-15,frame=frame,
        sensor=describe(rgb),quality=quality,initial_quality=initial,source=source,aspect=aspect,
        active=describe(photo.tobytes()) if photo.size in SHAPES else None,
        epoch=epoch,mode=mode,crop=crop,timestamp=stamp.isoformat(),jpeg=describe(jpeg))

def decode(jpeg):
    check(8<len(jpeg)<=MAX_JPEG and jpeg[:2]==b'\xff\xd8' and jpeg[-2:]==b'\xff\xd9','incomplete JPEG')
    with Image.open(io.BytesIO(jpeg),formats=('JPEG',)) as pic:
        size=pic.size
        if size in SHAPES:screen=size
        else:
            screens={wh:PREVIEW[i] for group in SIZES for i,wh in enumerate(group)}
            screens[1620,1080]=PREVIEW[0]
            check(size in screens,'unsupported virtual camera image')
            screen=screens[size]
            pic.draft('RGB',screen)
        rgb=pic.convert('RGB')
        if rgb.size!=screen:rgb=rgb.resize(screen,Image.Resampling.LANCZOS)
        panel=Image.new('RGB',(640,480))
        panel.paste(rgb,((640-rgb.width)//2,(480-rgb.height)//2))
        return panel.tobytes(),dict(jpeg=describe(jpeg),image=describe(rgb.tobytes()),
                                   width=size[0],height=size[1])
