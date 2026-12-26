"""One immutable local scene. Crop in original pixel coordinates before sampling."""
from io import BytesIO
MAX_BYTES=192*1024**2
MAX_PIXELS=128_000_000
STILL_PACKET=0x38523549

def original(source):
    from PIL import Image,ImageOps
    if not 0<len(source)<=MAX_BYTES:raise ValueError('输入图片大小超限')
    with Image.open(BytesIO(source),formats=('JPEG','PNG','BMP','WEBP')) as pic:
        if pic.width*pic.height>MAX_PIXELS:raise ValueError('图片超过 1.28 亿像素')
        # The same immutable first frame and EXIF orientation feed both paths.
        if pic.getexif().get(274,1)!=1:
            return ImageOps.exif_transpose(pic).convert('RGB')
        return pic.convert('RGB')

def aperture(size,aspect=0,crop=False):
    """Centered 3:2 base aperture, then the AP aspect mask, then APS-C."""
    x,y=size
    w=min(float(x),y*1.5)
    h=w/1.5
    if aspect==1:w=h*4/3
    elif aspect==2:h=w*9/16
    elif aspect==3:w=h
    elif aspect not in (0,):raise ValueError('unsupported still aspect')
    if crop:w,h=w*2/3,h*2/3
    return ((x-w)/2,(y-h)/2,(x+w)/2,(y+h)/2)

def preview(data):
    from PIL import Image
    image=original(data)
    sensor=Image.new('RGB',(640,480))
    small=image.resize((640,426),Image.Resampling.LANCZOS,box=aperture(image.size),reducing_gap=2)
    sensor.paste(small,(0,27))
    return sensor.tobytes()

