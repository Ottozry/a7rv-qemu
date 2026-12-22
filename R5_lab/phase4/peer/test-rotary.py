"""All 3 x 5 positions, in one cold boot through the Windows Qt controller.
No writes to hardware. --v5 also tests virtual shutter contacts and touch.
"""
import time, json, hashlib, sys
from viewer import application,Console,Qt
from camera import BOOT,ROTARY,STANDBY,SYSTEMS,photo_target,test_profile
from PyQt5.QtTest import QTest

def check(c,why):
    if not c:raise AssertionError(why)
def marker(raw):
    # Ignore blinking NO CARD at the very top. Include mode and medium.
    return b''.join(raw[y*1280:y*1280+190]for y in range(36,121))

def exercise():
    q=application()
    version5='--v5' in sys.argv
    if version5:
        from viewer5 import BodyWindow
        import secrets
        w=BodyWindow('modes_'+secrets.token_hex(4))
    else:w=Console(test_profile(sys.argv,'dial'))
    w.setAttribute(Qt.WA_DontShowOnScreen,True)
    w.show()
    w.launch()
    a=w.vm
    d=a.folder/'detents'
    d.mkdir()
    print('session',a.name,flush=True)
    notes=[]
    def wait(test,t=9):
        end=time.monotonic()+t
        while time.monotonic()<end:
            QTest.qWait(55)
            if a.fault or not a.running or a.shutting:raise RuntimeError((a.status,a.fault,a.screen))
            if test():return
        raise TimeoutError((a.screen,a.code,a.pressed,a.detents))
    def stroke(c,by_mouse):
        previous=a.pressed
        if by_mouse:
            b=(w.dial_caps if c in ROTARY else w.keycaps)[c]
            check(b.isEnabled() and b.isVisible(),c)
            QTest.mouseClick(b,Qt.LeftButton)
        else:
            k=Qt.Key_F1+'ivq'.index(c) if c in 'ivq' else Qt.Key_1+'12435'.index(c) if c in '12435' else Qt.Key_Escape
            QTest.keyClick(w,k)
        wait(lambda:a.pressed==previous+1)
        if c in ROTARY:wait(lambda:c in a.detents)
    def save(label):
        raw=a.frame
        with (d/(label+'.raw')).open('xb') as f:f.write(raw)
        note=dict(label=label,presses=a.pressed,code=a.code,position=''.join(a.detents),
                 seconds=round(time.monotonic()-a.started,3),sha256=hashlib.sha256(raw).hexdigest(),
                 marker=hashlib.sha256(marker(raw)).hexdigest())
        notes.append(note)
        (d/'progress.json').write_text(json.dumps(notes,indent=2)+'\n')
        print(label,a.detents,a.pressed,a.code,flush=True)
    def rotary(c=None):
        if c:
            old=marker(a.frame)
            stroke(c,len(notes)%2==1)
            wait(lambda:marker(a.frame)!=old)
        QTest.qWait(1700)
        wait(lambda:a.ready and not a.paused)
        save(''.join(a.detents))
    def inspect_menu():
        stroke('m',True)
        wait(lambda:a.screen.startswith('scr7001_'))
        QTest.qWait(1750)
        save('home-'+a.detents[0])
        check(w.grab().save(str(d/('window-'+a.detents[0]+'.png'))),'window')
        stroke('m',False)
        wait(lambda:a.screen=='scr0132_0001')
        QTest.qWait(935)
    try:
        QTest.qWait(250)
        check(not any(b.isEnabled()for b in w.dial_caps.values()),'no startup switch')
        QTest.mouseClick(w.guide_buttons['zh'],Qt.LeftButton)
        wait(lambda:a.code==BOOT,105)
        wait(lambda:w.guide is None and a.screen=='scr7001_1003',35)
        check(a.pressed==(17 if version5 else 11) and a.dial_ready and a.detents==['i','1'],'initial')
        QTest.qWait(240)
        check(w.grab().save(str(d/'window-i.png')),'windows home')
        stroke('m',False)
        wait(lambda:a.screen=='scr0132_0001')
        rotary()
        for c in '2435':rotary(c)
        rotary('v')
        inspect_menu()
        for c in '3421':rotary(c)
        rotary('q')
        inspect_menu()
        for c in '2435':rotary(c)
        check(len({x['position'] for x in notes})==15,'selector coverage')
        check(len({x['marker'] for x in notes if len(x['label'])==2})==15,'distinct mode icons')
        stroke('i',False)
        QTest.qWait(1800)
        stroke('1',True)
        wait(lambda:a.code in (STANDBY[2:] if a.profile in ('full',)+SYSTEMS else STANDBY[:2]))
        save('auto-again')
        stroke('m',False)
        wait(lambda:a.screen=='scr7001_1003')
        QTest.qWait(2500)
        for c in 'ldr':
            stroke(c,True)
            QTest.qWait(685)
        wait(lambda:a.code==photo_target(a.profile,'zh'))
        save('photo-menu')
        check(w.grab().save(str(d/'window-photo.png')),'native Qt')
        if version5:
            from touch_panel import lcd_rect
            from PyQt5.QtCore import QPoint
            from pageid import classify
            box=lcd_rect(w.display)
            p=box.topLeft()+QPoint(24*box.width()//640,403*box.height()//480)
            QTest.mouseClick(w.display,Qt.LeftButton,pos=p)
            wait(lambda:classify(a.frame)[0]==43)
            save('tap-settings')
            QTest.keyPress(w,Qt.Key_H)
            wait(lambda:a.screen=='scr0132_0001')
            QTest.keyRelease(w,Qt.Key_H)
            QTest.qWait(850)
            stroke('5',True)
            QTest.qWait(1200)
            QTest.keyPress(w,Qt.Key_H)
            QTest.qWait(480)
            QTest.keyClick(w,Qt.Key_S)
            QTest.qWait(650)
            QTest.keyPress(w,Qt.Key_J)
            QTest.qWait(720)
            save('shutter')
            assert w.grab().save(str(d/'shutter.png'))
            QTest.keyRelease(w,Qt.Key_J)
            QTest.qWait(390)
            QTest.keyRelease(w,Qt.Key_H)
            QTest.qWait(940)
            for i in range(4):
                for b in w.wheels[i].buttons:
                    QTest.mouseClick(b,Qt.LeftButton)
                    QTest.qWait(320)
            wait(lambda:'R5_ROTARY id=3 step=1' in (a.folder/'guest.log').read_text('utf8',errors='ignore'))
            check(w.last_depth==0,'release')
    finally:
        w.close()
        deadline=time.monotonic()+32
        while w.isVisible() and time.monotonic()<deadline:QTest.qWait(80)
        if a.running:a.stop()
    check(not a.running and a.proc.returncode==0,'clean exit')
    if version5:check(a.committed and not a.save_error,'saved on close')
    j=json.loads((a.folder/'guest.json').read_bytes())
    check(j['observations']['menu_interaction_verified'] and not j['observations']['exception'],'guest records')
    print('PASS all dial combinations, video & S&Q menus, return to photo',flush=True)
if __name__=='__main__':exercise()
