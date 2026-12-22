"""Map the stock LCD's painted rect to a single guest contact, in Qt units."""
from __future__ import annotations

from math import floor

try:
    from PyQt5 import QtCore as C
    RELEASED = C.Qt.TouchPointReleased
except ImportError:
    from PySide6 import QtCore as C
    from PySide6.QtGui import QEventPoint
    RELEASED = QEventPoint.State.Released

Qt, E = C.Qt, C.QEvent
UP, DOWN, MOVE = 0, 1, 2
WIDTH, HEIGHT = 640, 480


def lcd_rect(panel):
    size = C.QSize(WIDTH, HEIGHT).scaled(panel.size(), Qt.KeepAspectRatio)
    box = C.QRect(C.QPoint(), size)
    box.moveCenter(panel.rect().center())
    return box


def lcd_coords(panel, pos, *, clamp=False):
    """Pixel centres in logical units, even when Windows scaling is enabled."""
    box = lcd_rect(panel)
    x, y = floor(pos.x()) - box.x(), floor(pos.y()) - box.y()
    w, h = box.width(), box.height()
    if w <= 0 or h <= 0 or (not clamp and not (0 <= x < w and 0 <= y < h)):
        return None
    return (max(0, min(WIDTH-1, (2*x+1)*WIDTH//(2*w))),
            max(0, min(HEIGHT-1, (2*y+1)*HEIGHT//(2*h))))


class TouchPanel(C.QObject):
    """callback(phase, x, y) returns True once the transport accepts the event."""
    def __init__(self, panel, callback):
        super().__init__(panel)
        self.panel = panel
        self.send = callback
        self.reset()
        panel.setAttribute(Qt.WA_AcceptTouchEvents, True)
        panel.installEventFilter(self)
        if panel.window() is not panel:
            panel.window().installEventFilter(self)

    @property
    def active(self):
        return self.owner is not None

    def reset(self):
        """Only forget an outstanding UP when the corresponding VM has exited."""
        self.owner = self.last = None
        self.pending = False

    def cancel(self):
        if self.active and not self.send(UP, *self.last):
            self.pending = True
            return False
        self.reset()
        return True

    def _down(self, owner, pos):
        if self.pending:
            self.cancel()
        if self.active or self.panel.loading is not None or self.panel.picture.isNull():
            return
        xy = lcd_coords(self.panel, pos)
        if xy is not None and self.send(DOWN, *xy):
            self.owner, self.last = owner, xy

    def _move(self, pos):
        # The firmware records every sample but forwards only each sixth
        # one to its widgets. Do not replace a drag by its final position.
        xy = lcd_coords(self.panel, pos, clamp=True)
        if xy is not None and xy != self.last and not self.pending and self.send(MOVE, *xy):
            self.last = xy

    def _touch(self, kind, points):
        if self.owner == 'mouse':
            return
        if kind == E.TouchBegin and points:
            self._down(points[0].id(), points[0].pos())
        elif kind in (E.TouchEnd, E.TouchCancel):
            self.cancel()
        elif self.active:
            for p in points:
                if p.id() == self.owner:
                    if p.state() == RELEASED:
                        self.cancel()
                    else:
                        self._move(p.pos())
                    break

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind in (E.WindowDeactivate, E.Hide, E.Close, E.FocusOut, E.UngrabMouse):
            self.cancel()
            return False
        if obj is not self.panel:
            return False
        if kind in (E.TouchBegin, E.TouchUpdate, E.TouchEnd, E.TouchCancel):
            self._touch(kind, () if kind in (E.TouchEnd, E.TouchCancel) else event.touchPoints())
        elif kind in (E.MouseButtonPress, E.MouseButtonDblClick) and event.button() == Qt.LeftButton:
            self._down('mouse', event.pos())
        elif self.owner == 'mouse' and kind == E.MouseMove:
            if event.buttons() & Qt.LeftButton:
                self._move(event.pos())
            else:
                self.cancel()
        elif self.owner == 'mouse' and kind == E.MouseButtonRelease and event.button() == Qt.LeftButton:
            self.cancel()
        else:
            return False
        event.accept()
        return True


def bind_touch(panel, callback):
    return TouchPanel(panel, callback)
