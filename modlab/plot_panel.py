"""中文图表操作与数据探查，不改变仿真数据。"""

import time
from contextlib import contextmanager

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.collections import PathCollection
from PySide6 import QtCore, QtWidgets

from . import plots


class PlotPanel(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.fig = plots.figure()
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.canvas.setMinimumSize(430, 220)
        self.canvas.setFocusPolicy(QtCore.Qt.FocusPolicy.ClickFocus)
        # 保留 Matplotlib 的拖拽、框选及历史管理，使用中文可见控件。
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        self.toolbar.hide()
        self._axes = []
        self._home = {}
        self._focused = None
        self._overview = None
        self._annotations = {}
        self._last_hover = 0.0
        self._press = None

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(7, 6, 7, 4)
        layout.setSpacing(5)
        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(5)
        self.reset_btn = self.button(
            bar, "复位", self.reset_view, "恢复全部坐标范围，返回多图总览"
        )
        self.button(bar, "后退", self.toolbar.back, "返回上一次缩放或平移范围")
        self.button(bar, "前进", self.toolbar.forward, "恢复后退前的范围")
        self.pan_btn = self.button(
            bar,
            "拖拽",
            lambda: self.set_mode("pan"),
            "按住左键平移，滚轮始终围绕鼠标缩放",
        )
        self.zoom_btn = self.button(
            bar, "框选", lambda: self.set_mode("zoom"), "左键框选区域放大；右键框选缩小"
        )
        self.pan_btn.setCheckable(True)
        self.zoom_btn.setCheckable(True)
        self.axes_combo = QtWidgets.QComboBox()
        self.axes_combo.setSizeAdjustPolicy(
            QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.axes_combo.setMinimumContentsLength(8)
        self.axes_combo.setMinimumWidth(105)
        self.axes_combo.setMaximumWidth(280)
        self.axes_combo.setToolTip("选择要放大的子图，再点击单图；也可直接双击图内")
        bar.addWidget(self.axes_combo, 1)
        self.focus_btn = self.button(
            bar, "单图", self.toggle_focus, "选中子图单独查看；双击图内也可切换"
        )
        self.button(
            bar,
            "保存视图",
            self.save_view,
            "保存当前缩放与单图状态；顶部导出结果始终保存完整总览",
        )
        layout.addLayout(bar)
        layout.addWidget(self.canvas, 1)
        self.readout = QtWidgets.QLabel("移到曲线或散点附近，读取实际数据点")
        self.readout.setWordWrap(True)
        self.readout.setMinimumWidth(0)
        self.readout.setMinimumHeight(23)
        self.readout.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.readout.setStyleSheet(
            "background:#edf6f7;color:#174c58;padding:4px 8px;border-radius:4px;"
        )
        layout.addWidget(self.readout)
        hint = QtWidgets.QLabel(
            "滚轮缩放 · 左键拖拽 · 双击单图 · X / Y 限定缩放轴 · Esc 返回总览 · R 复位"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#586e83;font-size:11px;padding:1px 3px;")
        layout.addWidget(hint)
        for event, handler in [
            ("scroll_event", self.on_scroll),
            ("motion_notify_event", self.on_motion),
            ("button_press_event", self.on_press),
            ("button_release_event", self.on_release),
            ("figure_leave_event", self.clear_hover),
            ("key_press_event", self.on_key),
            ("resize_event", self.fit_focus),
        ]:
            self.canvas.mpl_connect(event, handler)
        self.set_mode("pan")

    def button(self, layout, text, callback, tooltip):
        button = QtWidgets.QPushButton(text)
        button.setToolTip(tooltip)
        button.setStyleSheet(
            "QPushButton {padding:5px 7px;} QPushButton:checked {background:#d9eeee;border-color:#087f8c;color:#075d67;}"
        )
        button.clicked.connect(callback)
        layout.addWidget(button)
        return button

    def set_mode(self, mode):
        current = str(self.toolbar.mode)
        if current:
            if "pan" in current:
                self.toolbar.pan()
            else:
                self.toolbar.zoom()
        if mode == "pan":
            self.toolbar.pan()
        elif mode == "zoom":
            self.toolbar.zoom()
        self.pan_btn.setChecked(mode == "pan")
        self.zoom_btn.setChecked(mode == "zoom")
        self.clear_hover()

    def on_plot_updated(self):
        """每次重绘后重新登记坐标轴，旧的单图与历史不跨数据保留。"""
        self._axes = [ax for ax in self.fig.axes if ax.axison]
        self._home = {ax: (ax.get_xlim(), ax.get_ylim()) for ax in self._axes}
        self._focused = None
        self._overview = None
        self._annotations = {}
        self._press = None
        self.axes_combo.clear()
        self.axes_combo.addItems(
            [f"{i + 1} · {ax.get_title()}" for i, ax in enumerate(self._axes)]
        )
        self.focus_btn.setText("单图")
        self.focus_btn.setEnabled(bool(self._axes))
        self.toolbar.update()
        self.toolbar.push_current()
        self.readout.setText("移到曲线或散点附近，读取实际数据点")
        self.canvas.draw_idle()

    def clear_hover(self, event=None):
        changed = False
        for annotation in self._annotations.values():
            if annotation.get_visible():
                annotation.set_visible(False)
                changed = True
        if changed:
            self.canvas.draw_idle()
        if event is not None:
            self.readout.setText("移到曲线或散点附近，读取实际数据点")

    @staticmethod
    def scaled_limits(axis, limits, center, factor):
        transform = axis.get_transform()
        bounds = np.asarray(transform.transform(np.asarray(limits)), dtype=float)
        anchor = float(transform.transform(np.asarray([center]))[0])
        result = transform.inverted().transform(anchor + (bounds - anchor) * factor)
        if not np.all(np.isfinite(result)) or result[0] == result[1]:
            return limits
        return tuple(result)

    def on_scroll(self, event):
        ax = event.inaxes
        if ax not in self._axes or event.xdata is None or event.ydata is None:
            return
        if self._press is not None:
            return
        self.clear_hover()
        self.toolbar.push_current()
        factor = 1.25 ** (-float(event.step))
        if event.key != "y":
            ax.set_xlim(
                self.scaled_limits(ax.xaxis, ax.get_xlim(), event.xdata, factor)
            )
        if event.key != "x":
            ax.set_ylim(
                self.scaled_limits(ax.yaxis, ax.get_ylim(), event.ydata, factor)
            )
        self.toolbar.push_current()
        self.canvas.draw_idle()

    def on_press(self, event):
        self.canvas.setFocus()
        self.clear_hover()
        if event.inaxes not in self._axes:
            return
        self.axes_combo.setCurrentIndex(self._axes.index(event.inaxes))
        if event.dblclick:
            # 清除原生工具栏刚建立的拖拽状态，避免双击后残留鼠标捕获。
            if "pan" in str(self.toolbar.mode):
                self.toolbar.release_pan(event)
            elif "zoom" in str(self.toolbar.mode):
                self.toolbar.release_zoom(event)
            self._press = None
            self.toggle_focus(event.inaxes)
        else:
            self._press = (event.x, event.y)

    def on_release(self, event):
        self._press = None

    def toggle_focus(self, ax=None):
        self.clear_hover()
        if self._focused is not None:
            self.restore_overview()
        else:
            if ax is None or isinstance(ax, bool):
                index = self.axes_combo.currentIndex()
                if index < 0:
                    return
                ax = self._axes[index]
            self.canvas.draw()
            self._overview = {
                "engine": self.fig.get_layout_engine(),
                "axes": [
                    (a, a.get_position().frozen(), a.get_visible(), a.get_in_layout())
                    for a in self.fig.axes
                ],
                "texts": [(t, t.get_visible()) for t in self.fig.texts],
            }
            self.fig.set_layout_engine(None)
            for a in self.fig.axes:
                a.set_visible(a is ax)
                a.set_in_layout(False)
            for text in self.fig.texts:
                text.set_visible(False)
            ax.set_position([0.11, 0.14, 0.84, 0.77])
            self._focused = ax
            self.focus_btn.setText("总览")
            self.fit_focus()
        self.toolbar.update()
        self.toolbar.push_current()
        self.canvas.draw_idle()

    def fit_focus(self, event=None):
        """按标题、轴标签和外置图例的真实边界留足单图边距。"""
        ax = self._focused
        if ax is None:
            return
        for _ in range(5):
            self.canvas.draw()
            box = ax.get_tightbbox(self.canvas.get_renderer())
            width, height = self.fig.bbox.width, self.fig.bbox.height
            left = max(0, 12 - box.x0) / width
            right = max(0, box.x1 - width + 12) / width
            bottom = max(0, 12 - box.y0) / height
            top = max(0, box.y1 - height + 12) / height
            if max(left, right, bottom, top) < 0.001:
                break
            position = ax.get_position(original=True)
            ax.set_position(
                [
                    position.x0 + left,
                    position.y0 + bottom,
                    max(0.2, position.width - left - right),
                    max(0.2, position.height - bottom - top),
                ]
            )
        self.canvas.draw_idle()

    def restore_overview(self):
        if self._overview is None:
            return
        for ax, position, visible, in_layout in self._overview["axes"]:
            ax.set_position(position)
            ax.set_visible(visible)
            ax.set_in_layout(in_layout)
        for text, visible in self._overview["texts"]:
            text.set_visible(visible)
        self.fig.set_layout_engine(self._overview["engine"])
        self._overview = None
        self._focused = None
        self.focus_btn.setText("单图")

    def reset_view(self):
        self.clear_hover()
        self.restore_overview()
        for ax, (xlim, ylim) in self._home.items():
            ax.set_xlim(xlim)
            ax.set_ylim(ylim)
        self.toolbar.update()
        self.toolbar.push_current()
        self.canvas.draw_idle()

    def on_key(self, event):
        if event.key in ("r", "home"):
            self.reset_view()
        elif event.key == "escape":
            if self._focused is not None:
                self.toggle_focus()
            self.set_mode("pan")

    def on_motion(self, event):
        ax = event.inaxes
        if self._press is not None or event.buttons or ax not in self._axes:
            self.clear_hover()
            return
        now = time.monotonic()
        if now - self._last_hover < 0.035:
            return
        self._last_hover = now
        nearest = None
        distance = 14.0**2
        candidates = []
        for line in ax.lines:
            if line.get_visible() and line.get_transform() == ax.transData:
                candidates.append(
                    (
                        np.column_stack(
                            (line.get_xdata(orig=False), line.get_ydata(orig=False))
                        ),
                        line.get_gid() or line.get_label(),
                    )
                )
        for collection in ax.collections:
            if isinstance(collection, PathCollection) and collection.get_visible():
                candidates.append(
                    (
                        np.asarray(collection.get_offsets(), dtype=float),
                        collection.get_gid() or collection.get_label(),
                    )
                )
        for points, label in candidates:
            if not len(points):
                continue
            valid = np.all(np.isfinite(points), axis=1)
            if ax.get_xscale() == "log":
                valid &= points[:, 0] > 0
            if ax.get_yscale() == "log":
                valid &= points[:, 1] > 0
            points = points[valid]
            if not len(points):
                continue
            pixel = ax.transData.transform(points)
            d2 = np.sum((pixel - [event.x, event.y]) ** 2, axis=1)
            index = int(np.argmin(d2))
            if d2[index] < distance:
                distance = d2[index]
                nearest = (points[index], label)
        self.clear_hover()
        if nearest is not None:
            point, label = nearest
            label = label if label and not label.startswith("_") else "数据点"
            annotation = self._annotations.get(ax)
            if annotation is None:
                annotation = ax.annotate(
                    "",
                    xy=(0, 0),
                    xytext=(10, 12),
                    textcoords="offset points",
                    fontsize=9,
                    bbox=dict(
                        boxstyle="round,pad=0.4", fc="#18334e", ec="white", alpha=0.96
                    ),
                    color="white",
                    zorder=20,
                )
                annotation.set_in_layout(False)
                self._annotations[ax] = annotation
            annotation.xy = point
            # 根据所在半区向内放置，避免贴近边缘时读数被裁切。
            right = event.x > (ax.bbox.x0 + ax.bbox.x1) / 2
            top = event.y > (ax.bbox.y0 + ax.bbox.y1) / 2
            annotation.set_position((-10 if right else 10, -14 if top else 12))
            annotation.set_ha("right" if right else "left")
            annotation.set_va("top" if top else "bottom")
            annotation.set_text(f"{label}\nx = {point[0]:.6g}   y = {point[1]:.6g}")
            annotation.set_visible(True)
            self.readout.setText(
                f"{label}  |  {ax.get_xlabel() or 'x'} = {point[0]:.6g}  |  {ax.get_ylabel() or 'y'} = {point[1]:.6g}"
            )
        elif event.xdata is not None:
            self.readout.setText(
                f"光标坐标  |  {ax.get_xlabel() or 'x'} = {event.xdata:.6g}  |  {ax.get_ylabel() or 'y'} = {event.ydata:.6g}"
            )
        self.canvas.draw_idle()

    def save_view(self):
        filename, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "保存当前图表视图", "chart.png", "PNG (*.png);;SVG (*.svg)"
        )
        if filename:
            try:
                self.clear_hover()
                self.fig.savefig(filename, dpi=180)
                self.readout.setText("当前视图已保存：" + filename)
            except (OSError, ValueError) as error:
                QtWidgets.QMessageBox.warning(self, "图片保存失败", str(error))

    @contextmanager
    def full_view(self):
        """批量导出总览，同时完整保留用户当前缩放与单图状态。"""
        state = [
            (
                a,
                a.get_xlim(),
                a.get_ylim(),
                a.get_position().frozen(),
                a.get_visible(),
                a.get_in_layout(),
            )
            for a in self.fig.axes
        ]
        engine = self.fig.get_layout_engine()
        texts = [(t, t.get_visible()) for t in self.fig.texts]
        focused, overview = self._focused, self._overview
        self.clear_hover()
        try:
            self.restore_overview()
            for ax, (xlim, ylim) in self._home.items():
                ax.set_xlim(xlim)
                ax.set_ylim(ylim)
            yield
        finally:
            self.fig.set_layout_engine(None)
            for ax, xlim, ylim, position, visible, in_layout in state:
                ax.set_xlim(xlim)
                ax.set_ylim(ylim)
                ax.set_position(position)
                ax.set_visible(visible)
                ax.set_in_layout(in_layout)
            for text, visible in texts:
                text.set_visible(visible)
            self.fig.set_layout_engine(engine)
            self._focused, self._overview = focused, overview
            self.focus_btn.setText("总览" if focused is not None else "单图")
            self.canvas.draw_idle()

    def save_full(self, stem):
        with self.full_view():
            self.fig.savefig(str(stem) + ".png", dpi=180)
            self.fig.savefig(str(stem) + ".svg")
