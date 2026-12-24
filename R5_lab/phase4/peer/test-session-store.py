"""No QEMU or real camera. Test deletion only inside private temporary directories."""
import os, tempfile, unittest, json
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
import session_store as s

class StoreTest(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root=Path(t.name).resolve()
        p=patch.multiple(s,ROOT=root/'sessions',SHOTS=root/'screenshots',POLICY=root/'prefs/mode')
        p.start()
        self.addCleanup(p.stop)
        s.ROOT.mkdir()
    def guest(self,i):
        d=s.ROOT/('r5_261222_%06d_bcdefa'%i)
        d.mkdir()
        (d/'stop').touch()
        (d/'guest.json').write_text(json.dumps(dict(exit_code=0,stop_requested=True,panic=False,observations={'exception':False})))
        (d/'guest.log').write_bytes(b'x'*500)
        (d/'frames').mkdir()
        (d/'frames/panel.r5').write_bytes(b'raw')
        return SimpleNamespace(folder=d,fault='',save_error='',power_warning='',stopping=True,
                               running=False,proc=SimpleNamespace(returncode=0))
    def test_five(self):
        for i in range(7):s.finish(self.guest(i),'normal')
        self.assertEqual(len(list(s.ROOT.iterdir())),5)
        self.assertEqual(sorted(p.name[10:16] for p in s.ROOT.iterdir()),['%06d'%i for i in range(2,7)])
        self.assertFalse(list(s.ROOT.rglob('guest.log')))
        self.assertFalse(list(s.ROOT.rglob('*.r5')))
    def test_cp_logs(self):
        for mode,i in [('normal',1),('debug',2),('archive',3)]:
            vm=self.guest(i)
            for name in ('cp.jsonl','wake-body','cp-boot.json','cp-graphics.json'):
                (vm.folder/name).write_text('{}')
            s.finish(vm,mode)
            for name in ('cp.jsonl','wake-body'):
                self.assertEqual((vm.folder/name).exists(),mode!='normal')
            for name in ('cp-boot.json','cp-graphics.json'):
                self.assertTrue((vm.folder/name).exists())
        bad=self.guest(4)
        (bad.folder/'cp-fault.log').write_text('fault')
        s.finish(bad,'normal')
        self.assertIsNone(s.status(bad.folder))
        self.assertTrue((bad.folder/'guest.log').exists())
    def test_debug_cap(self):
        x=self.guest(1)
        y=self.guest(2)
        with patch.object(s,'LIMIT',900):
            s.finish(x,'debug')
            s.finish(y,'debug')
        self.assertFalse(x.folder.exists())
        self.assertTrue((y.folder/'guest.log').exists())
    def test_protection(self):
        a=[self.guest(i) for i in range(9)]
        a[0].running=True
        a[1].fault='fault'
        a[2].power_warning='warning'
        (a[3].folder/'instance').write_text('main')
        (a[4].folder/'shot.png').touch()
        (a[5].folder/'guest.json').write_text('invalid')
        (a[6].folder/'save-failed').touch()
        for vm in a[:7]:s.finish(vm,'normal')
        s.finish(a[7],'archive')
        self.assertEqual(s.plan(True)[0],[])
        for vm in a:self.assertTrue((vm.folder/'guest.log').exists())
    def test_recheck(self):
        a=self.guest(1)
        s.finish(a,'debug')
        actions,_=s.plan(True)
        (a.folder/'captures').mkdir()
        self.assertEqual(s.apply(actions),(0,1))
        self.assertRaises(ValueError,s.remove_files,a.folder,{'../body.bin'})
    def test_window(self):
        os.environ['QT_QPA_PLATFORM']='offscreen'
        from viewer5 import BodyWindow,application,Q,C
        from viewer import Console
        from camera import Camera,FRAME
        app=application()
        for w in [Console('dualboard'), BodyWindow()]:
            w.desktop_logs()
            w.show()
            app.processEvents()
            self.assertTrue(w.storage.isVisible())
            self.assertLessEqual(w.minimumSizeHint().width(),w.minimumWidth()+10)
            def select():
                box=app.activeModalWidget()
                for b in box.findChildren(Q.QRadioButton):
                    if b.text().startswith('调试'):b.click()
                for b in box.findChildren(Q.QPushButton):
                    if b.text()=='保存模式':b.click()
            C.QTimer.singleShot(50,select)
            w.storage.click()
            self.assertEqual(s.mode(),'debug')
            vm=Camera('v5',instance='test')
            vm.folder=s.ROOT/vm.name
            vm.frame=b'\xff'*FRAME
            vm.code='abc'
            vm.proc=SimpleNamespace(poll=lambda:None)
            w.vm=vm
            w.capture()
            self.assertTrue(list((s.SHOTS/vm.name).glob('*.png')))
            w.vm=None
            w.close()
if __name__=='__main__':unittest.main()
