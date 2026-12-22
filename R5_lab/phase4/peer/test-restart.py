"""Use the Windows Qt platform in a hidden window. Two real guest launches."""
import time
import json
import sys
from viewer import application, Console, Qt, BOOT
from camera import photo_target, test_profile, HOME_CODES
from PyQt5.QtTest import QTest
from pathlib import Path
from pageid import classify

def check(c,why):
    if not c:raise RuntimeError(why)

def run():
    app=application()
    win=Console(test_profile(sys.argv))
    win.setAttribute(Qt.WA_DontShowOnScreen,True)
    win.show()
    win.launch()
    one=win.vm
    print('first',one.name,'platform',app.platformName(),'size',win.width(),win.height(),flush=True)
    def wait(test,sec=8):
        end=time.monotonic()+sec
        while time.monotonic()<end:
            QTest.qWait(53)
            if win.vm.fault:raise RuntimeError(win.vm.fault)
            if test():return
        raise TimeoutError((win.vm.name,win.vm.code,win.vm.pressed,win.vm.screen))
    def click(button):
        check(button.isVisible() and button.isEnabled(),button.text())
        QTest.mouseClick(button,Qt.LeftButton)
    def verify_closed(a):
        check(not a.running and a.proc.returncode==0,'closed '+a.name)
        j=json.loads((a.folder/'guest.json').read_bytes())
        check(j['stop_requested'] and not j['observations']['exception'],'termination')
    try:
        QTest.qWait(350)
        click(win.guide_buttons['en'])
        wait(lambda:win.cancel_button.isVisible())
        QTest.keyClick(win,Qt.Key_Escape)
        wait(lambda:one.code==BOOT,115)
        QTest.qWait(1400)
        check(not win.guide and not one.input.stat().st_size,'cancel before privacy confirmation')
        click(win.keycaps['d'])
        wait(lambda:one.pressed==1 and one.code=='7a8e2052177a1fc5')
        click(win.pause_button)
        wait(lambda:one.paused)
        click(win.restart)
        wait(lambda:win.vm!=one,32)
        verify_closed(one)
        two=win.vm
        print('second',two.name,'clean restart',flush=True)
        wait(lambda:two.code==BOOT,115)
        check(two.pressed==0 and not two.paused and two.folder!=one.folder,'fresh boot')
        click(win.guide_buttons['zh'])
        wait(lambda:win.guide is None and two.pressed==11,32)
        check(two.code in HOME_CODES['zh'],'home')
        for i,k in enumerate((Qt.Key_Left,Qt.Key_Down,Qt.Key_Right)):
            old=two.code
            QTest.keyClick(win,k)
            def focused():
                if two.pressed!=12+i or two.code==old:return False
                if i==2:return two.screen=='scr7001_1003' and two.code==photo_target(two.profile,'zh')
                if two.screen!='scr7001_1002' or two.code in HOME_CODES['zh']:return False
                return i==0 or classify(two.frame)[0]==3
            wait(focused)
            QTest.qWait(650)
        wait(lambda:two.code==photo_target(two.profile,'zh'))
        QTest.keyClick(win,Qt.Key_S,Qt.ControlModifier)
        check(len(list((two.folder/'captures').glob('*.png')))==1,'frame')
        shot=win.grab()
        check(shot.save(str(two.folder/'native-qt.png')),'desktop')
        print('screen',two.code,shot.width(),shot.height(),flush=True)
    finally:
        final=win.vm
        win.close()
        end=time.monotonic()+32
        while win.isVisible() and time.monotonic()<end:QTest.qWait(100)
        if final.running:final.stop()
        verify_closed(final)
    report=dict(first=one.name,second=two.name,platform=app.platformName(),cold_start_reset=True,
                auto_cancel=True,menu=two.code,keys=two.input.read_text())
    (two.folder/'restart.json').write_text(json.dumps(report,indent=2)+'\n')
    print('PASS native Qt cancel, cold restart, original menu, saving, close',flush=True)
if __name__=='__main__':run()
