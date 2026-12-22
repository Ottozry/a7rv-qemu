"""Three real boots, Windows Qt, a private slot. The user's preferences are never used."""
import json
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from PyQt5.QtTest import QTest
from viewer import Console,application,Qt,BOOT
from camera import PHOTO_FULL,HOME_CODES,HERE,test_profile
from crop_slot import CropSlot
from stock import check

ON='65b06bbd951d003b'
def run():
    profile=test_profile(sys.argv,'body')
    app=application()
    check(app.platformName()=='windows','Qt backend')
    history=[]
    with TemporaryDirectory(dir=HERE/'sessions',prefix='test_') as temp:
        path=Path(temp)/'preference.json'
        def fresh():
            w=Console(profile,slot=CropSlot(path))
            w.setAttribute(Qt.WA_DontShowOnScreen,True)
            w.show()
            w.launch()
            return w
        w=fresh()
        def wait(condition,limit=9):
            end=time.monotonic()+limit
            while time.monotonic()<end:
                QTest.qWait(45)
                if w.vm.fault or w.slot_warning:
                    raise RuntimeError((w.vm.fault,w.slot_warning))
                if condition():return
            raise TimeoutError((w.vm.name,w.vm.code,w.vm.pressed,w.vm.crop,w.vm.screen))
        def click(b):
            check(b.isEnabled() and b.isVisible(),b.text())
            QTest.mouseClick(b,Qt.LeftButton)
        def save(label):
            a=w.vm
            (a.folder/(label+'.raw')).write_bytes(a.frame)
            check(w.grab().save(str(a.folder/(label+'.png'))),'capture')
            row=dict(session=a.name,stage=label,keys=a.input.read_text(),frame=a.code,
                     status=a.crop,saved=CropSlot(path).value,profile=a.profile,requested=a.requested_crop,
                     verified=a.recalled,seconds=round(time.monotonic()-a.started,3))
            history.append(row)
            (a.folder/'memory.json').write_text(json.dumps(history,indent=2)+'\n')
            print(label,a.name,a.profile,row['keys'],a.code,a.crop,row['saved'],flush=True)
        def send(seq):
            for k in seq:
                a=w.vm
                before,pressed=a.code,a.pressed
                QTest.keyClick(w,{'l':Qt.Key_Left,'d':Qt.Key_Down,'r':Qt.Key_Right,
                                  'e':Qt.Key_Return,'u':Qt.Key_Up}[k])
                wait(lambda:a.pressed==pressed+1 and a.code!=before)
                QTest.qWait(855)
        def boot(target):
            a=w.vm
            print('boot',a.name,a.profile,a.requested_crop,flush=True)
            w.navigate('cn')
            wait(lambda:a.code==BOOT,102)
            wait(lambda:w.guide is None and a.code in HOME_CODES['cn'],34)
            check(a.pressed==12 and a.record_closed,'initial menu')
            send('ldr')
            wait(lambda:a.code==target)
        def closed(a):
            check(a.proc.returncode==0,a.name+' close')
            j=json.loads((a.folder/'guest.json').read_bytes())
            check(j['stop_requested'] and not j['panic'] and not j['observations']['exception'],a.name+' guest')
        def close():
            a=w.vm
            w.close()
            limit=time.monotonic()+37
            while w.isVisible() and time.monotonic()<limit:QTest.qWait(80)
            if a.running:a.stop()
            closed(a)
        try:
            boot(PHOTO_FULL['cn'])
            check(w.vm.crop==1 and not path.exists(),'fresh unchecked slot')
            save('factory')
            click(w.remember)
            wait(lambda:CropSlot(path).value==1)
            send('dddddeue')
            wait(lambda:w.vm.code=='fbec2ae9b730c29c' and w.vm.crop==0 and CropSlot(path).value==0)
            save('selected')
            old=w.vm
            click(w.restart)
            wait(lambda:w.vm is not old,35)
            closed(old)
            boot(ON)
            check(w.vm.recalled and w.vm.crop==0 and w.remember.isChecked(),'APS-C not recalled')
            save('restored')
            click(w.remember)
            wait(lambda:CropSlot(path).value is None)
            save('disabled')
            close()
            w=fresh()
            boot(PHOTO_FULL['cn'])
            check(w.vm.profile==profile and w.vm.crop==1 and not w.remember.isChecked(),'reset failed')
            save('reopened')
        finally:
            if w.isVisible():close()
    print('PASS 3 cold boots, original 60M, remembered 26M, reset 60M')
if __name__=='__main__':run()
