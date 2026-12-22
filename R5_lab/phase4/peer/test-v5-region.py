"""Return a copy of a completed PAL test body to NTSC via the Windows UI."""
import json, sys, time, secrets, hashlib
from viewer5 import BodyWindow,application,Qt
from PyQt5.QtTest import QTest
from PyQt5.QtCore import QPoint
from touch_panel import lcd_rect
from body_store import decode,directory,commit

def main():
    source=sys.argv[1]
    if not source.startswith('prefs_'):raise ValueError('pass the test-v5-settings.py instance')
    base=directory(source)
    assert json.loads((base/'preferences.json').read_bytes())['pass']
    raw=decode((base/'body.bin').read_bytes())
    instance='region_'+secrets.token_hex(4)
    root=directory(instance)
    root.mkdir()
    commit(root/'body.bin',raw)
    app=application()
    win=BodyWindow(instance)
    win.setAttribute(Qt.WA_DontShowOnScreen,True)
    win.show()
    report=dict(instance=instance,source=source,initial=hashlib.sha256(raw).hexdigest(),steps=[],boots=[])
    def wait(test,t=12):
        end=time.monotonic()+t
        while time.monotonic()<end:
            QTest.qWait(53)
            if a.fault or a.save_error:raise RuntimeError((a.name,a.fault,a.save_error))
            if test():return
        raise TimeoutError((a.name,a.screen,a.code,win.note.text()))
    def click(b):
        assert b.isVisible() and b.isEnabled(),b.text()
        QTest.mouseClick(b,Qt.LeftButton)
    def key(k):
        before=a.pressed
        click(win.keycaps[k])
        wait(lambda:a.pressed>before)
        QTest.qWait(1120)
    def tap(x,y):
        b=lcd_rect(win.display)
        p=b.topLeft()+QPoint(x*b.width()//640,y*b.height()//480)
        QTest.mousePress(win.display,Qt.LeftButton,pos=p)
        QTest.qWait(140)
        QTest.mouseRelease(win.display,Qt.LeftButton,pos=p)
        QTest.qWait(1400)
    def shot(label):
        entry=dict(session=a.name,label=label,screen=a.screen,frame=a.code,png=a.save().name)
        print(entry,flush=True)
        report['steps'].append(entry)
        (root/'region.json').write_text(json.dumps(report,indent=2)+'\n')
    digest=report['initial']
    try:
        win.launch()
        for i in range(2):
            if i:click(win.restart)
            a=win.vm
            print(instance,a.name,flush=True)
            wait(lambda:a.ready,115)
            QTest.qWait(1350)
            assert a.pressed==0 and a.screen=='scr0132_0001'
            assert 'loaded '+digest in (a.folder/'power.tsv').read_text()
            key('m')
            if i==0:
                shot('return-start')
                wait(lambda:a.code=='146e398e31030cf7')
                tap(24,403)
                wait(lambda:a.screen=='scr7001_1002')
                tap(183,69)
                tap(320,175)
                wait(lambda:a.code=='942f72519fbebbaa')
                shot('return-pal')
                tap(324,299)
                shot('return-selected')
                QTest.qWait(9000)
                if not a.shutting:key('e')
                QTest.qWait(31000)
            else:
                key('e')
                shot('return-ntsc')
                wait(lambda:a.code=='19ddb0f746b5a848')
                key('e')
            click(win.restart)
            wait(lambda:not a.running and win.powered_down,115)
            log=(a.folder/'guest.log').read_text('utf8',errors='replace')
            assert '-> scr0039_shutdown' in log and 'R5_BODY_SYNC rc=0' in log
            assert a.committed and not a.power_warning
            digest=hashlib.sha256(decode((root/'body.bin').read_bytes())).hexdigest()
            assert (a.folder/'committed').read_text()==digest
            report['boots'].append(dict(session=a.name,digest=digest))
        report['pass']=True
        (root/'region.json').write_text(json.dumps(report,indent=2)+'\n')
        print('PASS',instance)
    finally:
        if win.vm.running:
            win.vm.stop()
            win.vm.proc.wait(24)
        win.close()

if __name__=='__main__':main()
