"""真实接收数据回放；同一输入的离线同步前后对比。"""

from dataclasses import replace
from pathlib import Path
import os
import time

import numpy as np
from shiboken6 import isValid

# 单线程场景图避免 Windows 上抓取三维画面时的渲染线程互锁。
os.environ.setdefault("QSG_RENDER_LOOP", "basic")
from PySide6 import QtCore, QtGui, QtQuick, QtQml
from PySide6.QtQuick3D import QQuick3DGeometry

from .core import Config, simulate, interpolate


def prepare_replay(config):
    before = simulate(replace(config, synchronize=False, equalizer=False))
    after = simulate(replace(config, synchronize=True, equalizer=False))
    if not np.array_equal(before.rx, after.rx):
        raise ValueError("同步对比的接收输入不一致")
    k = int(np.log2(config.order))
    count = (len(before.payload) + k - 1) // k
    first = config.guard_symbols + config.pilot_symbols
    indices = np.arange(first, first + count)
    peaks = [1.2]
    for result in (before, after):
        start = max(0, int(np.floor(result.sample_positions[indices[0]])))
        end = min(
            len(result.matched), int(np.ceil(result.sample_positions[indices[-1]])) + 1
        )
        values = np.concatenate(
            [result.matched[start:end], result.samples[indices], result.points]
        )
        peaks.append(float(max(abs(values.real).max(), abs(values.imag).max())) * 1.12)
    amplitude = max(peaks)
    return dict(
        before=before,
        after=after,
        indices=indices,
        count=count,
        k=k,
        amplitude=amplitude,
    )


class LoadSignals(QtCore.QObject):
    done = QtCore.Signal(object)
    failed = QtCore.Signal(str)


class LoadTask(QtCore.QRunnable):
    def __init__(self, config):
        super().__init__()
        self.config = config
        self.signals = LoadSignals()

    def run(self):
        try:
            self.signals.done.emit(prepare_replay(self.config))
        except Exception as error:
            self.signals.failed.emit(str(error))


class TraceGeometry(QQuick3DGeometry):
    def set_points(self, points, lines=False):
        points = np.asarray(points, dtype=np.float32).reshape(-1, 3)
        self.clear()
        self.setStride(12)
        self.setVertexData(QtCore.QByteArray(points.tobytes()))
        self.setPrimitiveType(
            self.PrimitiveType.Lines if lines else self.PrimitiveType.LineStrip
        )
        self.addAttribute(
            self.Attribute.Semantic.PositionSemantic,
            0,
            self.Attribute.ComponentType.F32Type,
        )
        if len(points):
            self.setBounds(
                QtGui.QVector3D(*points.min(axis=0)),
                QtGui.QVector3D(*points.max(axis=0)),
            )
        self.update()


def tube_mesh(points, radius=1.6, sides=6):
    """围绕真实折线构造细管；只改变显示厚度，不平滑或改写信号。"""
    points = np.asarray(points, dtype=float).reshape(-1, 3)
    if len(points):
        points = points[
            np.r_[True, np.linalg.norm(np.diff(points, axis=0), axis=1) > 1e-9]
        ]
    if len(points) < 2:
        return np.empty((0, 7), dtype=np.float32)
    tangent = np.gradient(points, axis=0)
    tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-12)
    reference = np.tile([0.0, 0.0, 1.0], (len(points), 1))
    reference[abs(tangent[:, 2]) > 0.9] = [0.0, 1.0, 0.0]
    normal = np.cross(tangent, reference)
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    binormal = np.cross(tangent, normal)
    angles = np.arange(sides) * 2 * np.pi / sides
    ring = points[:, None, :] + radius * (
        normal[:, None, :] * np.cos(angles)[None, :, None]
        + binormal[:, None, :] * np.sin(angles)[None, :, None]
    )
    cells = np.arange(len(points) * sides).reshape(-1, sides)
    a, b = cells[:-1], cells[1:]
    order = np.stack(
        [
            a,
            b,
            np.roll(a, -1, axis=1),
            np.roll(a, -1, axis=1),
            b,
            np.roll(b, -1, axis=1),
        ],
        axis=-1,
    ).reshape(-1)
    brightness = np.linspace(0.25, 1, len(points))
    colors = np.column_stack(
        [np.repeat(brightness, sides)] * 3 + [np.ones(len(points) * sides)]
    )
    return np.column_stack([ring.reshape(-1, 3), colors])[order].astype(np.float32)


class TrailGeometry(QQuick3DGeometry):
    def set_path(self, points):
        vertices = tube_mesh(points)
        self.clear()
        self.setStride(28)
        self.setVertexData(QtCore.QByteArray(vertices.tobytes()))
        self.setPrimitiveType(self.PrimitiveType.Triangles)
        self.addAttribute(
            self.Attribute.Semantic.PositionSemantic,
            0,
            self.Attribute.ComponentType.F32Type,
        )
        self.addAttribute(
            self.Attribute.Semantic.ColorSemantic,
            12,
            self.Attribute.ComponentType.F32Type,
        )
        if len(vertices):
            self.setBounds(
                QtGui.QVector3D(*vertices[:, :3].min(axis=0)),
                QtGui.QVector3D(*vertices[:, :3].max(axis=0)),
            )
        self.update()


class ReplayBridge(QtCore.QObject):
    changed = QtCore.Signal()
    frameChanged = QtCore.Signal()
    saveRequested = QtCore.Signal()

    def __init__(self, config):
        super().__init__()
        self.config = config
        self.data = None
        self._index = 0
        self._playing = False
        self._busy = False
        self._speed = 8.0
        self._status = "正在计算同步前后数据"
        self._loop = True
        self._mode = 0
        self._pending_mode = None
        self._span = 16
        self._cached_window = None
        self._waves = {}
        self.before_geometry = TraceGeometry()
        self.after_geometry = TraceGeometry()
        self.before_trail = TrailGeometry()
        self.after_trail = TrailGeometry()
        self.grid_geometry = TraceGeometry()
        vertices = []
        for x in [-150, -75, 0, 75, 150]:
            vertices += [
                [x, -150, -160],
                [x, 150, -160],
                [-150, x, -160],
                [150, x, -160],
            ]
        vertices += [
            [-150, -150, -160],
            [-150, -150, 160],
            [150, -150, -160],
            [150, -150, 160],
        ]
        self.grid_geometry.set_points(vertices, True)
        self.pool = QtCore.QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(16)
        self.timer.setTimerType(QtCore.Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self._last = time.monotonic()
        self._position = 0.0

    @QtCore.Property(int, notify=changed)
    def count(self):
        return self.data["count"] if self.data else 1

    @QtCore.Property(int, notify=frameChanged)
    def index(self):
        return self._index

    @QtCore.Property(float, notify=frameChanged)
    def position(self):
        return self._position

    @QtCore.Property(str, notify=frameChanged)
    def cursorLabel(self):
        if not self.data:
            return ""
        return f"回放游标  {self._position:.2f} T   /   {self._position / self.data['before'].config.symbol_rate * 1000:.2f} ms"

    @QtCore.Property(bool, notify=changed)
    def playing(self):
        return self._playing

    @QtCore.Property(bool, notify=changed)
    def busy(self):
        return self._busy

    @QtCore.Property(int, notify=changed)
    def mode(self):
        return self._mode

    @QtCore.Property(str, notify=changed)
    def status(self):
        return self._status

    @QtCore.Property(str, notify=changed)
    def summary(self):
        if not self.data:
            return ""
        c = self.data["before"].config
        return f"{c.order}-{c.family}   Rs {c.symbol_rate:g} Baud   {c.noise_mode} {c.snr_db:g} dB   Δf {c.frequency_offset:g} Hz   τ {c.timing_offset:g}T"

    @QtCore.Property(str, notify=changed)
    def metrics(self):
        if not self.data:
            return ""
        b, a = self.data["before"], self.data["after"]
        return f"BER {b.metrics['ber']:.6g} → {a.metrics['ber']:.6g}    频偏估计 {a.metrics['frequency_est_hz']:.4g} Hz    定时估计 {a.metrics['timing_est_symbols']:.4g}T"

    @QtCore.Property(str, notify=frameChanged)
    def readout(self):
        if not self.data:
            return ""
        d = self.data
        b, a = d["before"], d["after"]
        j, k = d["indices"][self._index], d["k"]
        tx = b.payload[self._index * k : (self._index + 1) * k]
        rb = b.received_bits[self._index * k : self._index * k + len(tx)]
        ra = a.received_bits[self._index * k : self._index * k + len(tx)]
        bits = lambda v: "".join(map(str, v.tolist()))
        v = a.samples[j]
        return (
            f"符号 {self._index + 1} / {d['count']}    t/T = {self._index:g}    负载相对时间 {self._index / b.config.symbol_rate * 1000:.3f} ms\n"
            f"发送 {bits(tx)}    同步前 {bits(rb)}（{np.count_nonzero(tx != rb)} bit 错误）    同步后 {bits(ra)}（{np.count_nonzero(tx != ra)} bit 错误）    同步后 I {v.real:.5f}   Q {v.imag:.5f}"
        )

    @property
    def amplitude(self):
        return self.data["amplitude"] if self.data else 1.5

    def window(self):
        left = min(
            (self._index // self._span) * self._span,
            max(0, self.count - 1 - self._span),
        )
        return left, min(self.count - 1, left + self._span)

    def at(self, result, positions):
        ids = self.data["indices"]
        positions = np.clip(np.asarray(positions), 0, self.count - 1)
        lower = np.floor(positions).astype(int)
        upper = np.minimum(lower + 1, self.count - 1)
        fraction = positions - lower
        sample_positions = (
            result.sample_positions[ids[lower]] * (1 - fraction)
            + result.sample_positions[ids[upper]] * fraction
        )
        return interpolate(result.matched, sample_positions)

    def wave(self, result):
        key = id(result), self.window()
        if key in self._waves:
            return self._waves[key]
        left, right = self.window()
        positions = np.linspace(
            left, right, max(2, (right - left) * result.config.sps + 1)
        )
        values = self.at(result, positions)
        self._waves[key] = values
        return values

    def vertices(self, result):
        left, right = self.window()
        wave = self.wave(result)
        return np.column_stack(
            [
                wave.real / self.amplitude * 150,
                wave.imag / self.amplitude * 150,
                np.linspace(-160, 160, len(wave)),
            ]
        )

    def marker(self, name):
        if not self.data:
            return QtGui.QVector3D()
        left, right = self.window()
        v = self.data[name].samples[self.data["indices"][self._index]]
        return QtGui.QVector3D(
            v.real / self.amplitude * 150,
            v.imag / self.amplitude * 150,
            (self._index - left) / max(1, right - left) * 320 - 160,
        )

    def cursor(self, name):
        if not self.data:
            return QtGui.QVector3D()
        left, right = self.window()
        v = self.at(self.data[name], np.array([self._position]))[0]
        return QtGui.QVector3D(
            v.real / self.amplitude * 150,
            v.imag / self.amplitude * 150,
            (self._position - left) / max(1, right - left) * 320 - 160,
        )

    @QtCore.Property(QtGui.QVector3D, notify=frameChanged)
    def beforeCursor(self):
        return self.cursor("before")

    @QtCore.Property(QtGui.QVector3D, notify=frameChanged)
    def afterCursor(self):
        return self.cursor("after")

    def trail(self, result):
        left, right = self.window()
        start = max(left, self._position - 5)
        positions = np.linspace(
            start,
            self._position,
            max(2, int((self._position - start) * result.config.sps) + 1),
        )
        v = self.at(result, positions)
        return np.column_stack(
            [
                v.real / self.amplitude * 150,
                v.imag / self.amplitude * 150,
                (positions - left) / max(1, right - left) * 320 - 160,
            ]
        )

    @QtCore.Property(QtGui.QVector3D, notify=frameChanged)
    def beforeMarker(self):
        return self.marker("before")

    @QtCore.Property(QtGui.QVector3D, notify=frameChanged)
    def afterMarker(self):
        return self.marker("after")

    @QtCore.Property(str, notify=frameChanged)
    def rangeLabel(self):
        left, right = self.window()
        return (
            f"I / Q 共同范围 ±{self.amplitude:.2f}   ·   时间范围 {left}–{right} T"
            if self.data
            else ""
        )

    @QtCore.Slot(int)
    def seek(self, index):
        self._index = max(0, min(int(index), self.count - 1))
        self._position = float(self._index)
        self.update_frame()

    @QtCore.Slot(int)
    def setSpan(self, span):
        if span in (8, 16, 32):
            self._span = span
            self.update_frame()

    def update_frame(self):
        if self.data:
            key = id(self.data), self.window()
            if key != self._cached_window:
                self._waves.clear()
                self.before_geometry.set_points(self.vertices(self.data["before"]))
                self.after_geometry.set_points(self.vertices(self.data["after"]))
                self._cached_window = key
            self.before_trail.set_path(self.trail(self.data["before"]))
            self.after_trail.set_path(self.trail(self.data["after"]))
        self.frameChanged.emit()

    @QtCore.Slot()
    def toggle(self):
        if self._busy:
            return
        if self._index == self.count - 1:
            self.seek(0)
        self._playing = not self._playing
        self._last = time.monotonic()
        self.changed.emit()

    @QtCore.Slot(float)
    def setSpeed(self, value):
        self._speed = value

    @QtCore.Slot(bool)
    def setLoop(self, value):
        self._loop = value

    @QtCore.Slot()
    def saveFrame(self):
        self.saveRequested.emit()

    @QtCore.Slot(int)
    def step(self, delta):
        self._playing = False
        self.seek(self._index + delta)
        self.changed.emit()

    def tick(self):
        now = time.monotonic()
        elapsed = min(0.2, now - self._last)
        self._last = now
        if not self._playing or not self.data:
            return
        self._position += elapsed * self._speed
        index = int(self._position)
        if self._position > self.count - 1:
            if self._loop:
                self._position, index = 0.0, 0
            else:
                self._playing, index = False, self.count - 1
                self._position = float(index)
                self.changed.emit()
        self._index = index
        self.update_frame()

    @QtCore.Slot(int)
    def load(self, mode):
        if self._busy:
            self._pending_mode = mode
            return
        self._mode = mode
        self._busy, self._playing = True, False
        self._status = "正在计算同步前后数据"
        self.changed.emit()
        c = (
            self.config
            if mode == 0
            else replace(
                Config(),
                frequency_offset=12.5,
                phase_offset=38,
                timing_offset=0.37,
                noise_mode="Eb/N0",
                snr_db=20,
            )
        )
        self.task = LoadTask(c)
        self.task.signals.done.connect(self.loaded)
        self.task.signals.failed.connect(self.failed)
        self.pool.start(self.task)

    def loaded(self, data):
        self.data = data
        self._busy, self._index, self._position = False, 0, 0.0
        self._status = "同一接收输入 · 离线处理结果回放 · 均衡关闭"
        self.changed.emit()
        self.update_frame()
        if self._pending_mode is not None:
            mode, self._pending_mode = self._pending_mode, None
            self.load(mode)

    def failed(self, error):
        self._busy = False
        self._status = "计算失败：" + error
        self.changed.emit()


class Projection(QtQuick.QQuickPaintedItem):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._bridge, self._kind = None, 0
        self.setAntialiasing(True)
        self.setAcceptedMouseButtons(QtCore.Qt.MouseButton.LeftButton)

    @QtCore.Property(QtCore.QObject)
    def bridge(self):
        return self._bridge

    @bridge.setter
    def bridge(self, value):
        if self._bridge and isValid(self._bridge):
            self._bridge.frameChanged.disconnect(self.update)
            self._bridge.changed.disconnect(self.update)
        self._bridge = value
        if value:
            value.frameChanged.connect(self.update)
            value.changed.connect(self.update)
        self.update()

    @QtCore.Property(int)
    def kind(self):
        return self._kind

    @kind.setter
    def kind(self, value):
        self._kind = value
        self.update()

    def paint(self, p):
        b = self._bridge
        if not b or not b.data:
            return
        d, i = b.data, b.index
        first, last = b.window()
        ids, amp = d["indices"], b.amplitude
        rect = QtCore.QRectF(42, 15, self.width() - 59, self.height() - 46)
        if rect.width() < 10 or rect.height() < 10:
            return
        if self._kind < 2:
            side = min(rect.width(), rect.height())
            rect = QtCore.QRectF(
                rect.center().x() - side / 2, rect.center().y() - side / 2, side, side
            )

        def point(x, y):
            return QtCore.QPointF(
                rect.left() + x * rect.width(), rect.bottom() - y * rect.height()
            )

        p.setFont(QtGui.QFont("Microsoft YaHei UI", 8))
        p.setPen(QtGui.QPen(QtGui.QColor("#dfe7ee"), 1))
        for n in range(5):
            p.drawLine(point(n / 4, 0), point(n / 4, 1))
            p.drawLine(point(0, n / 4), point(1, n / 4))
        p.setPen(QtGui.QColor("#6b8094"))
        p.drawText(
            QtCore.QRectF(rect.left() - 40, rect.top() - 5, 35, 20),
            QtCore.Qt.AlignmentFlag.AlignRight,
            f"{amp:.1f}",
        )
        p.drawText(
            QtCore.QRectF(rect.left() - 40, rect.bottom() - 15, 35, 20),
            QtCore.Qt.AlignmentFlag.AlignRight,
            f"-{amp:.1f}",
        )
        if self._kind < 2:
            name = "before" if self._kind == 0 else "after"
            r = d[name]
            color = "#d98c43" if self._kind == 0 else "#078b91"
            p.drawText(
                QtCore.QRectF(rect.left(), rect.bottom() + 7, rect.width(), 20),
                QtCore.Qt.AlignmentFlag.AlignCenter,
                "同相 I",
            )
            p.drawText(
                QtCore.QRectF(rect.left() - 39, rect.center().y() - 10, 35, 20),
                QtCore.Qt.AlignmentFlag.AlignCenter,
                "Q",
            )
            p.setPen(QtGui.QPen(QtGui.QColor("#b6c5d3"), 1))
            for v in r.points:
                p.drawEllipse(
                    point((v.real / amp + 1) / 2, (v.imag / amp + 1) / 2), 5, 5
                )
            p.save()
            p.setClipRect(rect)
            p.setPen(QtCore.Qt.PenStyle.NoPen)
            for n in range(max(0, i - 127), i + 1):
                v = r.samples[ids[n]]
                p.setBrush(QtGui.QColor(color))
                p.setOpacity(0.3 if n < i else 1)
                p.drawEllipse(
                    point((v.real / amp + 1) / 2, (v.imag / amp + 1) / 2),
                    3 if n < i else 6,
                    3 if n < i else 6,
                )
            p.setOpacity(1)
            target, v = d["before"].symbols[ids[i]], r.samples[ids[i]]
            p.setPen(
                QtGui.QPen(QtGui.QColor("#c95167"), 1.3, QtCore.Qt.PenStyle.DashLine)
            )
            p.drawLine(
                point((target.real / amp + 1) / 2, (target.imag / amp + 1) / 2),
                point((v.real / amp + 1) / 2, (v.imag / amp + 1) / 2),
            )
            p.restore()
        else:
            p.drawText(
                QtCore.QRectF(rect.left(), rect.bottom() + 7, rect.width(), 20),
                QtCore.Qt.AlignmentFlag.AlignCenter,
                f"负载相对时间 t/T    {first} — {last}",
            )
            p.save()
            p.setClipRect(rect)
            for name, color in [("before", "#d98c43"), ("after", "#078b91")]:
                wave = b.wave(d[name])
                y = wave.real if self._kind == 2 else wave.imag
                path = QtGui.QPainterPath()
                path.moveTo(point(0, (y[0] / amp + 1) / 2))
                for x, v in zip(np.linspace(0, 1, len(y))[1:], y[1:]):
                    path.lineTo(point(x, (v / amp + 1) / 2))
                p.setPen(QtGui.QPen(QtGui.QColor(color), 1.5))
                p.drawPath(path)
            x = (b.position - first) / max(1, last - first)
            p.setPen(
                QtGui.QPen(QtGui.QColor("#526b84"), 1, QtCore.Qt.PenStyle.DashLine)
            )
            p.drawLine(point(x, 0), point(x, 1))
            p.restore()

    def mousePressEvent(self, event):
        b = self._bridge
        if b and b.data and self._kind >= 2:
            left, right = b.window()
            fraction = np.clip(
                (event.position().x() - 42) / max(1, self.width() - 59), 0, 1
            )
            b.step(0)
            b.seek(round(left + fraction * (right - left)))
            event.accept()


QtQml.qmlRegisterType(Projection, "Modlab", 1, 0, "Projection")


class ReplayWindow:
    def __init__(self, config):
        self.bridge = ReplayBridge(config)
        self.view = QtQuick.QQuickView()
        self.view.setTitle("通信原理大作业 · 动态演示")
        self.view.setResizeMode(QtQuick.QQuickView.ResizeMode.SizeRootObjectToView)
        self.view.setPersistentGraphics(True)
        self.view.setPersistentSceneGraph(True)
        self.view.resize(1500, 960)
        self.view.setMinimumSize(QtCore.QSize(1040, 740))
        context = self.view.rootContext()
        for name, value in [
            ("replay", self.bridge),
            ("beforeTrace", self.bridge.before_geometry),
            ("afterTrace", self.bridge.after_geometry),
            ("beforeTrail", self.bridge.before_trail),
            ("afterTrail", self.bridge.after_trail),
            ("gridTrace", self.bridge.grid_geometry),
        ]:
            context.setContextProperty(name, value)
        self.errors = []
        self.view.engine().warnings.connect(
            lambda values: self.errors.extend(v.toString() for v in values)
        )
        self.view.setSource(
            QtCore.QUrl.fromLocalFile(
                str(Path(__file__).with_name("qml") / "Replay.qml")
            )
        )
        if self.view.status() == QtQuick.QQuickView.Status.Error:
            raise RuntimeError("; ".join(e.toString() for e in self.view.errors()))
        self.view.visibleChanged.connect(self.visibility)
        self.bridge.saveRequested.connect(self.save)
        self.bridge.load(0)

    def save(self):
        from PySide6 import QtWidgets

        self.bridge.step(0)
        filename, _ = QtWidgets.QFileDialog.getSaveFileName(
            None, "保存动态演示画面", "动态演示.png", "PNG (*.png)"
        )
        if filename and not self.view.grabWindow().save(filename):
            self.bridge._status = "画面保存失败，请检查目录写入权限"
            self.bridge.changed.emit()

    def visibility(self, visible):
        if not visible and isValid(self.bridge):
            self.bridge._playing = False
            self.bridge.changed.emit()

    def show(self):
        self.view.show()
        self.view.raise_()
        self.view.requestActivate()

    def close(self):
        self.bridge.timer.stop()
        self.view.close()
        self.bridge.pool.waitForDone()
