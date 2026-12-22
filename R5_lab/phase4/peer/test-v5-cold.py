"""Native Qt end-to-end cold-boot acceptance. Uses a new isolated body."""
from pathlib import Path
import json, re, secrets, time, hashlib
from viewer5 import BodyWindow,application,Qt
from camera import BOOT,HOME_CODES,PHOTO_FULL
from body_store import decode,directory
from PyQt5.QtTest import QTest

def run():
    app=application()
    instance='qa_'+secrets.token_hex(4)
    win=BodyWindow(instance)
    win.setAttribute(Qt.WA_DontShowOnScreen,True)
    win.show()
    root=directory(instance)
    result={'instance':instance,'steps':[],'boots':[],'platform':app.platformName(),'pass':False}
    def wait(predicate,timeout=14):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            QTest.qWait(53)
            a=win.vm
            if a.fault or a.save_error:raise RuntimeError((a.name,a.fault,a.save_error))
            if predicate():return
        raise TimeoutError((a.name,a.screen,a.code,a.pressed,win.note.text()))
    def click(b):
        assert b.isVisible() and b.isEnabled(),b.text()
        QTest.mouseClick(b,Qt.LeftButton)
    def mark(label,shot=False):
        a=win.vm
        item=dict(label=label,session=a.name,screen=a.screen,frame=a.code,pressed=a.pressed,
                  capture=a.save().name)
        if shot:
            assert win.grab().save(str(a.folder/(label+'.png')))
        result['steps'].append(item)
        print(label,a.name,a.screen,a.code,flush=True)
        write()
    def write():
        (root/'acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    def key(ch):
        a=win.vm
        before=a.pressed
        click(win.keycaps[ch])
        wait(lambda:a.pressed>before)
        QTest.qWait(950)
    def photo_page():
        from pageid import classify
        key('l')
        wait(lambda:win.vm.screen=='scr7001_1002')
        key('d')
        wait(lambda:classify(win.vm.frame)[0]==3)
        key('r')
        wait(lambda:win.vm.code==PHOTO_FULL['cn'])
    def off():
        a=win.vm
        click(win.restart)
        wait(lambda:not a.running and win.powered_down,57)
        log=(a.folder/'guest.log').read_text('utf8',errors='replace')
        saved=decode((root/'body.bin').read_bytes())
        digest=hashlib.sha256(saved).hexdigest()
        proof=dict(session=a.name,shutdown='-> scr0039_shutdown' in log,
                   sync='R5_BODY_SYNC rc=0' in log,commit=a.committed,sha256=digest,
                   exit_code=a.proc.returncode,seq=int.from_bytes(saved[44:48],'little'),
                   power='R5_UPM_OFF factor=7 type=1c next=21 rc=0' in log)
        result['boots'].append(proof)
        print('OFF',proof,flush=True)
        write()
        assert all(proof[k] for k in ('power','shutdown','sync','commit'))
        assert a.proc.returncode==0 and digest==(a.folder/'committed').read_text()
        assert 'Entering exception monitor' not in log
        assert win.restart.isEnabled()
    def boot(label):
        a=win.vm
        print(label,a.name,flush=True)
        wait(lambda:a.ready,115)
        QTest.qWait(1500)
        mark(label)
    try:
        win.launch()
        boot('factory')
        assert win.vm.code==BOOT
        click(win.guide_buttons['cn'])
        wait(lambda:win.guide is None and win.vm.code in HOME_CODES['cn'],50)
        mark('cn-home',True)
        photo_page()
        mark('60M')
        for ch in 'dddddeue':key(ch)
        wait(lambda:win.vm.code=='fbec2ae9b730c29c' and win.vm.crop==0)
        mark('26M',True)
        click(win.pause_button)
        wait(lambda:win.vm.paused)
        click(win.pause_button)
        wait(lambda:not win.vm.paused)
        QTest.qWait(1350)
        off()
        for i in range(1,4):
            click(win.restart)
            boot('cold-%d'%i)
            a=win.vm
            log=(a.folder/'guest.log').read_text('utf8',errors='replace')
            assert a.pressed==0 and a.screen=='scr0132_0001' and not a.input.stat().st_size
            assert 'scr0039_boot -> rep_boot' in log and 'scr0099_0001' not in log
            assert 'R5_BODY_LOAD bytes=2372469' in log
            assert 'loaded '+result['boots'][-1]['sha256'] in (a.folder/'power.tsv').read_text()
            key('m')
            wait(lambda:a.code=='fbec2ae9b730c29c')
            mark('retained-%d'%i,i==1)
            off()
        assert win.restore.isVisible()
        win.launch(factory=True)
        boot('reset')
        assert win.vm.code==BOOT and not (root/'body.bin').exists()
        assert len(list(root.glob('before-reset-*.bin')))==1
        click(win.guide_buttons['cn'])
        wait(lambda:win.guide is None and win.vm.code in HOME_CODES['cn'],50)
        photo_page()
        wait(lambda:win.vm.code==PHOTO_FULL['cn'] and win.vm.crop==1)
        mark('reset-60M',True)
        off()
        result['pass']=True
        write()
        print('PASS',root,flush=True)
    finally:
        if win.vm.running:
            win.vm.stop()
            win.vm.proc.wait(24)
        win.close()

if __name__=='__main__':run()
