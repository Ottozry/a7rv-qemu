"""Windows Qt / WSL / QEMU integration. Fresh isolated bodies only. Never opens a webcam."""
from pathlib import Path
import os,sys,time,json,hashlib,secrets,traceback,shutil,re,tempfile,zlib,struct
os.environ['QT_QPA_PLATFORM']='offscreen'
os.environ['PATH']=sys.prefix+';'+str(Path(sys.prefix)/'Library/bin')+';'+os.environ['PATH']
from viewer6 import CameraWindow,Chooser,application,C,Q,Qt,choose
NATIVE='--v7' in sys.argv
if NATIVE:
    from viewer7 import CameraWindow,Chooser,choose
from camera import HERE,BOOT,HOME_CODES
from v6.longview import LongView
from PyQt5.QtTest import QTest
from body_store import decode,directory,commit
from PIL import Image
import numpy as np
import cv2
from collections import Counter

class Trial:
    def __init__(self,key,tag='',*,seed=None):
        self.fw=choose(key)
        self.suffix=secrets.token_hex(4)
        self.body=lambda fw:('q7_' if NATIVE else 'q6_')+fw.sha[:8]+'_'+self.suffix
        self.folder=directory(self.body(self.fw))
        self.folder.mkdir()
        if seed:
            assert seed=='qa_414532e4' and key=='stock'
            commit(self.folder/'body.bin',decode((directory(seed)/'body.bin').read_bytes()))
        self.out=HERE/'proof'/('v7' if NATIVE else 'v6')/'trials'/self.suffix
        self.out.mkdir(exist_ok=False,parents=True)
        self.data={'pass':False,'steps':[],'sessions':[],'tag':tag,'first':key}
        self.errors=[]
        def fault(t,v,b):
            traceback.print_exception(t,v,b)
            self.errors.append(str(v))
        sys.excepthook=fault
        self.w=CameraWindow(self.fw,body=self.body)
        self.w.setAttribute(Qt.WA_DontShowOnScreen,True)
        self.w.resize(1210,728)
        self.w.show()
        self.w.storage.show()
        self.w.launch()
        print('TEST',self.suffix,self.w.vm.name,key,flush=True)
    def wait(self,fn,timeout=12,condition='wait'):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            QTest.qWait(25)
            a=self.w.vm
            if self.errors or a.fault or a.save_error:raise RuntimeError((a.name,a.fault,a.save_error,self.errors))
            if fn():return
        raise TimeoutError((condition,a.name,a.screen,a.code,a.pressed,self.w.note.text(),self.w.message,
                        a.preview and a.preview.error,a.preview and a.preview.flags))
    def click(self,button):
        assert button.isVisible() and button.isEnabled(),button.text()
        QTest.mouseClick(button,Qt.LeftButton)
    def key(self,k,ms=910):
        a=self.w.vm
        before=a.pressed
        self.click((self.w.keycaps if k in self.w.keycaps else self.w.dial_caps)[k])
        self.wait(lambda:a.pressed>before,condition='press '+k)
        QTest.qWait(ms)
    def shutter(self):
        w=self.w
        QTest.keyPress(w,Qt.Key_H)
        QTest.qWait(480)
        QTest.keyRelease(w,Qt.Key_H)
        self.live()
        QTest.qWait(950)
    def live(self,kind=0,gate=1):
        self.wait(lambda:self.w.shown and self.w.shown.kind==kind and self.w.shown.words[15]==gate and
                  time.monotonic()-self.w.shown.at<.25 and self.w.shown.epoch==self.w.source.epoch,condition='live')
    def write(self):
        (self.out/'result.json').write_text(json.dumps(self.data,indent=2),encoding='ascii')
    def mark(self,title,window=False):
        w=self.w
        a=w.vm
        f=w.shown
        item=dict(title=title,session=a.name,screen=a.screen,raw=a.code,pressed=a.pressed,
                   host=a.preview.frames,crc_errors=a.preview.bad,display=w.delivered,sleep=a.power_save)
        assert a.frame and not a.preview.error and not a.preview.bad
        raw=a.save()
        shutil.copyfile(raw,self.out/(title+'-raw.png'))
        if f:
            assert zlib.crc32(f.rgb)==f.words[31]
            Image.frombytes('RGB',(640,480),f.rgb).save(self.out/(title+'.png'))
            item.update(words=f.words,fps=round(a.preview.fps,2),match=zlib.crc32(a.frame)==f.words[25])
        else:shutil.copyfile(raw,self.out/(title+'.png'))
        if window:assert w.grab().save(str(self.out/(title+'-window.png')))
        self.data['steps'].append(item)
        print(title,a.screen,a.code,round(a.preview.fps,1),a.power_save,f and f.exposure,flush=True)
        self.write()
        return f
    def guide(self):
        w=self.w
        self.wait(lambda:w.vm.ready,128,'first LCD')
        a=w.vm
        assert a.adc_mask==3
        QTest.qWait(680)
        if a.code==BOOT:
            self.click(w.guide_buttons['cn'])
            self.wait(lambda:w.guide is None,60,'language')
            assert a.screen=='scr7001_1003',(a.screen,a.code,w.message)
            self.mark('home' if a.firmware==self.fw else 'alt-home',True)
            if a.firmware.key=='stock':assert a.code in HOME_CODES['cn']
        else:self.live()
    def long(self):
        w=self.w
        def accept_power():
            box=Q.QApplication.activeModalWidget()
            if box and box.windowTitle()=='长时取景':box.yes.click()
        C.QTimer.singleShot(120,accept_power)
        self.click(w.continuous)
        assert isinstance(w.guide,LongView)
        self.wait(lambda:w.guide is None,45,'power guide')
        self.mark('no-sleep',True)
        assert w.vm.code=='960ceb2a2ead7ee4',(w.vm.code,w.message)
        self.wait(lambda:w.vm.power_save==0,condition='backup power setting')
    def measure(self,duration=10,record=True):
        w=self.w
        a=w.vm
        self.live()
        start=time.monotonic()
        last=first=w.shown.n
        host=a.preview.frames
        rendered=w.delivered
        checks=set()
        stamps=[]
        samples=[]
        assert start and w.shown
        blackout=0
        while time.monotonic()<start+duration:
            QTest.qWait(8)
            f=w.shown
            if not f:blackout+=1
            if not f or f.n==last:continue
            assert f.n>last and f.words[31]==zlib.crc32(f.rgb)
            checks.add(f.words[24])
            stamps.append((time.monotonic()-start,f.n,f.serial,f.words[24],f.words[25],f.words[31]))
            last=f.n
            if record and len(samples)<140 and time.monotonic()>=start+len(samples)/20:samples.append(f.rgb)
        t=time.monotonic()-start
        val=dict(seconds=round(t,3),device=last-first,host=a.preview.frames-host,shown=w.delivered-rendered,
           host_fps=round((a.preview.frames-host)/t,2),display_fps=round((w.delivered-rendered)/t,2),
           max_gap=round(max(np.diff([0]+[i[0] for i in stamps]+[t])),3),distinct=len(checks),
           crc_errors=a.preview.bad,gate=w.shown.words[15],sleep=a.power_save,missing_samples=blackout)
        self.data.setdefault('streams',[]).append(val)
        with (self.out/('frames%d.tsv'%len(self.data['streams']))).open('w',encoding='ascii') as fp:
            print('s\tid\tosd_serial\tsensor_crc\tosd_crc\tlcd_crc',file=fp)
            for row in stamps:print('%.5f\t%d\t%d\t%08x\t%08x\t%08x'%row,file=fp)
        self.write()
        print('RATE',val,flush=True)
        assert val['host_fps']>=15 and val['display_fps']>=15 and val['crc_errors']==0
        assert len(checks)>40 and val['max_gap']<.7
        if record:
            video=self.out/'live.webm'
            out=cv2.VideoWriter(str(video),cv2.VideoWriter_fourcc(*'VP80'),20.,(640,480))
            assert out.isOpened()
            for frame in samples:
                out.write(cv2.cvtColor(np.frombuffer(frame,np.uint8).reshape(480,640,3),cv2.COLOR_RGB2BGR))
            out.release()
            cap=cv2.VideoCapture(str(video))
            count=0
            while cap.read()[0]:count+=1
            cap.release()
            assert count==len(samples)==140
    def sources(self):
        w=self.w
        s=w.source
        with tempfile.TemporaryDirectory(prefix='qa_',dir=self.folder) as d:
            still=Path(d)/'相机输入.png'
            image=np.zeros((512,740,3),np.uint8)
            image[:]=(45,91,146)
            cv2.imencode('.png',image)[1].tofile(str(still))
            s.select(1,still)
            self.live(1)
            f=self.mark('image')
            assert f.words[24]!=f.words[25]
            a=np.frombuffer(f.rgb,np.uint8).reshape(480,640,3)
            assert np.all(np.diff(a[197,313].astype(int))<0)
            clip=Path(d)/'本地视频.avi'
            out=cv2.VideoWriter(str(clip),cv2.VideoWriter_fourcc(*'MJPG'),20.,(740,512))
            assert out.isOpened()
            for i in range(24):
                image[:]=(30+4*i,140-4*i,35+3*i)
                out.write(image)
            out.release()
            s.select(2,clip)
            self.live(2)
            seq=set()
            for _ in range(55):
                QTest.qWait(60)
                if w.shown:seq.add(w.shown.words[24])
            assert len(seq)>12 and s.count>40,(len(seq),s.count,s.error)
            self.data['video']=dict(sent=s.count,distinct=len(seq))
            self.mark('movie')
            s.select(4)
            self.wait(lambda:not w.shown,condition='raw-only')
            QTest.qWait(550)
            count=w.vm.preview.frames
            QTest.qWait(460)
            assert w.vm.preview.frames==count
            self.mark('osd',True)
            s.select(0)
            self.live()
        try:s.select(3)
        except ValueError:pass
        else:raise AssertionError('unexpected access to webcam')
    def shot_test(self):
        a=self.w.vm
        start=set((a.folder/'captures').glob('*lcd*.png'))
        f=self.w.shown
        QTest.keyClick(self.w,Qt.Key_F12)
        extra=set((a.folder/'captures').glob('*lcd*.png'))-start
        assert len(extra)==1 and Image.open(extra.pop()).tobytes()==f.rgb
        self.click(self.w.pause_button)
        self.wait(lambda:a.paused)
        QTest.qWait(500)
        count=a.preview.frames
        QTest.qWait(590)
        assert count==a.preview.frames
        self.click(self.w.pause_button)
        self.wait(lambda:not a.paused and a.preview.frames>count+5)
        self.live()
    def controls(self,short=False):
        w=self.w
        self.key('5')
        self.live()
        old=self.mark('manual')
        assert old.mode==5 and old.active==7
        if not short:
            self.key('r')
            self.live(0,3)
            for i in range(4):self.key('d',550)
            self.wait(lambda:w.shown and w.shown.words[30]>>8==5,condition='ISO 100')
            self.mark('iso-page')
            self.key('e')
            self.live()
            assert w.shown.exposure[2]==100
            QTest.qWait(900)
            self.mark('fixed')
        before=w.shown
        for _ in range(1 if short else 3):
            self.click(w.wheels[0].buttons[1])
            QTest.qWait(440)
        self.wait(lambda:w.shown and w.shown.exposure[0]>before.exposure[0],condition='aperture')
        QTest.qWait(1200)
        after=self.mark('iris')
        if not short:
            def y(f):return np.frombuffer(f.rgb,np.uint8).reshape(480,640,3)[120:314,80:350].mean()
            assert y(after)<.84*y(before)
            self.data['exposure']=dict(before=before.exposure,after=after.exposure,
                          mean_before=round(y(before),2),mean_after=round(y(after),2))
            # Compare only the Sony AP M.M. pixels, excluding all CP text.
            def mm(name):
                with Image.open(self.out/(name+'-raw.png')) as im:
                    return hashlib.sha256(im.crop((300,440,405,477)).tobytes()).hexdigest()[:16]
            self.data['mm']=[mm('fixed'),mm('iris')]
            assert self.data['mm']==['155f7e6cacbd8bb5','14e4898562e61ddc'],self.data['mm']
        self.click(w.wheels[1].buttons[0])
        self.wait(lambda:w.shown and w.shown.exposure[1]<before.exposure[1],condition='shutter')
        QTest.qWait(1400)
        self.mark('shutter',True)
        self.key('f')
        self.live(0,2)
        self.wait(lambda:w.shown and w.shown.words[25]==w.native_crc and not w.shown.active,
                  condition='Fn native display list')
        assert not self.mark('fn').active
        self.key('m')
        self.live()
        self.key('m')
        self.wait(lambda:w.vm.screen.startswith('scr7001') and not w.shown,condition='OSD menu')
        self.mark('menu')
        self.shutter()
        self.mark('back')
        for key,title,typ in [('v','video',2),('q','sq',3),('i','still',1)]:
            self.key(key,1680)
            self.live()
            assert self.mark(title).words[14]==typ
    def proof(self,a,*,idle=False):
        p=a.folder
        content=(p/'gpe.log').read_text('utf8',errors='replace')
        guest=(p/'guest.log').read_text('utf8',errors='replace')
        info=json.loads((p/'guest.json').read_bytes())
        def stats(tag):
            row,=re.findall('^'+tag+' (.*)$',content,re.M)
            return {k:int(v)for k,v in re.findall(r'(\w+)=(\d+)',row)}
        im,link=stats('IM_SUM'),stats('LINK_SUM')
        mp=stats('IM_DISPLAY')
        ap=(p/'dial.log').read_text('ascii')
        reads=Counter(re.findall(r'^AP_NOTIFY op=([0-9a-f]+)',ap,re.M))
        assert sum(reads.values())==im['sent'] and mp['packets']>0
        if im['sent']<=100:
            issued=Counter(re.findall(r'^IM_SEND .* op=([0-9a-f]+) ',content,re.M))
            assert issued==reads,(issued,reads)
        assert a.committed and not a.save_error and not a.power_warning and a.proc.returncode==0
        assert not info['panic'] and not info['observations']['exception'] and info['ramfs']==a.firmware.sha
        assert ('R5_UPM_OFF factor=7 type=1c next=21 rc=0' in guest)==(not idle)
        assert '-> scr0039_shutdown' in guest
        assert 'R5_BODY_SYNC rc=0' in guest and link['negative']==link['stopped']==im['fail']==0
        assert im['ack']==im['sent']==im['ap_read']>=5 and im['pending']==im['drops']==0
        assert info['kernel']==a.firmware.record()['kernel']
        body=hashlib.sha256(decode((directory(a.instance)/'body.bin').read_bytes())).hexdigest()
        assert body==(p/'committed').read_text('ascii')
        item=dict(id=a.name,fw=a.firmware.key,sha=a.firmware.sha,instance=a.instance,body=body,mp=mp,ap=reads,
                  link=link,cp=im,host=a.preview.frames,bad=a.preview.bad,preview=json.loads((p/'preview.json').read_bytes()))
        print('POWER',a.name,im,flush=True)
        self.data['sessions'].append(item)
        self.write()
    def off(self):
        a=self.w.vm
        self.click(self.w.restart)
        self.wait(lambda:not a.running and self.w.powered_down,65,'power off')
        self.proof(a)
    def switch(self,boot):
        a=self.w.vm
        def select():
            dialog=Q.QApplication.activeModalWidget()
            assert isinstance(dialog,Chooser)
            idx=next(i for i,b in enumerate(dialog.items) if b.key==boot.key)
            dialog.list.setCurrentRow(idx)
            self.click(dialog.go)
        C.QTimer.singleShot(340,select)
        self.click(self.w.select_fw)
        self.wait(lambda:self.w.vm is not a,65,'profile switch')
        assert self.w.vm.firmware==boot
        self.proof(a)
    def run(self,quick=False,cross=False):
        w=self.w
        try:
            self.guide()
            if self.fw.key=='stock' and not quick:self.long()
            self.shutter()
            self.live()
            QTest.qWait(2300)
            self.mark('live',True)
            self.measure(5 if quick else 94 if '--accept' in sys.argv else 12,not quick)
            if not quick:
                assert w.shown.auto_label
                QTest.keyPress(w,Qt.Key_H)
                self.wait(lambda:w.shown and not w.shown.auto_label,condition='AP half-press ISO')
                QTest.qWait(460)
                self.mark('half')
                QTest.keyRelease(w,Qt.Key_H)
                self.wait(lambda:w.shown and w.shown.auto_label,condition='AP ISO AUTO restored')
            self.controls(quick)
            if not quick:
                self.shot_test()
                self.sources()
                self.live()
                w.resize(998,602)
                QTest.qWait(700)
                self.mark('compact',True)
                w.resize(1210,728)
            end=w.shown.exposure
            if cross:
                self.switch(choose('ha483fix'))
                self.guide()
                self.shutter()
                self.live()
                self.mark('alternate',True)
                assert w.vm.power_save==4 and w.vm.instance!=self.body(self.fw)
                self.switch(self.fw)
            else:
                self.off()
                self.click(w.restart)
            self.wait(lambda:w.vm.ready,130,'cold boot')
            self.live()
            assert w.vm.screen=='scr0132_0001' and w.vm.pressed==0
            if not quick:assert w.vm.power_save==0
            self.key('5')
            self.live()
            QTest.qWait(1200)
            assert self.mark('reloaded').exposure==end
            self.off()
            self.data['pass']=True
            self.write()
            print('PASS',self.out,flush=True)
        finally:
            if w.vm and w.vm.running:
                print('cleanup',w.vm.name,w.vm.screen,w.vm.code,w.message,flush=True)
                w.vm.stop()
                w.vm.proc.wait(35)
            w.close()
if __name__=='__main__':
    app=application()
    t=Trial(sys.argv[1] if len(sys.argv)>1 else 'stock',' '.join(sys.argv[2:]))
    t.run('--quick' in sys.argv,'--switch' in sys.argv)

