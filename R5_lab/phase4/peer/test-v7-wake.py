"""Exercise two real shutdown timeouts in stock AppFw and Qt power recovery."""
import runpy,sys,time,json,struct
from pathlib import Path
if '--v7' not in sys.argv:sys.argv.append('--v7')
d=runpy.run_path(str(Path(__file__).with_name('test-v6.py')))
Trial,QTest,application,Qt=[d[k] for k in ('Trial','QTest','application','Qt')]

class Wake(Trial):
    def layers(self):
        """Toggle the actual Qt command and compare the composited LCD."""
        Q,C,np=d['Q'],d['C'],d['np']
        w=self.w
        def toggle(mask):
            def select():
                menu=Q.QApplication.activePopupWidget()
                if menu:
                    for item in menu.actions():
                        if item.text()==w.exposure_label:
                            QTest.mouseClick(menu,Qt.LeftButton,pos=menu.actionGeometry(item).center())
                            return
                    menu.close()
            C.QTimer.singleShot(120,select)
            C.QTimer.singleShot(1500,lambda:Q.QApplication.activePopupWidget() and Q.QApplication.activePopupWidget().close())
            self.click(w.feed)
            self.wait(lambda:w.shown and w.shown.active==mask,4,'exposure visibility')
            assert w.number_layer==bool(mask)
        def bars(f):
            rgb=np.frombuffer(f.rgb,np.uint8).reshape(480,640,3)
            return [rgb[442:473,a:b] for a,b in [(54,185),(195,286),(418,590),(300,405)]]
        first=self.mark('cp-visible',True)
        assert first.active==7
        toggle(0)
        hidden=self.mark('cp-hidden',True)
        toggle(7)
        again=self.mark('cp-back',True)
        assert first.exposure==hidden.exposure==again.exposure
        diff=[int(np.any(x!=y,axis=-1).sum()) for x,y in zip(bars(first),bars(hidden))]
        assert min(diff[:3])>300 and diff[-1]==0,diff
        assert all(np.array_equal(x,y) for x,y in zip(bars(first),bars(again)))
        self.data['visibility']=dict(tv_av_iso_mm=diff,restored=True)
        self.write()
        print('LAYERS',diff,flush=True)
    def quick(self):
        w=self.w
        a=w.vm
        self.click(w.quick)
        assert w.quick.isChecked()
        self.wait(lambda:a.allow_pause,3,'arm idle guard')
        t0=time.monotonic()
        self.wait(lambda:w.light_sleep(),48,'automatic same-session standby')
        tm=round(time.monotonic()-t0,2)
        assert 33<tm<46 and a.ready and not a.shutting and not w.sleeping
        if w.shown is None:
            latest=a.preview.latest
            print('STANDBY',a.preview.flags,w.native_crc,latest and latest.words,w.source.epoch,flush=True)
            self.wait(lambda:w.shown,1,'full paused LCD')
        self.mark('light',True)
        n=w.shown.n
        controls=(a.folder/'controls.bin').stat().st_size
        QTest.qWait(2300)
        assert w.shown.n==n and w.vm is a
        t0=time.monotonic()
        QTest.keyPress(w,Qt.Key_H)
        try:self.wait(lambda:not a.paused and w.shown and w.shown.n>n,4,'light wake')
        finally:QTest.keyRelease(w,Qt.Key_H)
        back=round(time.monotonic()-t0,3)
        self.live()
        assert w.vm is a and w.last_depth==0 and w.shown.mode==5
        assert (a.folder/'controls.bin').stat().st_size==controls
        self.data['quick']=dict(session=a.name,idle=tm,resume=back,before=n,after=w.shown.n)
        print('FAST',self.data['quick'],flush=True)
        QTest.qWait(800)
        self.click(w.quick)
        assert not w.quick.isChecked()
        self.wait(lambda:not a.allow_pause,3,'allow native idle')
        self.mark('quick-back',True)
    def resume(self,via):
        w=self.w
        old=w.vm
        assert old.power_save==4 and not old.allow_pause and not old.paused
        before=w.shown.exposure
        start=time.monotonic()
        self.wait(lambda:w.sleeping,100,'native idle power off')
        secs=round(time.monotonic()-start,2)
        assert old.shutting and old.armed and old.off_at and old.shutdown_from=='scr0132_0001'
        assert w.restart.isEnabled()
        print('SLEEP',old.name,secs,old.screen,w.note.text(),flush=True)
        if via=='H':
            assert old.running
            QTest.keyClick(w,Qt.Key_H)
            QTest.keyClick(w,Qt.Key_H)  # coalesced while saving
        else:
            self.wait(lambda:not old.running and w.powered_down,64,'deep sleep')
            assert w.grab().save(str(self.out/'asleep-window.png'))
            assert w.sleeping and not w.wake_pending
            if via=='lcd':QTest.mouseClick(w.display,Qt.LeftButton)
            else:self.click(w.restart)
        trigger=time.monotonic()
        self.wait(lambda:w.vm is not old,64,'wake request')
        self.proof(old,idle=True)
        assert old.commit_digest==self.data['sessions'][-1]['body']
        assert all(op not in (4,) for op,*_ in struct.iter_unpack('<4i',(old.folder/'controls.bin').read_bytes()))
        self.wait(lambda:w.vm.ready,128,'cold resume')
        a=w.vm
        assert a.instance==old.instance and a.firmware==old.firmware and a is not old
        self.wait(lambda:w.shown and w.shown.mode==5 and w.shown.exposure==before,16,'restored optics')
        self.live()
        duration=round(time.monotonic()-trigger,2)
        assert w.last_depth==0 and not w.pressed and not a.paused and not w.sleeping
        text=(a.folder/'power.tsv').read_text()
        assert ('loaded '+self.data['sessions'][-1]['body']) in text and 'wake body verified' in text
        assert not (a.folder/'controls.bin').stat().st_size
        assert a.screen=='scr0132_0001'
        frames=w.delivered
        QTest.qWait(1250)
        assert w.delivered>frames+4
        self.mark('after-'+via,True)
        ev=dict(before=old.name,after=a.name,trigger=via,wait=secs,seconds=duration,exposure=before,
                dial=a.detents,frames=w.delivered-frames,body=old.instance)
        self.data.setdefault('resumes',[]).append(ev)
        print('WAKE',ev,flush=True)
        self.key('m')
        self.wait(lambda:a.screen.startswith('scr7001') and not w.shown,condition='live menu after sleep')
        self.mark('menu-'+via)
        self.shutter()
    def run(self):
        w=self.w
        try:
            self.guide()
            self.live()
            self.click(w.pause_button)
            self.wait(lambda:w.vm.paused,6,'manual pause')
            old=w.vm
            QTest.keyClick(w,Qt.Key_Space)
            self.wait(lambda:not w.vm.paused,6,'manual resume')
            assert w.vm is old
            self.controls()
            self.live()
            self.key('5')
            QTest.qWait(800)
            self.mark('before-sleep',True)
            if '--layers' in sys.argv:self.layers()
            if '--fast' in sys.argv:self.quick()
            self.resume('H')
            self.resume('lcd')
            self.off()
            old=w.vm
            QTest.keyClick(w,Qt.Key_H)
            QTest.qWait(1200)
            assert w.vm is old and not old.running and not w.sleeping
            self.data['pass']=True
            self.write()
            print('PASS',self.out,flush=True)
        finally:
            if w.vm.running:
                print('cleanup',w.vm.name,w.vm.screen,w.note.text(),flush=True)
                w.vm.stop()
                w.vm.proc.wait(35)
            w.close()
if __name__=='__main__':
    app=application()
    Wake('stock','sleep',seed='qa_414532e4').run()
