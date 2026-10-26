"""实际 Qt Quick 3D 窗口的交互、渲染和通信数据一致性验收。"""

import sys
import time
import json
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6 import QtCore, QtTest, QtWidgets
from modlab.gui import MainWindow
from modlab.core import Config


def run():
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "_qa_render/replay_audit")
    target.mkdir(parents=True, exist_ok=True)
    app = QtWidgets.QApplication([])
    app.setStyle("Fusion")
    main = MainWindow()
    main.show()

    def wait(condition):
        start = time.monotonic()
        while condition():
            app.processEvents()
            time.sleep(0.01)
            assert time.monotonic() - start < 90
        QtTest.QTest.qWait(250)

    wait(lambda: main.busy or main.result is None)
    QtTest.QTest.mouseClick(main.replay_btn, QtCore.Qt.MouseButton.LeftButton)
    w = main.replay_window
    b = w.bridge
    wait(lambda: b.busy)
    assert b.data["before"].config == Config(synchronize=False, equalizer=False)
    root = w.view.rootObject()

    def item(name):
        value = root.findChild(QtCore.QObject, name)
        assert value is not None, name
        return value

    def point(value, x=None, y=None):
        p = value.mapToScene(
            QtCore.QPointF(
                value.width() / 2 if x is None else x,
                value.height() / 2 if y is None else y,
            )
        )
        return QtCore.QPoint(round(p.x()), round(p.y()))

    def click(name):
        QtTest.QTest.mouseClick(
            w.view, QtCore.Qt.MouseButton.LeftButton, pos=point(item(name))
        )
        QtTest.QTest.qWait(100)

    def shot(name):
        QtTest.QTest.qWait(200)
        pix = w.view.grabWindow()
        assert not pix.isNull()
        assert pix.save(str(target / (name + ".png")))

    click("sourceChoice")
    shot("source_popup")
    QtTest.QTest.keyClick(w.view, QtCore.Qt.Key.Key_Down)
    QtTest.QTest.keyClick(w.view, QtCore.Qt.Key.Key_Return)
    wait(lambda: b.busy)
    assert b.mode == 1
    assert b.data["after"].config.frequency_offset == 12.5
    click("speedChoice")
    QtTest.QTest.keyClick(w.view, QtCore.Qt.Key.Key_Down)
    QtTest.QTest.keyClick(w.view, QtCore.Qt.Key.Key_Return)
    assert b._speed == 32
    click("loopChoice")
    assert not b._loop
    click("loopChoice")
    assert b._loop
    b.seek(120)
    shot("replay_desktop")
    from unittest.mock import patch

    with patch.object(
        QtWidgets.QFileDialog,
        "getSaveFileName",
        return_value=(str(target / "saved_frame.png"), "PNG (*.png)"),
    ):
        click("saveFrame")
    assert (target / "saved_frame.png").exists()
    click("playButton")
    assert b.playing
    QtTest.QTest.qWait(350)
    assert b.index > 120
    QtTest.QTest.keyClick(w.view, QtCore.Qt.Key.Key_Space)
    assert not b.playing
    old = b.index
    QtTest.QTest.keyClick(w.view, QtCore.Qt.Key.Key_Right)
    assert b.index == old + 1
    line = item("timeline")
    QtTest.QTest.mouseClick(
        w.view, QtCore.Qt.MouseButton.LeftButton, pos=point(line, line.width() * 0.6)
    )
    QtTest.QTest.qWait(100)
    assert b.count * 0.5 < b.index < b.count * 0.7
    projection = item("projection2")
    old = b.index
    QtTest.QTest.mouseClick(
        w.view, QtCore.Qt.MouseButton.LeftButton, pos=point(projection, 45)
    )
    assert b.index < old
    for name, pitch, yaw in [
        ("cameraIQ", 0, 0),
        ("cameraIT", -90, 0),
        ("cameraQT", 0, 90),
    ]:
        click(name)
        assert root.property("pitch") == pitch and root.property("yaw") == yaw
        assert root.property("cameraMode") == 1
        shot(name)
    click("camera3D")
    scene = item("beforeScene")
    p = point(scene)
    QtTest.QTest.mousePress(w.view, QtCore.Qt.MouseButton.LeftButton, pos=p)
    QtTest.QTest.mouseMove(w.view, p + QtCore.QPoint(70, 30), 100)
    QtTest.QTest.mouseRelease(
        w.view, QtCore.Qt.MouseButton.LeftButton, pos=p + QtCore.QPoint(70, 30)
    )
    assert root.property("yaw") != -32
    assert root.property("pitch") != -24
    # 原生鼠标滚轮事件；两侧共享同一相机参数。
    from PySide6 import QtGui

    e = QtGui.QWheelEvent(
        QtCore.QPointF(p),
        QtCore.QPointF(w.view.mapToGlobal(p)),
        QtCore.QPoint(),
        QtCore.QPoint(0, 120),
        QtCore.Qt.MouseButton.NoButton,
        QtCore.Qt.KeyboardModifier.NoModifier,
        QtCore.Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    before = root.property("distance")
    app.sendEvent(w.view, e)
    assert root.property("distance") < before
    QtTest.QTest.mouseDClick(w.view, QtCore.Qt.MouseButton.LeftButton, pos=p)
    assert root.property("distance") == 760
    b.seek(120)
    w.view.resize(1040, 740)
    shot("replay_compact")
    # 验证所有可见布局边界在最小窗口内。
    for name in (
        "playButton",
        "timeline",
        "sourceChoice",
        "projection0",
        "projection3",
        "speedChoice",
        "loopChoice",
    ):
        v = item(name)
        top = v.mapToScene(QtCore.QPointF())
        assert top.x() >= 0 and top.y() >= 0, name
        assert (
            top.x() + v.width() <= w.view.width() + 1
            and top.y() + v.height() <= w.view.height() + 1
        ), name
    b.toggle()
    assert b.playing
    w.view.close()
    assert not b.playing
    main.set_config(Config(family="PSK", order=8, payload_bits=257))
    main.run_link()
    wait(lambda: main.busy)
    main.open_replay()
    wait(lambda: b.busy)
    assert b.mode == 0 and b.data["before"].config.family == "PSK" and b.count == 86
    b.seek(b.count - 1)
    shot("partial_payload")
    # 关闭期间的待完成加载必须安全结束，重开以最新配置刷新。
    b.load(1)
    w.view.close()
    main.open_replay()
    wait(lambda: b.busy)
    assert b.mode == 0 and b.data["before"].config.family == "PSK"
    assert not w.errors, w.errors
    result = dict(
        qml_errors=w.errors,
        same_rx=np.array_equal(b.data["before"].rx, b.data["after"].rx),
        count=b.count,
        interactions=[
            "entry",
            "preset",
            "play",
            "pause",
            "step",
            "timeline",
            "projection",
            "camera",
            "drag",
            "wheel",
            "reset",
            "resize",
            "hide",
            "reopen",
            "queued_load",
        ],
        graphics_api=str(w.view.rendererInterface().graphicsApi()),
    )
    (target / "summary.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    main.close()
    app.processEvents()
    print("REPLAY_AUDIT_COMPLETE", flush=True)


if __name__ == "__main__":
    run()
