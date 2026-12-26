"""Still capture at the native menu resolution, independent of the LCD plane."""
from pathlib import Path
from .codec import Image,encode,describe,SENSOR
from .scene import original,aperture
from .formats import SIZES,PREVIEW,dimensions
from .disk import check
import ctypes as c
import struct
import zlib

def raw_sensor(size,frame,crop,screen,pixels,gain,tone):
    w,h=size
    check(size in [s for table in SIZES for s in table] and screen in PREVIEW)
    check(len(gain)==512 and len(tone) in (4096,16384) and (pixels is None or len(pixels)==w*h*3))
    sensor=c.CDLL(str(Path(__file__).resolve().parents[1]/'out/pixels8.so')).sample8
    sensor.argtypes=[c.c_uint]*7+[c.c_void_p]*5
    sensor.restype=c.c_int
    linear=bytearray(w*h*2)
    rgb=bytearray(w*h*3)
    check(not sensor(w,h,frame,crop,*screen,len(tone),pixels,gain,tone,
          c.byref(c.c_ubyte.from_buffer(linear)),c.byref(c.c_ubyte.from_buffer(rgb))),'virtual CMOS sampling')
    return linear,rgb

def expose(mem,ticket,scenes):
    info=struct.unpack_from('<13I',mem,548)
    pw,ph,av,tv,iso,bias,frame,crc,source,aspect,epoch,mode,crop=info
    size_code,stamp=struct.unpack_from('<II',mem,608)
    jh,ratio,fmt,raw_type,quality,slot_size=struct.unpack_from('<6I',mem,640)
    tz,=struct.unpack_from('<i',mem,12)
    preview=mem[0x200000:0x200000+SENSOR]
    model=dict(size=size_code,format=fmt,file_type=jh,raw_type=raw_type,quality=quality,
               aspect=ratio,slot1=slot_size)
    check(size_code<=2 and (pw,ph) in PREVIEW,'missing AppFw size')
    check(jh==0 and fmt in (0,1,3),'unsupported HEIF or recording combination')
    check(zlib.crc32(preview)==crc,'incomplete aperture sample')
    make_raw=fmt in (0,1)
    check(not make_raw or (source in (0,1) and aspect<4),'ARW needs a still scene')
    check(0<av<=6400 and 0<tv<=32000 and 0<iso<=1000000 and 0<=bias<=30,'exposure range')
    pixels=None
    scene=dict(kind='preview',resolution=[pw,ph])
    photo=None
    raw=None
    # Video/webcam sources deliberately retain the pitch of their incoming
    # frame. Never pass a 640-pixel video frame off as a 60 MP scene.
    if source in (0,1) and aspect<4:
        output=dimensions(size_code,aspect,crop)
        # ARW covers the full active 3:2 raster. The selected JPEG crop is
        # applied only to the developed image, never to the CFA source.
        mask=0 if make_raw else aspect
        size=dimensions(0,mask,crop) if make_raw else output
        if source==1:
            data=scenes.get(epoch)
            check(data is not None,'original input no longer matches the preview')
            im=original(data)
            box=aperture(im.size,mask,crop)
            scene=dict(kind='still',file=describe(data),resolution=im.size,box=box,
                       upsampled=box[2]-box[0]<size[0] or box[3]-box[1]<size[1])
            if im.size==size and box==(0,0,*size):
                pixels=im.tobytes()
            else:
                pixels=im.resize(size,Image.Resampling.LANCZOS,box=box,reducing_gap=3).tobytes()
            im.close()
            scene['sampled']=describe(pixels)
        else:
            scene=dict(kind='chart',phase=(frame-1)%125,reference=frame-1)
        gain=mem[0x1000:0x1200]
        tone=mem[0x2000:0x3000]
        if make_raw:
            gain=mem[0x3000:0x3200]
            check(gain[:2]==b'\x00\x02','missing 14-bit transfer')
            tone=bytes(tone[max(0,((v-512)*4095+7935)//15871)] for v in range(16384))
        cfa,rgb=raw_sensor(size,frame-1,crop,PREVIEW[mask],pixels,gain,tone)
        del pixels
        scene.update(transfer=describe(gain+tone),developed=describe(rgb))
        scene['rggb14' if make_raw else 'rggb12']=describe(cfa)
        photo=Image.frombytes('RGB',size,bytes(rgb))
        del rgb
        if make_raw:
            from .arw import arw
            raw=arw(cfa,photo,info,stamp,tz)
            scene.update(arw_size=size,arw=describe(raw),encoding='ARW uncompressed 14-bit')
        del cfa
        if fmt==0:
            return b'',raw,dict(seq=ticket,scene=scene,model=model,width=size[0],height=size[1],
                aperture=av,shutter=tv,iso=iso,bias=bias-15,frame=frame,epoch=epoch,source=source,
                aspect=aspect,crop=crop,mode=mode,sensor=describe(preview),jpeg=describe(b''))
        if size!=output:photo=photo.resize(output,Image.Resampling.LANCZOS,box=aperture(size,aspect))
    jpeg,meta=encode(preview,info,stamp,tz,photo=photo,quality=(96,92,85,74)[quality] if quality<=3 else 92)
    meta.update(seq=ticket,scene=scene,model=model)
    return jpeg,raw,meta

