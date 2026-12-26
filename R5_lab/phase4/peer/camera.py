"""Local desktop controller for the A7R V appliance. No guest disk or network."""
from __future__ import annotations
import datetime as dt
import hashlib
import os
from pathlib import Path
import re
import secrets
import subprocess as sp
import time
from peer_profiles import SYSTEMS,BODY,RECALL,OS,ENDPOINT

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
W,H=640,480
FRAME=W*H*2
BOOT='03a7afcbe431280b'
CLEAR='34c69899504b36f1'
CODES={'e':0x1ac,'u':3,'l':0x15,'d':0x30,'r':0x1af,'m':0x1ab,'p':0x1f7,
       'x':0x1f8,'f':0x7095,'c':0x66}
LABELS=dict(e='确认',u='上',l='左',d='下',r='右',m='菜单',p='回放',x='删除 / 帮助',f='Fn',c='辅助')
SELECTORS=('ivq','12345')
ROTARY=''.join(SELECTORS)
# Short digest prefixes of whole *real* scanouts. These checkpoints are
# used only to decide whether the next deliberate button stroke is safe.
# There is no picture or UI fallback when the guest fails to draw.
GUIDES={
    'cn':('dddddeexdeem',[BOOT,'7a8e2052177a1fc5','df0546e58d72170f','eaf1b35e30e95661',
          '9f8a2a76fd93b5a3','204d94c5206173d7','fb413f2854cdd4d5','2db6a119a0c6c8c3',
          '6f6dd1b7b1ca4475','d3c96aa9223f4248','60b84bc03ea56517','6bcf74abbc15eaec']),
    'en':('eexdeem',[BOOT,'c749c58d40c9077d','f016230512caa1d8','dbae1809732f895f',
          'b0d835b52d4ccb27','7c06ba3274ca2d1f','6bcf74abbc15eaec']),
    'zh':('ddddeexdeem',[BOOT,'7a8e2052177a1fc5','df0546e58d72170f','eaf1b35e30e95661',
          '9f8a2a76fd93b5a3','a292f7d2ab74f886','2601b5527dcf8d3e','40903bf5d5354e15',
          'c7e7ba6f9fd403d1','98bd5781d359c7fb','6bcf74abbc15eaec']),
}
HOME_CODES={
    'cn':('89dc03c82b587cb5','25e562fb3f83da4f','eb50bc5dcc7084e8','24fd7b527d1c290a'),
    'zh':('eeddcdbc27b6620d','f7b799e87e70c89e','1b86e1fe5df61e08','ecad558640f41709'),
    'en':('6fc6956244547b71','a09185e73d7fa0af','b59bd07a91b53605','f1c3d152beac2076')}
DATE_PAGES={
    'cn':'3fce5c29ceebfa5a 8584efe9262fe04b 0f1da0f5eea250da 69c0c4cc9d8cca1f f135c755a869e67b 441a4582cc17b510 623c762e0acc2f12',
    'en':'bdd9bfbca0a743b3 83989832afd70565 157a9bd067e3d26c 28728a42a718cb72 e34ee093c4d11196 20125814c1e67679 817511a39d223a42',
    'zh':'a6bfd16eb718cd67 b01f0085cfb2bc39 f439a26dc79afbd9 71beb4d1c0783ced ddca631326481620 1e3cd114c8699b40 2fb56945accf22bf',
}
PHOTO_CODES={'cn':'ef4df7f71654a97b','zh':'6b48e6ea63480fd9','en':'b48c788e49c9b6c4'}
PHOTO_FULL={'cn':'c3effc9fa9cd4714','zh':'d4b3a74c881c51b6','en':'41562c76c1eea412'}
STANDBY=('6bcf74abbc15eaec','36348dcce859bfa8','05b6837337f11dc0','24105d9dd96d879c')

def test_profile(argv,default='screen'):
    if '--dual' in argv or '--bus' in argv:return 'dualboard'
    if '--camera' in argv:return 'camera'
    if '--firmware' in argv:return 'volumes'
    if '--os' in argv:return 'os400'
    if '--body' in argv:return 'body'
    if '--system' in argv:return 'station'
    if '--peer' in argv:return 'vpeer'
    return 'full' if '--full' in argv else 'dial' if '--dial' in argv else default

def photo_target(profile,lang):
    return (PHOTO_FULL if profile in ('full',)+SYSTEMS else PHOTO_CODES)[lang]
def rgba(raw):
    import numpy as np
    if len(raw)!=FRAME:raise ValueError('需要完整的 640×480 RGBA4444 帧')
    a=np.frombuffer(raw,dtype='<u2').reshape(H,W)
    return np.stack([((a>>k)&15)*17 for k in (12,8,4,0)],2).astype('uint8').tobytes()

def fingerprint(raw):
    return hashlib.sha256(raw).hexdigest()[:16]

class Guide:
    """Optional normal keypresses. Abort on timeout, intervention or mismatch."""
    def __init__(self,mode,complete=False):
        self.mode=mode
        self.steps,self.checkpoints=GUIDES[mode]
        if complete:
            self.steps=self.steps[:-4]+'eeueedeeem'
            self.checkpoints=self.checkpoints[:-3]+DATE_PAGES[mode].split()+self.checkpoints[-2:]
            assert len(self.steps)==len(self.checkpoints)
        self.index=0
        self.previous=0.
        self.seen_at=None
    def advance(self,code,now):
        if self.index>=len(self.steps):return ''
        if self.previous and now-self.previous>10:
            raise TimeoutError('画面与导航路径不符，请用方向键继续')
        at_standby=self.index==len(self.steps)-1 and code in STANDBY
        if not at_standby and code!=self.checkpoints[self.index]:
            self.seen_at=None
            return ''
        if self.seen_at is None:self.seen_at=now
        if now-self.seen_at<(.85 if self.index==0 else .26) or now-self.previous<.96:return ''
        ch=self.steps[self.index]
        self.previous=now
        self.seen_at=None
        self.index+=1
        return ch
    @property
    def finished(self):
        return self.index==len(self.steps)
    def landed(self,code,now):
        """Distinguish sending MENU from the appearance of the home screen.
        NO CARD blinks. Either final tile frame is allowed."""
        if not self.finished:return False
        if now-self.previous>10:raise TimeoutError('未确认菜单首页，请在相机上手动继续')
        return code in HOME_CODES[self.mode] and now-self.previous>=2.45

class Camera:
    def __init__(self,profile='screen',*,crop=None,instance='main',factory=False,firmware=None):
        self.firmware=firmware
        self.preview=None
        self.guiding=False
        self.power_save=4
        self.adc_mask=0
        self.adc_wait=0.
        self.allow_adc_retry=False
        self.retry_adc=False
        if firmware is not None:
            if profile!='v5':raise ValueError('v0.6 requires the virtual body')
            firmware.check_body(instance)
        self.instance=instance
        self.factory=factory
        self.off_at=0.
        self.drain_sd=False
        self.sync_at=0.
        self.committed=False
        self.commit_digest=None
        self.save_error=''
        self.date_confirmed=False
        self.setup_done=False
        self.wait_switch=False
        self.power_warning=''
        if profile not in ('screen','dial','full')+SYSTEMS:raise ValueError(profile)
        if crop is not None and (profile not in RECALL.values() or type(crop)!=int or crop not in (0,1,2)):
            raise ValueError('invalid crop preference')
        self.requested_crop=crop
        self.crop=None
        self.recalled=False
        self.record_copied=False
        self.record_closed=False
        self.peer_released=False
        self.profile=profile
        self.detents=['i','1']
        self.dial_ready=False
        self.name='r5_'+dt.datetime.now().strftime('%y%m%d_%H%M%S_')+secrets.token_hex(3)
        self.folder=HERE/'sessions'/self.name
        self.frames=self.folder/'frames'
        self.remote=profile in BODY
        self.livefile=self.frames/('panel.r5' if self.remote else 'preview.r5')
        self.input=self.folder/'keys.in'
        self.proc=None
        self.last_heartbeat=0
        self.changed=None
        self.frame=b''
        self.code=''
        self.status='准备启动'
        self.fault=''
        self.shutting=False
        self.shutdown_from=''
        self.started=0.
        self.screen=''
        self.last_button=0.
        self.stopping=False
        self.offset={}
        self.last_part={}
        self.received=0
        self.pressed=0
        self.cpus=0
        self.swap=False
        self.last_scanout=0.
        self.paused=False
        self.armed=False
        self.allow_pause=True
        self.progress=0
    def start(self):
        if self.proc:raise RuntimeError('重复启动')
        board='desktop' if self.profile=='screen' else 'dial'
        if self.profile=='vpeer':board='vlink'
        if self.profile=='station':board='station'
        if self.remote:board='body'
        if self.profile in OS:board='ports'
        if self.profile in ENDPOINT:board='link'
        if self.profile=='v5':board='v5'
        if self.firmware:
            board='v7' if self.instance.startswith(('v7_','q7_')) else 'v6'
            if self.instance.startswith(('v8_','q8_')):board='v8'
        for f in (f'build/{self.profile}.cpio',f'build/{self.profile}.json',f'out/qemu-r5-{board}','launch.py'):
            if not (HERE/f).is_file():raise FileNotFoundError(f)
        for f in ('fs/nflasha3/vmlinux.bin','fs/nflasha3/av-cam.bin','fs/nflasha15/lib/appFw.so'):
            if not (ROOT/'固件解包_A7R5_4.00'/f).is_file():raise FileNotFoundError(f)
        self.folder.mkdir(parents=True,exist_ok=False)
        if self.profile=='v5':
            from body_store import directory
            directory(self.instance)
            (self.folder/'instance').write_text(self.instance,encoding='ascii')
            (self.folder/'controls.bin').touch()
            if self.firmware:
                import json
                (self.folder/'firmware.json').write_text(json.dumps(self.firmware.record()),encoding='ascii')
                if board=='v8':
                    import datetime
                    minutes=int(datetime.datetime.now().astimezone().utcoffset().total_seconds()//60)
                    (self.folder/'clock-zone').write_text(str(minutes),encoding='ascii')
                    if getattr(self,'no_card',False):
                        if not self.instance.startswith('q8_'):raise ValueError('需要独立的测试机身')
                        (self.folder/'no-card').touch()
                if getattr(self,'wake_body',None):
                    (self.folder/'wake-body').write_text(self.wake_body,encoding='ascii')
                if getattr(self,'cp_off_control',False):
                    if not self.instance.startswith('q7_'):raise ValueError('需要独立的测试机身')
                    (self.folder/'control-cp-off').touch()
            if self.factory:(self.folder/'factory').touch()
        self.beat()
        cmd=['wsl.exe','-d','A7RV-Research','-u','ubuntu','--exec','python3','-B',
             'R5_lab/phase4/peer/launch.py',self.name,self.profile,'--live','86400','--watch-viewer']
        if self.requested_crop is not None:cmd+=['--crop',str(self.requested_crop)]
        self.started=time.monotonic()
        with (self.folder/'launcher.log').open('wb') as log:
            if self.firmware:
                from v6.stream import Stream
                self.preview=Stream(self.folder,native=board in ('v7','v8'),stills=board=='v8')
            self.proc=sp.Popen(cmd,cwd=ROOT,stdin=sp.PIPE if self.preview else sp.DEVNULL,
                               stdout=sp.PIPE if self.preview else log,stderr=log if self.preview else sp.STDOUT,
                               creationflags=getattr(sp,'CREATE_NO_WINDOW',0))
            if self.preview:self.preview.start(self.proc)
        self.status='正在加载固件'
    def beat(self):
        self.last_heartbeat=time.monotonic()
        (self.folder/'active').touch()
    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None
    @property
    def ready(self):
        # A clear OSD is legitimate while DISP switches overlays. The
        # independent image plane remains active and keys must still work.
        playing=(self.armed and self.preview and self.instance.startswith(('q8_','v8_'))
                 and self.screen in ('scr7102_0001','scr7102_0002','scr7102_0003'))
        return self.running and bool(self.code) and (self.code!=CLEAR or bool(playing)) and not (
            self.stopping or self.shutting or self.fault)
    def read_lines(self,name):
        path=self.folder/name
        try:
            with path.open('rb') as f:
                f.seek(self.offset.get(name,0))
                data=f.read(1<<20)
                self.offset[name]=f.tell()
        except (FileNotFoundError,PermissionError):return []
        if not data:return []
        a=(self.last_part.get(name,b'')+data).split(b'\n')
        self.last_part[name]=a.pop()[-2048:]
        return [line.decode('utf8','replace').rstrip('\r') for line in a]
    def read_signals(self):
        for s in self.read_lines('power.tsv'):
            if s.endswith('card failed'):
                self.fault='存储卡同步失败，请查看 card-fault.log。已保留上次有效存档。'
            if s.endswith('cp7 failed'):
                self.fault='原厂协处理器未就绪，本次未使用模型代答。详见 cp-fault.log。'
            if self.preview and (m:=re.search(r'power-save ([0-5])$',s)):self.power_save=int(m[1])
            if s.endswith('\tpaused'):self.paused=True
            if s.endswith('\trunning'):self.paused=False
        for s in self.read_lines('guest.log'):
            if self.profile=='v5':
                if re.search(r'open screen: scr0103_0015_\w+ -> scr0103_0022',s):self.date_confirmed=True
                if self.date_confirmed and 'open screen: scr0103_0024 -> rep_boot' in s:self.setup_done=True
            if self.remote:
                if m:=re.search(r'R5_RECALL reg=2cf027d prior=\d requested=([012]) read=\1 width=1 rc=\d+ save=0',s):
                    self.recalled=int(m[1])==self.requested_crop
                if m:=re.search(r'R5_AREA_READ reg=2cf027d width=1 value=([012])\b',s):
                    self.crop=int(m[1])
            if self.profile in SYSTEMS:
                if 'R5_FRAME_DMA readback=1393525 matches=1 sha256=c34ca8217e45d192d411e7c459fd6ce25cc5ca95e6c3129e61bb0c6155f04b2d' in s:
                    self.record_copied=True
                if 'R5_ROM_STATUS' in s and 'phase=0 ' in s and 'status=0' in s:
                    self.record_closed=self.record_copied
                if 'R5_ROM_FAILED' in s or 'R5_CCF_REJECT' in s:
                    self.fault='虚拟 PCIe 设备未就绪，请查看本次启动记录'
            if 'Brought up 4 CPUs' in s:
                self.cpus=4
                self.status='内核已启动'
                self.progress=1
            if 'R5_LAB_READY' in s:
                self.status='正在加载原厂驱动'
                self.progress=2
            if 'R5_BOOTIN_BEGIN' in s:
                self.status='正在启动相机应用'
                self.progress=3
            if ('R5_LIRO_OSD' if self.remote else 'R5_OSD_SWAP') in s:
                self.swap=True
                self.progress=max(self.progress,4)
            m=re.search(r'open screen: \S+ -> (scr\d{4}_(?:\d{4}|boot|shutdown)|rep_[a-z]+)',s)
            if m:
                if m[1]=='scr0039_shutdown':self.shutdown_from=self.screen
                self.screen=m[1]
                if self.screen in ('scr0132_0001','scr7001_1003','rep_menu'):self.dial_ready=True
                if self.screen.startswith('scr0039_shutdown'):self.shutting=True
            if any(t in s for t in ('R5_LAB_FAILED','Kernel panic','Entering exception monitor',
               'Internal error: Oops','R5_OSD_EXIT','R5_POWER_STOP','R5_VOLUME_STOP',
               'im.elf: lib_assert.cpp','assert at cons/','R5_LENS_EXIT')):
                self.fault='相机系统启动或运行异常，请查看本次日志'
        for s in self.read_lines('gpe.log'):
            if self.preview and (m:=re.match(r'ADC_START unit=([01]) n=2 ports=0fff ',s)):
                self.adc_mask|=1<<int(m[1])
            if self.profile in ENDPOINT:
                if s=='LINK_SNAPSHOT phase=0 ticket=72560003 status=0':
                    self.peer_released=True
                self.record_closed=self.record_copied and self.peer_released
                if s.startswith('LAYER ') and ' valid=1' in s:
                    self.swap=True
                    self.progress=max(self.progress,4)
                if s.startswith('LINK_ERROR '):
                    self.fault='虚拟协处理器消息队列异常，请查看本次日志'
            if s.startswith('DIAL_SET key='):
                c=s[len('DIAL_SET key='):][:1]
                if c:
                    for idx,group in enumerate(SELECTORS):
                        if c in group:self.detents[idx]=c
            if s.startswith('LAYER ' if self.remote else 'READBACK '):self.received+=1
            if self.remote and s.startswith('PANEL_DMA ') and 'match=1 published=1 ' not in s:
                self.fault='虚拟协处理器显存回读异常，请查看本次日志'
            if s.startswith('KEY_UP '):self.pressed+=1
            if s.startswith('CP7_FAULT '):self.fault='原厂协处理器返回值异常。请检查本次 cp.jsonl 和 gpe.log。'
            if s.startswith(('CMF_STOP','PE_STOP','LDEC_STOP','LDEC_REJECT')):
                self.fault='虚拟显示设备停止，请查看本次日志'
        if self.preview:
            for s in self.read_lines('dial.log'):
                if m:=re.fullmatch(r'AP_PREFERENCE key=2cf0050 value=([0-5])',s):self.power_save=int(m[1])
            gate={'scr0132_0001':1,'scr0135_0001':2}.get(self.screen,0)
            if self.screen.startswith('scr7036_'):gate=3
            if self.instance.startswith(('q8_','v8_')) and self.screen in ('scr7102_0001','scr7102_0002','scr7102_0003'):
                gate=4
            self.preview.configure(gate=0 if self.guiding or self.shutting or
                                   (self.off_at and not self.drain_sd) else gate)
    def poll(self):
        """Return a new complete frame or None. Never substitute demo content."""
        if not self.proc:return
        if not self.running:
            self.status='已停止'
            if not self.stopping and not self.fault:
                self.fault='虚拟机已退出，请查看 launcher.log'
            return
        if time.monotonic()-self.last_heartbeat>=4:self.beat()
        if self.stopping:return
        self.read_signals()
        if self.preview and self.adc_wait and self.adc_mask!=3 and time.monotonic()-self.adc_wait>3:
            self.retry_adc=bool(self.allow_adc_retry and not self.fault and not self.armed and
                not self.off_at and not self.shutting and not self.pressed and not self.factory)
            if not self.retry_adc and not self.fault:
                self.fault='按键采样未就绪，请重新开机。本次未写入机身设置。'
            self.stop()
            return
        if self.off_at:
            self.poll_shutdown()
            return
        try:
            st=self.livefile.stat()
            stamp=(st.st_mtime_ns,st.st_ino)
            if stamp==self.changed or st.st_size!=(0x140000 if self.remote else FRAME):return
            # Close the handle before processing. The VM replaces the file.
            raw=self.livefile.read_bytes()
        except (FileNotFoundError,PermissionError):return
        if self.remote:
            from liro import layer
            try:raw=layer(raw)
            except ValueError:
                self.fault='原厂屏显层的格式与本机配置不一致'
                return
        if len(raw)!=FRAME:return
        if self.preview and not self.armed and self.adc_mask!=3 and fingerprint(raw)!=CLEAR:
            if not self.adc_wait:self.adc_wait=time.monotonic()
            return
        self.changed=stamp
        self.code=fingerprint(raw)
        if self.code in STANDBY:self.dial_ready=True
        self.frame=raw
        self.last_scanout=time.monotonic()
        if self.code!=CLEAR:
            self.status='运行中'
            self.progress=5
            if not self.armed:
                (self.folder/'displayed').touch()
                self.armed=True
        return raw
    def key(self,ch):
        if self.off_at:return False
        if len(ch)!=1:raise ValueError(ch)
        if ch in ROTARY:
            if self.profile=='screen' or not self.dial_ready:return False
        elif ch not in CODES:raise ValueError(ch)
        if not self.ready or not self.input.is_file():return False
        # Avoid building up an unbounded queue on a busy guest.
        if self.input.stat().st_size-self.pressed>=4:return False
        if self.paused or (self.folder/'pause').exists():self.resume()
        with self.input.open('ab') as out:out.write(ch.encode('ascii'))
        self.last_button=time.monotonic()
        return True
    def event(self,op,a=0,b=0,c=0):
        import struct
        if self.profile!='v5' or not self.running or self.stopping:return False
        if op not in (1,2,3,4,5,6):return False
        if self.off_at and op not in (4,5):return False
        if not self.ready and op not in (4,5,6):return False
        if self.paused or (self.folder/'pause').exists():self.resume()
        path=self.folder/'controls.bin'
        with path.open('ab') as f:f.write(struct.pack('<4i',op,a,b,c))
        return True
    def power_off(self):
        if self.profile!='v5' or not self.running or self.stopping or self.off_at:return
        if not self.armed or self.fault:
            self.stop()
            return
        self.guard(False)
        self.resume()
        self.wait_switch=self.screen in ('scr0203_0006','scr0203_0004')
        self.drain_sd=self.instance.startswith(('v8_','q8_'))
        (self.folder/'off').touch()
        if not self.shutting and not self.drain_sd:self.event(4)
        self.off_at=time.monotonic()
    def poll_shutdown(self):
        now=time.monotonic()
        elapsed=now-self.off_at
        if self.drain_sd:
            # Keep the AP, still imager and Fsys alive until every preceding
            # contact and the last snapshot have been acknowledged.
            if (self.folder/'sd-synced').is_file():
                self.drain_sd=False
                self.off_at=now
                if not self.shutting:self.event(4)
            elif elapsed>120 or (self.folder/'save-failed').is_file():
                self.save_error='存储卡同步未完成，请检查本次 power.tsv 和 card-fault.log。'
                self.stop()
            return
        if not self.sync_at and elapsed>=2.4 and (self.shutting or elapsed>=(60 if self.wait_switch else 9)):
            if not self.shutting:
                self.power_warning='未观察到原厂关机画面，已单独同步设置。请在开机后复核。'
            self.event(5,int(self.setup_done))
            self.sync_at=now
        # Preserve the verified commit identity before desktop log rotation.
        # A sleeping body can outlive the five most recent session summaries.
        commit=self.folder/'committed'
        if commit.is_file():
            try:
                sig=commit.read_text('ascii')
                if re.fullmatch('[a-f0-9]{64}',sig):self.commit_digest=sig
            except (OSError,ValueError):pass
        if self.commit_digest and (not self.instance.startswith(('v8_','q8_')) or (self.folder/'sd-synced').exists()):
            self.committed=True
            self.stop()
        elif (self.folder/'save-failed').is_file() or (self.sync_at and now-self.sync_at>42):
            self.save_error='保存未确认，保留上次存档。请检查本次目录中的 power.tsv'
            self.stop()
    def pause(self):
        if self.ready:(self.folder/'pause').touch()
    def resume(self):
        (self.folder/'pause').unlink(missing_ok=True)
        (self.folder/'resume').touch()
    def guard(self,enabled):
        self.allow_pause=enabled
        p=self.folder/'continuous'
        if enabled:p.unlink(missing_ok=True)
        else:p.touch()
    def save(self,folder=None):
        if not self.frame or self.code==CLEAR:raise ValueError('暂无相机画面')
        from PIL import Image
        d=self.folder/'captures' if folder is None else folder
        d.mkdir(parents=True,exist_ok=True)
        p=d/(dt.datetime.now().strftime('%H%M%S_%f')+'_'+self.code[:8]+'.png')
        Image.frombytes('RGBA',(W,H),rgba(self.frame)).save(p)
        return p
    def stop(self):
        if self.proc is not None and not self.stopping:
            (self.folder/'stop').touch()
            self.stopping=True
            self.status='正在关闭'
