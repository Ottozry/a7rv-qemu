"""Exercise guest-coordinate mapping with the actual Display, no running VM."""
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'

import unittest
from PyQt5 import QtCore as C, QtGui as G, QtWidgets as Q, QtTest
from viewer import Display
from touch_panel import bind_touch, lcd_rect, lcd_coords

Qt, E = C.Qt, C.QEvent


class Point:
    def __init__(self, which, x, y, state=Qt.TouchPointMoved):
        self.id = lambda: which
        self.pos = lambda: C.QPointF(x, y)
        self.state = lambda: state


class PanelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Q.QApplication.instance() or Q.QApplication([])

    def setUp(self):
        self.win = Q.QWidget()
        self.panel = Display()
        self.panel.setParent(self.win)
        self.win.resize(900, 760)
        self.panel.resize(800, 480)
        self.panel.picture = G.QImage(640, 480, G.QImage.Format_RGB32)
        self.panel.picture.fill(Qt.white)
        self.events = []
        self.reject = []
        self.touch = bind_touch(self.panel, self.send)
        self.win.show()
        self.app.processEvents()

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()

    def send(self, phase, x, y):
        if self.reject and self.reject[0] == phase:
            self.reject.pop(0)
            return False
        self.events.append((phase, x, y))
        return True

    def mouse(self, kind, x, y):
        button = Qt.NoButton if kind == E.MouseMove else Qt.LeftButton
        held = Qt.NoButton if kind == E.MouseButtonRelease else Qt.LeftButton
        e = G.QMouseEvent(kind, C.QPointF(x, y), button, held, Qt.NoModifier)
        self.app.sendEvent(self.panel, e)

    def test_painted_geometry(self):
        for w, h in ((800, 480), (640, 720), (541, 427), (803, 481), (420, 315)):
            self.panel.resize(w, h)
            self.app.processEvents()
            box = lcd_rect(self.panel)
            image = self.panel.grab().toImage()
            dpr = image.devicePixelRatio()
            for p, xy in ((box.topLeft(), (0, 0)), (box.bottomRight(), (639, 479))):
                self.assertEqual(lcd_coords(self.panel, p), xy)
                self.assertEqual(image.pixelColor(int((p.x()+.5)*dpr), int((p.y()+.5)*dpr)), G.QColor(Qt.white))
            for p in (box.topLeft()-C.QPoint(1, 0), box.bottomRight()+C.QPoint(0, 1)):
                self.assertIsNone(lcd_coords(self.panel, p))
            x, y = lcd_coords(self.panel, box.center())
            self.assertLessEqual(abs(x-320), 2)
            self.assertLessEqual(abs(y-240), 2)

    def test_gates(self):
        QtTest.QTest.mouseClick(self.panel, Qt.LeftButton, pos=C.QPoint(79, 240))
        QtTest.QTest.mouseClick(self.panel, Qt.RightButton, pos=C.QPoint(400, 240))
        self.panel.loading = (0, 0, '')
        QtTest.QTest.mouseClick(self.panel, Qt.LeftButton)
        self.panel.loading = None
        self.panel.picture = G.QImage()
        QtTest.QTest.mouseClick(self.panel, Qt.LeftButton)
        self.assertFalse(self.events)

    def test_mouse_tap_drag_and_release_outside(self):
        QtTest.QTest.mouseClick(self.panel, Qt.LeftButton, pos=C.QPoint(104, 164))
        self.mouse(E.MouseButtonPress, 400, 240)
        for n in range(8):
            self.mouse(E.MouseMove, 402+n, 241+n)
        self.mouse(E.MouseMove, 801, -20)
        self.mouse(E.MouseButtonRelease, 810, -20)
        self.assertEqual(self.events[:3], [(1, 24, 164), (0, 24, 164), (1, 320, 240)])
        self.assertEqual(self.events[3:11], [(2, 322+i, 241+i) for i in range(8)])
        self.assertEqual(self.events[11:], [(2, 639, 0), (0, 639, 0)])
        self.assertFalse(self.touch.active)

    def test_release_on_deactivate_and_close(self):
        self.mouse(E.MouseButtonPress, 120, 60)
        self.app.sendEvent(self.win, C.QEvent(E.WindowDeactivate))
        self.mouse(E.MouseButtonRelease, 120, 60)
        self.mouse(E.MouseButtonPress, 140, 60)
        self.win.close()
        self.assertEqual(self.events, [(1, 40, 60), (0, 40, 60), (1, 60, 60), (0, 60, 60)])

    def test_owner_and_failures(self):
        self.reject = [1, 2, 0]
        self.mouse(E.MouseButtonPress, 90, 20)
        self.assertFalse(self.touch.active)
        self.mouse(E.MouseButtonPress, 100, 20)
        self.mouse(E.MouseMove, 120, 20)
        self.assertFalse(self.touch.cancel())
        self.assertTrue(self.touch.active and self.touch.pending)
        self.assertTrue(self.touch.cancel())
        self.assertEqual(self.events, [(1, 20, 20), (0, 20, 20)])

    def test_single_finger(self):
        send = self.touch._touch
        send(E.TouchBegin, [Point(0, 104, 164)])
        self.mouse(E.MouseButtonPress, 100, 100)
        self.mouse(E.MouseButtonRelease, 100, 100)
        send(E.TouchUpdate, [Point(7, 100, 100), Point(0, 105, 166)])
        send(E.TouchUpdate, [Point(0, 105, 166, Qt.TouchPointReleased)])
        send(E.TouchEnd, [])
        send(E.TouchBegin, [Point(5, 100, 120)])
        send(E.TouchCancel, [])
        self.assertEqual(self.events, [(1, 24, 164), (2, 25, 166), (0, 25, 166),
                                       (1, 20, 120), (0, 20, 120)])


if __name__ == '__main__':
    unittest.main()
