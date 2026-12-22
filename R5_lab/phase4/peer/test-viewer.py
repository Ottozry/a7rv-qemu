"""Exercise real Qt mouse and keyboard events with a live offline QEMU.
Runs without putting a window on the Windows desktop."""
import os,sys
if '--native' not in sys.argv:os.environ['QT_QPA_PLATFORM']='offscreen'
from viewer import Console,application,Qt,Guide
from PyQt5 import QtTest
from camera import BOOT,rgba,CLEAR,photo_target,test_profile,HOME_CODES
from pageid import classify
from PIL import Image
import json,time

def check(ok,why):
    if not ok:raise AssertionError(why)

def live(lang):
    app=application()
    win=Console(test_profile(sys.argv))
    if '--native' in sys.argv:
        check(app.platformName()=='windows','native Windows Qt')
        win.setAttribute(Qt.WA_DontShowOnScreen,True)
    win.show()
    win.launch()
    a=win.vm
    print(a.folder,flush=True)
    trace=[]
    def save(phase):
        print(phase,a.code,a.screen,a.pressed,flush=True)
        trace.append(dict(phase=phase,code=a.code,page=a.screen,elapsed=round(time.monotonic()-a.started,3)))
        check(win.grab().save(str(a.folder/('window-'+phase+'.png'))),'Qt screenshot')
    def wait(check,name,timeout=8):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            QtTest.QTest.qWait(60)
            if a.fault:raise RuntimeError(a.fault)
            if check():return
        raise TimeoutError((name,a.code,a.pressed,a.status,a.screen))
    def type_key(code):
        QtTest.QTest.keyClick(win,code)
    def click(w):
        check(w.isEnabled() and w.isVisible(),w.text())
        QtTest.QTest.mouseClick(w,Qt.LeftButton)
    try:
        if '--native' not in sys.argv:win.resize(1000,664)
        QtTest.QTest.qWait(250)
        save('loading')
        if '--manual-start' in sys.argv:
            wait(lambda:a.code==BOOT,'boot',120)
            save('choose')
        click(win.guide_buttons[lang])
        wait(lambda:a.code==BOOT,'boot',120)
        save('language')
        wait(lambda:a.screen.startswith('scr7001_1003') and not win.guide,'menu',35)
        QtTest.QTest.qWait(650)
        save('menu')
        code=photo_target(a.profile,lang)
        # A NO CARD blink changes pixels without moving the cursor.
        # Require the guest's actual submenu and page marker at each step.
        def arrived(k):
            if k=='l':return a.screen=='scr7001_1002' and a.code not in HOME_CODES[lang]
            if k=='d':
                # The English number glyphs differ from Sony's Chinese
                # font. Match its verified Shooting / Image Quality/Rec row.
                selected=(a.code=='cac978aa0e1f08a0' if lang=='en' else classify(a.frame)[0]==3)
                return a.screen=='scr7001_1002' and selected
            return a.screen=='scr7001_1003' and a.code==code
        for i,k in enumerate('ldr'):
            total=a.pressed
            previous=a.code
            if i%2:click(win.keycaps[k])
            else:type_key({'l':Qt.Key_Left,'d':Qt.Key_Down,'r':Qt.Key_Right}[k])
            wait(lambda:a.pressed>total and a.code!=previous and arrived(k),k)
            QtTest.QTest.qWait(600)
        wait(lambda:a.code==code,'shooting')
        save('shooting')
        win.resize(862,584)
        QtTest.QTest.qWait(220)
        save('compact')
        type_key(Qt.Key_F12)
        cap=next((a.folder/'captures').glob('*.png'))
        with Image.open(cap) as p:
            check(p.size==(640,480) and p.tobytes()==rgba(a.frame),'captured pixels')
        type_key(Qt.Key_Space)
        wait(lambda:a.paused,'pause')
        save('paused')
        click(win.pause_button)
        wait(lambda:not a.paused,'resume')
        click(win.keycaps['d'])
        wait(lambda:a.code!=code,'down')
        save('changed')
        type_key(Qt.Key_Up)
        wait(lambda:a.code==code and a.pressed==len(Guide(lang).steps)+5,'restored')
        save('back')
        check(not a.shutting and not a.fault,'healthy UI')
    finally:
        win.close()
        deadline=time.monotonic()+30
        while win.isVisible() and time.monotonic()<deadline:QtTest.QTest.qWait(100)
        app.processEvents()
        (a.folder/'qt-test.json').write_text(json.dumps(trace,indent=2)+'\n')
    check(not a.running and not win.isVisible(),'controlled close')
    j=json.loads((a.folder/'guest.json').read_bytes())
    check(j['stop_requested'] and not j['exit_code'] and not j['observations']['exception'],'VM exit')
    print('PASS Qt '+a.name,flush=True)
if __name__=='__main__':live(sys.argv[1] if len(sys.argv)>1 else 'zh')
