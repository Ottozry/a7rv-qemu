"""Opt-in QEMU smoke test of a click and a drag on the stock LCD.

Uses a unique disposable camera ID, the standard first-boot guide, and
Qt mouse events. Does not save any settings to an existing camera.
"""
import json
import os
import re
import secrets
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
import numpy as np
from PyQt5 import QtCore as C, QtGui as G, QtTest, QtWidgets as Q
from camera import Camera, Guide, HOME_CODES
from pageid import classify
from touch_panel import bind_touch, lcd_rect
from viewer import Display


def list_rows(frame, top):
    # 4.00: x63..359 includes the numbered labels in the shooting list.
    return np.frombuffer(frame, dtype="<u2").reshape(480, 640)[top:top+133, 63:360]


def main():
    app = Q.QApplication.instance() or Q.QApplication([])
    camera = Camera("v5", instance="touch_" + secrets.token_hex(4))
    panel = Display()
    panel.resize(800, 480)
    record = dict(session=camera.name, events=[], captures=[], passed=False)

    def send(phase, x, y):
        ok = camera.event(3, phase, x, y)
        record["events"].append([phase, x, y, bool(ok)])
        return ok

    touch = bind_touch(panel, send)
    panel.show()

    def wait(predicate, seconds=10):
        end = time.monotonic()+seconds
        while time.monotonic() < end:
            QtTest.QTest.qWait(32)
            raw = camera.poll()
            if camera.fault:
                raise RuntimeError(camera.fault)
            if raw:
                panel.put(raw)
            if predicate():
                return
        raise TimeoutError((camera.screen, camera.status, camera.code))

    def capture(name):
        item = dict(name=name, page=camera.screen, number=classify(camera.frame)[0],
                    code=camera.code, file=camera.save().name, keys=camera.pressed)
        record["captures"].append(item)
        print(item, flush=True)

    def receipts():
        raw = (camera.folder/"guest.log").read_bytes()
        return re.findall(rb"R5_BODY_EVENT seq=(\d+) op=3 rc=(-?\d+)", raw)

    print(camera.folder, flush=True)
    camera.start()
    try:
        wait(lambda: camera.ready, 150)
        guide = Guide("zh")
        while not guide.finished:
            def step():
                ch = guide.advance(camera.code, time.monotonic())
                return ch and camera.key(ch)
            wait(step, 15)
        wait(lambda: camera.code in HOME_CODES["zh"] and camera.pressed == len(guide.steps))
        capture("home")
        keys = camera.pressed
        origin = lcd_rect(panel).topLeft()
        QtTest.QTest.mouseClick(panel, C.Qt.LeftButton, pos=origin+C.QPoint(24, 164))
        wait(lambda: len(receipts()) >= 2)
        wait(lambda: classify(camera.frame)[0] == 3)
        capture("tap")
        labels = list_rows(camera.frame, 271)
        if np.array_equal(labels, list_rows(camera.frame, 55)):
            raise AssertionError("no distinct shooting list labels")
        # Drag the category list up by 216 pixels, 12 distinct point samples.
        start = origin+C.QPoint(216, 335)
        QtTest.QTest.mousePress(panel, C.Qt.LeftButton, pos=start)
        for n in range(1, 13):
            pos = start-C.QPoint(0, 18*n)
            mouse = G.QMouseEvent(C.QEvent.MouseMove, C.QPointF(pos),
                                  C.Qt.NoButton, C.Qt.LeftButton, C.Qt.NoModifier)
            app.sendEvent(panel, mouse)
            QtTest.QTest.qWait(45)
        QtTest.QTest.mouseRelease(panel, C.Qt.LeftButton, pos=pos)
        wait(lambda: len(receipts()) >= 16)
        # Require a physical displacement of rows 5, 6 and 7 in stock pixels.
        # A blinking icon, a focus highlight or an accepted OSAL send cannot pass.
        wait(lambda: np.array_equal(labels, list_rows(camera.frame, 55)))
        capture("drag")
        expected = [[1, 24, 164, True], [0, 24, 164, True], [1, 216, 335, True]]
        expected.extend([2, 216, 335-18*n, True] for n in range(1, 13))
        expected.append([0, 216, 119, True])
        if (touch.active or record["events"] != expected or camera.pressed != keys or
                receipts() != [(str(i).encode(), b"0") for i in range(1, 17)]):
            raise AssertionError("touch sequence or guest receipts")
        record["passed"] = True
    finally:
        try:
            if camera.ready and not record["passed"]:
                capture("unfinished")
        finally:
            panel.close()
            camera.stop()
            camera.proc.wait(timeout=35)
            (camera.folder/"touch-test.json").write_text(json.dumps(record, indent=2)+"\n")
    print("PASS", camera.name, flush=True)


if __name__ == "__main__":
    main()
