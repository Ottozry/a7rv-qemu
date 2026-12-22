"""Persistence tests with a disposable output folder, no WSL or physical media."""
import tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from body_store import commit,decode,directory,validate,HEADER
from stock import FW
from camera import Camera,Guide

class SettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=(FW/'tar/0110_backup/SYSIPSX-DSLR/GL/CX89200_UC2.bin').read_bytes()
    def test_guard(self):
        for name in ('','../body','../main','main\\x','/tmp','a'*25):
            with self.assertRaises(ValueError):directory(name)
        self.assertNotEqual(directory('main'),directory('qa'))
    def test_records(self):
        for pos in (4,11,29,0x71d04,0xef000+4,len(self.data)-1):
            damaged=bytearray(self.data)
            damaged[pos]^=2
            with self.assertRaises(ValueError):validate(damaged)
    def test_replace(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/'body.bin'
            commit(dest,self.data)
            self.assertEqual(decode(dest.read_bytes()),self.data)
            with self.assertRaises(ValueError):decode(b'?' + dest.read_bytes()[1:])
            with self.assertRaises(ValueError):decode(dest.read_bytes()[:-1])
            with self.assertRaises(ValueError):commit(dest,self.data[:-10])
            with patch('body_store.os.replace',side_effect=PermissionError):
                with self.assertRaises(PermissionError):commit(dest,self.data)
            self.assertEqual(decode(dest.read_bytes()),self.data)
            commit(dest,self.data)
            self.assertEqual(decode(dest.with_suffix('.prev').read_bytes()),self.data)
    def test_power_grace(self):
        for mode,timeout in (('scr7001_1003',9),('scr0203_0004',60),('scr0203_0006',60)):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as tmp,patch('camera.time.monotonic') as clock:
                a=Camera('v5',instance='dummy')
                a.proc=Mock()
                a.proc.poll.return_value=None
                a.folder=Path(tmp)
                a.screen=mode
                a.armed=True
                a.event=Mock()
                clock.return_value=100
                a.power_off()
                a.power_off()
                a.event.assert_called_once_with(4)
                clock.return_value=100+timeout-.1
                a.poll_shutdown()
                self.assertFalse(a.sync_at)
                clock.return_value=100+timeout
                a.poll_shutdown()
                a.event.assert_called_with(5,0)
                self.assertTrue(a.power_warning)
                self.assertFalse(a.stopping)
                (a.folder/'save-failed').touch()
                a.poll_shutdown()
                self.assertTrue(a.stopping and a.save_error and not a.committed)
    def test_power_commit(self):
        with tempfile.TemporaryDirectory() as tmp,patch('camera.time.monotonic') as clock:
            a=Camera('v5',instance='dummy')
            a.proc=Mock()
            a.proc.poll.return_value=None
            a.folder=Path(tmp)
            a.screen='scr0203_0006'
            a.armed=a.setup_done=True
            a.event=Mock()
            clock.return_value=100
            a.power_off()
            a.shutting=True
            clock.return_value=102
            a.poll_shutdown()
            a.event.assert_called_once_with(4)
            clock.return_value=103
            a.poll_shutdown()
            a.event.assert_called_with(5,1)
            self.assertFalse(a.stopping or a.power_warning)
            (a.folder/'committed').touch()
            a.poll_shutdown()
            self.assertTrue(a.stopping and a.committed)
    def test_guest_wizard(self):
        a=Camera('v5',instance='dummy')
        a.read_lines=lambda key:['open screen: scr0103_0009 -> rep_boot'] if key=='guest.log' else []
        a.read_signals()
        self.assertFalse(a.setup_done)
        a.read_lines=lambda key:['open screen: scr0103_0015_mdy_dmy -> scr0103_0022'] if key=='guest.log' else []
        a.read_signals()
        self.assertFalse(a.setup_done)
        a.read_lines=lambda key:['open screen: scr0103_0024 -> rep_boot'] if key=='guest.log' else []
        a.read_signals()
        self.assertTrue(a.setup_done)
        for mode in ('en','cn','zh'):
            old=Guide(mode)
            new=Guide(mode,complete=True)
            self.assertEqual(len(new.steps),len(old.steps)+6)
            self.assertEqual(len(new.steps),len(new.checkpoints))
if __name__=='__main__':unittest.main()
