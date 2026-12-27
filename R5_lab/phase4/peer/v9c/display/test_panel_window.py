"""Offline panel I/O and interaction tests. No Tk root, QEMU or live bench."""
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import panel_window as ui

HERE = Path(__file__).resolve().parent
ARCHIVE = ui.DEFAULT_REPLAY


def mock_root():
    root=Mock()
    root.winfo_screenwidth.return_value=1920
    root.winfo_screenheight.return_value=1080
    return root


class PanelTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=HERE)
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.folder = self.base/"bench"/"temporary"
        self.folder.mkdir(parents=True)
        v9c = patch.object(ui, "V9C", self.base)
        v9c.start()
        self.addCleanup(v9c.stop)
        if not ARCHIVE.is_dir():
            self.skipTest("real RGB888 archive unavailable")
        self.source = ARCHIVE/"lcd-000036.bin"
        self.data = self.source.read_bytes()
        self.assertEqual(len(self.data), ui.FRAME_BYTES)

    def test_replay_archive_and_rolling_order(self):
        paths = ui.replay_files(ARCHIVE)
        self.assertEqual(paths[0].name, "lcd-000001.bin")
        self.assertEqual(paths[-1].name, "lcd-000000.bin")
        self.assertEqual(ui.check_replay(ARCHIVE),
                         (32, "1ac47c9c275c6c95b89c526f3c5beb0f0a4d3f58c96cf71eaf1bbac138258780"))
        with patch.object(ui, "_window") as display, patch.object(ui,"Live") as live:
            ui.replay(ARCHIVE)
        live.assert_not_called()
        display.assert_called_once_with(ARCHIVE.resolve(),files=paths)

    def test_read_only_archive_and_keyboard_transport(self):
        # Use a copy of two retained panels. No touch, key or exit file.
        for n in (36,37):
            path = ARCHIVE/f"lcd-{n:06d}.bin"
            (self.folder/path.name).write_bytes(path.read_bytes())
        before = {p.name:(p.stat().st_mtime_ns,sha256(p.read_bytes()).digest())
                  for p in self.folder.iterdir()}
        root, tk = mock_root(), Mock()
        app = ui.Window(tk,root,self.folder,files=ui.replay_files(self.folder))
        with patch.object(app,"redraw"):
            app.show(0)
            self.assertEqual(app.rgb,self.data)
            app.toggle()
            app.advance()
            self.assertFalse(app.playing)
            self.assertEqual(app.index,1)
            self.assertEqual(app.rgb,(ARCHIVE/"lcd-000037.bin").read_bytes())
            app._key(SimpleNamespace(keysym="Left"))
            self.assertEqual(app.index,0)
            app._key(SimpleNamespace(keysym="m"))
            app.close()
        root.destroy.assert_called_once_with()
        after = {p.name:(p.stat().st_mtime_ns,sha256(p.read_bytes()).digest())
                 for p in self.folder.iterdir()}
        self.assertEqual(before,after)

    def test_publish_replace_and_short_frame(self):
        live = ui.Live(self.folder)
        path = self.folder/"panel.rgb"
        self.assertRaises(FileNotFoundError,live.poll_frame)
        path.write_bytes(self.data[:-1])
        self.assertRaises(ValueError,live.poll_frame)
        path.write_bytes(self.data)
        self.assertEqual(live.poll_frame(),self.data)
        self.assertIsNone(live.poll_frame())
        newer = (ARCHIVE/"lcd-000037.bin").read_bytes()
        tmp = self.folder/".panel.new"
        tmp.write_bytes(newer)
        with path.open("rb") as f:
            try:
                os.replace(tmp,path)
            except PermissionError:
                # On Windows Desk.publish retries after the reader closes.
                self.assertEqual(os.name,"nt")
                self.assertTrue(tmp.exists())
            self.assertEqual(f.read(),self.data)
        if tmp.exists():
            os.replace(tmp,path)
        self.assertEqual(live.poll_frame(),newer)
        self.assertIsNone(live.poll_frame())
        path.write_bytes(newer+b"\x00")
        self.assertRaises(ValueError,live.poll_frame)
        self.assertRaises(ValueError,ui.Live,ARCHIVE)

    def test_keys_and_cooperative_close(self):
        proc = Mock()
        proc.poll.return_value = None
        live = ui.Live(self.folder,proc)
        self.assertFalse(live.send("]"))
        endpoint = self.folder/"switch.in"
        endpoint.touch()
        self.assertTrue(live.ready())
        keys = "euldrm[]+-<>51"
        self.assertEqual(set(ui.KEYS),set(keys))
        for key in keys:
            self.assertTrue(live.send(key))
        for invalid in ("", "mm", "\n", "×", "x", "p"):
            self.assertRaises(ValueError,live.send,invalid)
        self.assertEqual(endpoint.read_bytes(),keys.encode("ascii"))
        app = ui.Window(Mock(),mock_root(),self.folder,live=live)
        self.assertEqual(len(app.controls),len(keys))
        event = SimpleNamespace(keysym="Up",state=0,char="",keycode=38)
        app._key(event)
        app._key(event)
        self.assertEqual(endpoint.read_bytes(),keys.encode("ascii")+b"u")
        self.assertIsNone(ui.key_from_event(SimpleNamespace(keysym="m",state=4,char="m")))
        app.close()
        app.root.destroy.assert_called_once_with()
        self.assertFalse(live.send("1"))
        self.assertEqual((self.folder/"stop.in").read_bytes(),b"1\n")
        live.stop()
        proc.kill.assert_not_called()
        proc.terminate.assert_not_called()
        proc.wait.assert_not_called()

    def test_ended_process(self):
        proc = Mock()
        proc.poll.return_value = 0
        (self.folder/"switch.in").touch()
        app = ui.Window(Mock(),mock_root(),self.folder,live=ui.Live(self.folder,proc))
        app.poll()
        self.assertFalse(app.live.send("e"))
        app.close()
        self.assertFalse((self.folder/"stop.in").exists())

    def test_status_and_old_format(self):
        health,action = ui.bench_status(ARCHIVE)
        self.assertEqual(health["elapsed_s"],"103.9798")
        self.assertEqual((action["event"],action["data"]),("test","m"))
        (self.folder/"status").mkdir()
        (self.folder/"status"/"health.tsv").write_bytes(
            b"host_us\telapsed_s\tirq0\r\n1\t15.2\t587\r\n2\t16.1\t34")
        (self.folder/"actions.tsv").write_bytes(
            b"host_us\tevent\tdata\tframe\n1\tswitch\t]\t99\n2\tframe\tfile\tf0\n")
        health,action = ui.bench_status(self.folder)
        self.assertEqual(health["elapsed_s"],"15.2")
        self.assertEqual(action["data"],"]")

    def test_transport_without_a_gui(self):
        self.assertEqual(ui.fit(1024,682),(1024,682))
        self.assertEqual(ui.fit(1536,1400),(1536,1023))
        self.assertEqual(ui.fit(700,341),(512,341))
        with patch.dict("sys.modules",{"PIL":None}):
            tk = Mock()
            ui._image(tk,tk,self.data,1024,682)
            blob = tk.PhotoImage.call_args.kwargs["data"]
            self.assertEqual(blob,b"P6\n1024 682\n255\n"+self.data)
        try:
            from PIL import ImageTk
        except ImportError:
            return
        with patch.object(ImageTk,"PhotoImage",side_effect=lambda im,**kwargs: im):
            image = ui._image(None,None,self.data,1024,682)
            self.assertEqual(image.tobytes(),self.data)
            self.assertEqual(image.mode,"RGB")


if __name__ == "__main__":
    unittest.main(verbosity=2)

