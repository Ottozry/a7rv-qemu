"""One local source per VM. No network, audio, or automatic webcam access."""
from pathlib import Path
import math,os,threading,time
from v6.stream import W,H
KINDS=('动态标板','本地图片','本地视频','电脑摄像头','原厂图层')
STILLS={'.jpg','.jpeg','.png','.bmp','.webp'}
MOVIES={'.mp4','.mov','.avi','.mkv','.webm','.m4v'}

def local(path):
    if not path or str(path).startswith(('\\\\','//')):raise ValueError('仅接受本地文件')
    p=Path(path)
    if p.is_symlink() or not p.is_file():raise ValueError('请选择本地文件')
    if os.name=='nt':
        from ctypes import windll
        if windll.kernel32.GetDriveTypeW(p.resolve().anchor)==4:raise ValueError('不读取网络驱动器')
    return p

def pixels(image):
    """Fit the source to the native 4:3 input aperture, center crop without stretch."""
    import cv2
    height,width=image.shape[:2]
    if not width or not height or height*width>128*10**6:raise ValueError('输入图像尺寸超限')
    h=min(height,max(1,round(width*H/W)))
    w=min(width,max(1,round(height*W/H)))
    top,left=(height-h)//2,(width-w)//2
    image=image[top:top+h,left:left+w]
    frame=cv2.resize(image,(W,H),interpolation=cv2.INTER_AREA if w>W else cv2.INTER_LINEAR)
    return cv2.cvtColor(frame,cv2.COLOR_BGR2RGB).tobytes()

class Source:
    def __init__(self,stream):
        self.stream=stream
        self.epoch=0
        self.kind=0
        self.path=None
        self.name=KINDS[0]
        self.error=''
        self.last=0
        self.count=0
        self.paused=False
        self.lock=threading.Lock()
        self.thread=None
        self.leave=threading.Event()
        self.closed=False
    def select(self,kind,path=None,*,allow_camera=False):
        if kind not in range(5):raise ValueError('不支持的取景源')
        if kind==3 and not allow_camera:raise ValueError('需要本人选择并允许使用电脑摄像头')
        if kind in (1,2):
            path=local(path)
            if path.suffix.lower() not in (STILLS if kind==1 else MOVIES):raise ValueError('不支持的本地文件')
        with self.lock:
            if self.closed:return
            self.leave.set()
            self.leave=threading.Event()
            self.epoch+=1
            self.kind=kind
            self.path=path if kind in (1,2) else None
            self.name=path.name if kind in (1,2) else KINDS[kind]
            self.error=''
            self.count=0
            self.last=time.monotonic()
            self.stream.configure(kind=kind if kind in (0,4) else 4,epoch=self.epoch)
            self.thread=None
            if kind in (1,2,3):
                self.thread=threading.Thread(target=self._decode,args=(self.leave,kind,path),daemon=True)
                self.thread.start()
    def _decode(self,stop,kind,path):
        capture=None
        try:
            if kind==1 and getattr(self.stream,'stills',False):
                from v8.scene import preview,MAX_BYTES
                if path.stat().st_size>MAX_BYTES:raise ValueError('输入图片文件过大')
                with path.open('rb') as f:data=f.read(MAX_BYTES+1)
                image=preview(data)
                with self.lock:
                    if stop.is_set() or self.closed:return
                    self.stream.configure(kind=kind,epoch=self.epoch,rgb=image,original=data)
                    self.count+=1
                    self.last=time.monotonic()
                return
            import cv2
            import numpy as np
            if stop.is_set():return
            if kind==1:
                if path.stat().st_size>192*1024**2:raise ValueError('输入图片文件过大')
                from PIL import Image
                with Image.open(path) as im:
                    if im.width*im.height>128*10**6:raise ValueError('图片超过 1.28 亿像素')
                frame=cv2.imdecode(np.fromfile(str(path),dtype=np.uint8),cv2.IMREAD_COLOR)
                if frame is None:raise ValueError('图片解码失败')
                self._put(stop,kind,pixels(frame))
                return
            if kind==2:
                # Limit FFmpeg to local containers. Never play any audio track.
                with path.open('rb') as f:sig=f.read(12)
                if (sig[4:8] not in (b'ftyp',b'moov',b'wide',b'mdat') and
                   not sig.startswith(b'\x1a\x45\xdf\xa3') and
                   not (sig[:4]==b'RIFF' and sig[8:]==b'AVI ')):
                    raise ValueError('请选择 MP4、MOV、AVI、MKV 或 WebM 本地视频')
                os.environ['OPENCV_FFMPEG_CAPTURE_OPTIONS']='protocol_whitelist;file'
                capture=cv2.VideoCapture(str(path),cv2.CAP_FFMPEG)
            else:
                if stop.is_set():return
                capture=cv2.VideoCapture(0,cv2.CAP_DSHOW)
            if not capture.isOpened():raise ValueError('无法打开'+KINDS[kind])
            rate=capture.get(cv2.CAP_PROP_FPS)
            rate=rate if math.isfinite(rate) and 1<=rate<=240 else 25.
            deadline=time.monotonic()
            sent=0.
            while not stop.is_set() and not self.stream.closed:
                if kind==2 and (self.paused or not self.stream.flags[5]):
                    self.last=time.monotonic()
                    stop.wait(.08)
                    deadline=time.monotonic()
                    continue
                good,frame=capture.read()
                if not good and kind==2:
                    capture.set(cv2.CAP_PROP_POS_FRAMES,0)
                    good,frame=capture.read()
                if not good:raise ValueError('取景源中断')
                now=time.monotonic()
                if now-sent>=.032 or rate<=30:
                    self._put(stop,kind,pixels(frame))
                    sent=now
                if kind==2:
                    deadline=max(now-.12,deadline)+1/rate
                    stop.wait(max(0.,deadline-time.monotonic()))
        except Exception as exc:
            with self.lock:
                if not stop.is_set():self.error=(str(exc).strip() or '无法读取取景源').splitlines()[0][:160]
        finally:
            if capture is not None:capture.release()
    def _put(self,stop,kind,rgb):
        with self.lock:
            if stop.is_set() or self.closed:return
            self.stream.configure(kind=kind,epoch=self.epoch,rgb=rgb)
            self.count+=1
            self.last=time.monotonic()
    def close(self):
        with self.lock:
            self.closed=True
            self.leave.set()
            self.epoch+=1
            self.stream.configure(kind=4,epoch=self.epoch)
        if self.thread and self.thread.is_alive():self.thread.join(.25)

