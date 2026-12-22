"""Windows Qt regression for virtual full-frame optics, using only visible controls.
Requires a running desktop session. Opens an independent hidden window, then closes it."""
from pathlib import Path
import json, hashlib, time, sys
from camera import BOOT, STANDBY, PHOTO_FULL, HOME_CODES, test_profile
from viewer import application, Console, Qt
from PyQt5.QtTest import QTest

def check(condition, why):
    if not condition:raise AssertionError(why)

def run():
    app=application()
    check(app.platformName()=='windows','native Qt')
    w=Console(test_profile(sys.argv,'full'))
    w.setAttribute(Qt.WA_DontShowOnScreen,True)
    w.show()
    w.launch()
    a=w.vm
    folder=a.folder/'area'
    folder.mkdir()
    rows=[]
    print('area',a.name,flush=True)
    def wait(test,label,limit=10):
        end=time.monotonic()+limit
        while time.monotonic()<end:
            QTest.qWait(50)
            if a.fault or not a.running or a.shutting:raise RuntimeError((a.fault,a.screen))
            if test():return
        raise TimeoutError((label,a.pressed,a.screen,a.code))
    def send(seq):
        for k in seq:
            previous=a.pressed
            old=a.code
            if previous%2:
                b=w.keycaps[k]
                check(b.isVisible() and b.isEnabled(),k)
                QTest.mouseClick(b,Qt.LeftButton)
            else:
                QTest.keyClick(w,dict(u=Qt.Key_Up,d=Qt.Key_Down,l=Qt.Key_Left,
                     r=Qt.Key_Right,m=Qt.Key_Escape,e=Qt.Key_Return)[k])
            wait(lambda:a.pressed==previous+1 and a.code!=old,'key '+k)
            QTest.qWait(845)
    def capture(number,*expected):
        wait(lambda:a.code in expected,'readback '+str(number))
        check(a.pressed==number,'input count')
        raw=a.frame
        sha=hashlib.sha256(raw).hexdigest()
        check(sha[:16] in expected,'scanout')
        with (folder/f'{number:02}.raw').open('xb') as f:f.write(raw)
        check(w.grab().save(str(folder/f'{number:02}.png')),'desktop capture')
        rows.append(dict(keys=number,screen=a.screen,sha256=sha,sec=round(time.monotonic()-a.started,3)))
        (folder/'progress.json').write_text(json.dumps(rows,indent=2)+'\n')
        print('capture',number,a.code,a.screen,flush=True)
    try:
        w.navigate('cn')
        wait(lambda:a.code==BOOT,'boot',120)
        wait(lambda:not w.guide and a.code in HOME_CODES['cn'],'menu',35)
        capture(12,*HOME_CODES['cn'][2:])
        send('ldr')
        capture(15,PHOTO_FULL['cn'])
        send('ddddd')
        capture(20,'b118a9745c81b000')
        send('eue')
        capture(23,'fbec2ae9b730c29c')
        send('uuuueddde')
        capture(32,'b858e4206a6b98f9')
        send('ue')
        capture(34,'637fc3660b7b95e0')
        send('emm')
        capture(37,'b41deafa7da31605')
        send('ddddedde')
        capture(45,'e9f918f0eb71e7bb')
        send('uuuueddde')
        capture(54,'b0b99560f7b112c5')
        send('e')
        capture(55,'c7202e861a43366f')
        send('mm')
        capture(57,*STANDBY[2:])
        send('mddddeue')
        capture(65,'b118a9745c81b000')
        send('uuuuu')
        capture(70,PHOTO_FULL['cn'])
        check((folder/'15.raw').read_bytes()==(folder/'70.raw').read_bytes(),'original page restored')
    finally:
        w.close()
        until=time.monotonic()+30
        while w.isVisible() and time.monotonic()<until:QTest.qWait(80)
        if a.running:a.stop()
    check(not a.running and not a.proc.returncode,'clean shutdown')
    j=json.loads((a.folder/'guest.json').read_bytes())
    check(j['observations']['menu_interaction_verified'] and not j['observations']['exception'],'guest')
    print('PASS',a.name,'native full 60M to APS-C 26M and back',flush=True)
if __name__=='__main__':run()
