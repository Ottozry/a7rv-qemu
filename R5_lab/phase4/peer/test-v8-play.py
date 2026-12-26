"""Offscreen Windows Qt + WSL stock playback on an existing *test* body.
Usage: python test-v8-play.py q8_5eeab473_... 2
"""
from pathlib import Path
import json,sys,os,time,zlib,re,traceback
os.environ['QT_QPA_PLATFORM']='offscreen'
os.environ['PATH']=sys.prefix+';'+str(Path(sys.prefix)/'Library/bin')+';'+os.environ['PATH']
from PyQt5.QtTest import QTest
from viewer8 import CameraWindow,application,choose,Qt,C,Q,Browser
from body_store import directory
from PIL import Image

def play(body,count,disp=False,shoot=False):
    fw=choose('stock')
    fw.check_body(body)
    assert body.startswith('q8_') and 1<=count<=3
    if shoot:assert body.startswith('q8_'+fw.sha[:8]+'_ret') and disp,'requires a dedicated return-to-capture body'
    assert (directory(body)/'slot1.r5sd').is_file()
    app=application()
    app.setQuitOnLastWindowClosed(False)
    w=CameraWindow(fw,body=lambda b:body)
    w.setAttribute(Qt.WA_DontShowOnScreen,True)
    w.resize(1210,728)
    w.show()
    w.storage.show()
    steps,errors=[],[]
    def error(t,v,tb):
        traceback.print_exception(t,v,tb)
        errors.append(str(v))
    sys.excepthook=error
    def wait(check,timeout,condition):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            QTest.qWait(30)
            a=w.vm
            if errors or a.fault or a.save_error:raise RuntimeError((errors,a.fault,a.save_error))
            if check():return
        raise TimeoutError((condition,a.name,a.screen,a.status,w.note.text()))
    def show(label):
        a=w.vm
        folder=a.folder
        f=w.shown
        assert f and not a.preview.bad and not a.preview.error
        assert zlib.crc32(f.rgb)==f.words[31] and zlib.crc32(a.frame)==f.words[25]
        (folder/'lcd').mkdir(exist_ok=True)
        Image.frombytes('RGB',(640,480),f.rgb).save(folder/'lcd'/(label+'.png'))
        assert w.grab().save(str(folder/(label+'-window.png')))
        steps.append(dict(label=label,screen=a.screen,frame=a.code,lcd=label+'.png',words=f.words,
            capture=a.save().name,fps=round(a.preview.fps,2),bad=a.preview.bad))
        (folder/'steps.json').write_text(json.dumps(steps,indent=2))
        print(a.name,label,a.screen,hex(f.words[24]),w.guide_title.text(),flush=True)
    def loaded(gate):
        return (w.shown and w.shown.words[15]==gate and
          zlib.crc32(w.vm.frame)==w.shown.words[25] and not w.vm.paused)
    def read():
        b=None
        try:
            b=Q.QApplication.activeModalWidget()
            assert isinstance(b,Browser),'card dialog was not active'
            for i,key in enumerate(b.keys):
                b.files.setCurrentRow(i)
                assert b.preview.pixmap() and not b.preview.pixmap().isNull(),key
            b.files.selectAll()
            assert b.save.isEnabled() and len(b.files.selectedItems())==len(b.keys),'selection'
            assert b.grab().save(str(w.vm.folder/'card-window.png'))
            print('browser',b.keys,flush=True)
        except Exception as exc:errors.append(str(exc) or 'browser')
        finally:
            if b:b.reject()
    def mixed():
        """Measure physical input to AP page and to a matching visible LCD."""
        a=w.vm
        report=[]
        path=a.folder/'disp-timing.json'
        def pixels():
            return loaded(4) and w.shown.at>start and w.shown.words[31]==zlib.crc32(w.shown.rgb)
        for step,key in enumerate('ulrurullrruuulru'):
            wait(lambda:loaded(4) and a.ready,6,'before '+key)
            old=a.screen
            prior=w.shown.words
            current=old[-1]
            wanted='scr7102_000'+{'1':'3','3':'2','2':'1'}[current] if key=='u' else old
            start=time.monotonic()
            QTest.keyClick(w,{'u':Qt.Key_Up,'l':Qt.Key_Left,'r':Qt.Key_Right}[key])
            el=None
            blank=0
            while time.monotonic()-start<10:
                QTest.qWait(20)
                dt=time.monotonic()-start
                if not w.shown:blank+=1
                if a.screen!=wanted:continue
                if el is None:el=round(dt,3)
                if not pixels():continue
                now=w.shown.words
                if now[25 if key=='u' else 24]==prior[25 if key=='u' else 24]:continue
                if now[31]==prior[31]:continue
                assert Image.frombytes('RGB',(640,480),w.shown.rgb).convert('L').getextrema()[1]>32
                break
            else:raise TimeoutError((step,key,old,a.screen,el,blank,a.name))
            report.append(dict(step=step,key=key,screen=a.screen,page=el if key=='u' else None,
                lcd=round(dt,3),blank_samples=blank,layer=now[25],photo=now[24],output=now[31]))
            path.write_text(json.dumps(report,indent=2))
            print('input',step,key,a.screen,el,round(dt,3),blank,flush=True)
            if key=='u' and step<7:show('cycle-'+str(step))
            QTest.qWait(max(260,round((.85-dt)*1000)))
        text=(a.folder/'gpe.log').read_text(errors='ignore')
        assert not any(t in text for t in ('SD8_DMM_FAILED','LINK_DECLINED','LINK_ERROR'))
        assert not re.search(r'SD8_(?:JPEG_DONE.*err|VDF.*status)=[1-9]',text)
    try:
        w.launch()
        print('boot',w.vm.name,flush=True)
        wait(lambda:w.vm.ready and w.vm.screen=='scr0132_0001' and loaded(1),140,'initial view')
        QTest.qWait(3400)
        show('live')
        QTest.mouseClick(w.keycaps['p'],Qt.LeftButton)
        wait(lambda:w.vm.screen.startswith('scr7102_') and loaded(4),20,'play')
        stress='--mixed' in sys.argv
        if stress:
            assert disp and count==3
            QTest.qWait(600)
            mixed()
        elif disp:
            QTest.qWait(1500)
            current=w.vm.screen[-1]
            assert current in '123'
            modes={'1':'321','3':'213','2':'132'}[current]
            for mode in modes:
                QTest.keyClick(w,Qt.Key_Up)
                wait(lambda:w.vm.screen=='scr7102_000'+mode and loaded(4),9,'DISP '+mode)
                QTest.qWait(1900)
                assert w.vm.screen=='scr7102_000'+mode
                show('disp-'+mode)
        for n in range(0 if stress else count,0,-1):
            QTest.qWait(1800)
            wait(lambda:loaded(4),6,'materialized')
            show('play-'+str(n))
            assert w.guide_title.text()=='原厂回放'
            if n>1:QTest.keyClick(w,Qt.Key_Left)
        QTest.keyClick(w,Qt.Key_P)
        wait(lambda:w.vm.screen=='scr0132_0001' and loaded(1),12,'return')
        QTest.qWait(3300)
        show('return')
        if disp:
            def enabled():
                state=re.findall(r'AP8 capture_inhibit=(\d+)',(w.vm.folder/'dial.log').read_text(errors='ignore'))
                return state and state[-1]=='0'
            wait(enabled,9,'AP still permission')
            QTest.keyPress(w,Qt.Key_H)
            QTest.qWait(600)
            show('halfpress')
            QTest.keyRelease(w,Qt.Key_H)
            QTest.qWait(500)
            txt=(w.vm.folder/'guest.log').read_text(errors='replace')
            assert 'S1 AP state=1' in txt and 'YC prefetch h=' in txt and 'YC cache transfer failed' not in txt
        if shoot:
            QTest.keyPress(w,Qt.Key_J)
            QTest.qWait(380)
            QTest.keyRelease(w,Qt.Key_J)
            wait(lambda:w.acked==1,65,'post-playback card write')
            assert not w.writing and '已写卡' in w.last_card,w.last_card
            assert 'DSC%05d'%(count+1) in w.last_card
            print('post-playback',w.last_card,flush=True)
            show('captured')
        QTest.mouseClick(w.restart,Qt.LeftButton)
        wait(lambda:not w.vm.running,135,'power off')
        assert w.vm.committed and not w.vm.power_warning and (w.vm.folder/'sd-synced').exists()
        wait(lambda:w.card.isEnabled() and w.powered_down,2,'reader ready')
        C.QTimer.singleShot(500,read)
        QTest.mouseClick(w.card,Qt.LeftButton)
        QTest.qWait(100)
        assert not errors and (w.vm.folder/'card-window.png').exists(),errors
        print('PASS',w.vm.name,flush=True)
    finally:
        if w.vm.running:
            w.reset()
            for _ in range(2400):
                if not w.vm.running:break
                QTest.qWait(50)
        w.close()

if __name__=='__main__':play(sys.argv[1],int(sys.argv[2]),'--disp' in sys.argv,'--shoot' in sys.argv)
