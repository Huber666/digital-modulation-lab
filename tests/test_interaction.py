"""真实 Qt 画布的曲线浏览、数据读数和导出状态回归。"""

import gc

import numpy as np
import pytest
from matplotlib.backend_bases import MouseEvent
from PySide6 import QtCore, QtTest, QtWidgets

from modlab import plots
from modlab.core import Config, simulate
from modlab.gui import STYLE
from modlab.plot_panel import PlotPanel


def test_narrow_passband_spectrum_resolves_ook_carrier():
    cfg = Config(family="ASK", order=2, carrier_hz=10000, symbol_rate=10,
                 sps=8, payload_bits=256, noiseless=True)
    result = simulate(cfg)
    fig = plots.figure()
    plots.draw_spectrum(fig, result)
    f, db = fig.axes[1].lines[0].get_data()
    spacing = f[1] - f[0]
    assert spacing <= cfg.symbol_rate / 16
    for center in (-cfg.carrier_hz, cfg.carrier_hz):
        inside = abs(f - center) < result.metrics["bandwidth_hz"] / 2
        peak = f[inside][np.argmax(db[inside])]
        assert abs(peak - center) <= spacing


@pytest.fixture(scope="module")
def app():
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield application
    # 先回收 Matplotlib 回调环，再释放 Qt 应用，避免解释器退出时倒序析构。
    gc.collect()
    application.closeAllWindows()
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
    application.processEvents()


@pytest.fixture
def panel(app):
    panel = PlotPanel()
    panel.setStyleSheet(STYLE)
    panel.resize(1000, 700)
    panel.show()
    a, b = panel.fig.subplots(1, 2)
    a.plot([0, 1, 2, 3], [1, 2, 4, 8], label="已知曲线")
    a.set(xlabel="时间 / s", ylabel="幅度", title="线性曲线")
    b.semilogy([0, 1, 2], [1, 0.1, 0.01], label="对数曲线")
    b.set_title("对数曲线")
    panel.on_plot_updated()
    panel.canvas.draw()
    app.processEvents()
    yield panel
    panel.close()
    panel.fig.clear()
    panel.deleteLater()
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
    app.processEvents()


def event(panel, ax, name, xy, **kwargs):
    x, y = ax.transData.transform(xy)
    return MouseEvent(name, panel.canvas, x, y, **kwargs)


def test_wheel_axes_and_history(panel):
    ax = panel.fig.axes[0]
    old = ax.get_xlim(), ax.get_ylim()
    e = event(panel, ax, "scroll_event", (1, 2), button="up", step=1, key="x")
    panel.canvas.callbacks.process("scroll_event", e)
    assert np.isclose(np.ptp(ax.get_xlim()), 0.8 * np.ptp(old[0]))
    assert np.allclose(ax.get_ylim(), old[1])
    panel.toolbar.back()
    assert np.allclose(ax.get_xlim(), old[0])
    panel.toolbar.forward()
    assert np.isclose(np.ptp(ax.get_xlim()), 0.8 * np.ptp(old[0]))
    panel.reset_view()
    assert np.allclose(ax.get_xlim(), old[0])


def test_log_wheel_preserves_anchor(panel):
    ax = panel.fig.axes[1]
    old = np.log10(ax.get_ylim())
    e = event(panel, ax, "scroll_event", (1, 0.1), button="up", step=2, key="y")
    panel.on_scroll(e)
    new = np.log10(ax.get_ylim())
    assert min(ax.get_ylim()) > 0
    assert np.isclose(np.ptp(new), np.ptp(old) * 0.8**2)
    fraction_before = (np.log10(e.ydata) - old[0]) / np.ptp(old)
    assert np.isclose((np.log10(e.ydata) - new[0]) / np.ptp(new), fraction_before)


def test_hover_actual_data(panel):
    ax = panel.fig.axes[0]
    e = event(panel, ax, "motion_notify_event", (1, 2))
    panel.on_motion(e)
    assert "已知曲线" in panel.readout.text()
    assert "= 1" in panel.readout.text() and "= 2" in panel.readout.text()
    assert panel._annotations[ax].get_visible()
    panel.clear_hover()
    assert not panel._annotations[ax].get_visible()


def test_qt_drag_pan(panel, app):
    ax = panel.fig.axes[0]
    old = ax.get_xlim()
    x, y = ax.transData.transform((1, 2))
    start = QtCore.QPoint(round(x), round(panel.canvas.height() - y))
    end = start + QtCore.QPoint(40, 0)
    QtTest.QTest.mousePress(panel.canvas, QtCore.Qt.MouseButton.LeftButton, pos=start)
    QtTest.QTest.mouseMove(panel.canvas, end)
    QtTest.QTest.mouseRelease(panel.canvas, QtCore.Qt.MouseButton.LeftButton, pos=end)
    app.processEvents()
    assert not np.allclose(ax.get_xlim(), old)
    assert panel._press is None


def test_rectangle_zoom(panel, app):
    panel.set_mode("zoom")
    ax = panel.fig.axes[0]
    old = ax.get_xlim()
    x0, y0 = ax.transData.transform((0.5, 2))
    x1, y1 = ax.transData.transform((2, 6))
    start = QtCore.QPoint(round(x0), round(panel.canvas.height() - y0))
    end = QtCore.QPoint(round(x1), round(panel.canvas.height() - y1))
    QtTest.QTest.mousePress(panel.canvas, QtCore.Qt.MouseButton.LeftButton, pos=start)
    QtTest.QTest.mouseMove(panel.canvas, end)
    QtTest.QTest.mouseRelease(panel.canvas, QtCore.Qt.MouseButton.LeftButton, pos=end)
    app.processEvents()
    assert np.ptp(ax.get_xlim()) < np.ptp(old)


def test_focus_export_and_refresh(panel, tmp_path):
    a, b = panel.fig.axes
    initial = a.get_xlim()
    panel.toggle_focus(a)
    assert a.get_visible() and not b.get_visible()
    a.set_xlim(0.7, 1.4)
    with panel.full_view():
        assert a.get_visible() and b.get_visible()
        assert np.allclose(a.get_xlim(), initial)
    assert panel._focused is a and not b.get_visible()
    assert np.allclose(a.get_xlim(), (0.7, 1.4))
    panel.save_full(tmp_path / "complete")
    assert (tmp_path / "complete.png").stat().st_size > 10000
    assert (tmp_path / "complete.svg").stat().st_size > 10000
    assert panel._focused is a and not b.get_visible()
    plots.axes_grid(panel.fig)
    panel.on_plot_updated()
    panel.canvas.draw()
    assert panel._focused is None and len(panel._axes) == 4
    assert panel.fig.get_layout_engine() is not None


def test_double_click_toggle(panel, app):
    ax = panel.fig.axes[0]
    e = event(panel, ax, "button_press_event", (1, 2), button=1, dblclick=True)
    panel.canvas.callbacks.process("button_press_event", e)
    assert panel._focused is ax
    assert panel._press is None
    panel.canvas.draw()
    e = event(panel, ax, "button_press_event", (1, 2), button=1, dblclick=True)
    panel.canvas.callbacks.process("button_press_event", e)
    assert panel._focused is None
    assert all(a.get_visible() for a in panel.fig.axes)


def test_scatter_readout_and_ignored_explanations(panel):
    plots.axes_grid(panel.fig)
    a, b, c, d = panel.fig.axes
    a.scatter([0.1, 0.2], [0.3, 0.4], label="接收样本")
    d.axis("off")
    panel.on_plot_updated()
    panel.canvas.draw()
    panel.on_motion(event(panel, a, "motion_notify_event", (0.2, 0.4)))
    assert "接收样本" in panel.readout.text()
    assert d not in panel._axes and panel.axes_combo.count() == 3


def test_focus_external_legend_fits_after_resize(panel, app):
    ax = panel.fig.axes[0]
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2))
    panel.toggle_focus(ax)
    panel.resize(820, 540)
    app.processEvents()
    panel.canvas.draw()
    box = ax.get_tightbbox(panel.canvas.get_renderer())
    assert box.y0 >= 5 and box.x0 >= 5
    assert box.x1 <= panel.fig.bbox.width - 5
    assert box.y1 <= panel.fig.bbox.height - 5
