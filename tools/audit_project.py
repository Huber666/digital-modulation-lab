"""完整可重放验收：所有预设、专项实验、导出和实际 Qt 窗口渲染。"""

import sys
import json
import time
from pathlib import Path
from dataclasses import asdict, replace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6 import QtWidgets, QtTest, QtCore
from matplotlib.backend_bases import MouseEvent
import numpy as np
from modlab.gui import MainWindow, PRESETS
from modlab.core import Config


def run():
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "_qa_render/audit")
    target.mkdir(parents=True, exist_ok=True)
    app = QtWidgets.QApplication([])
    app.setStyle("Fusion")
    w = MainWindow()
    w.show()

    def wait():
        start = time.monotonic()
        while w.busy or w.result is None:
            app.processEvents()
            time.sleep(0.01)
            if time.monotonic() - start > 120:
                raise TimeoutError(w.message.text())
        QtTest.QTest.qWait(150)

    QtTest.QTest.qWait(200)
    wait()
    # 外部 JSON 不能隐式改变类型、截断种子或舍入参数；拒绝时保留当前设置。
    for changes in ({"crc": "false"}, {"seed": 2**32 - 1}, {"rolloff": 0.351}):
        baseline = w.config()
        candidate = target / "invalid_config.json"
        candidate.write_text(
            json.dumps({**asdict(baseline), **changes}), encoding="utf-8"
        )
        with patch.object(
            QtWidgets.QFileDialog,
            "getOpenFileName",
            return_value=(str(candidate), "JSON"),
        ):
            w.load_config()
        assert "读取失败" in w.message.text() and w.config() == baseline
    # 当前控件即使无效，仍能读取一份合法配置恢复。
    w.auto.setChecked(False)
    w.controls["frequency_offset"].setValue(100)
    valid = target / "valid_config.json"
    valid.write_text(json.dumps(asdict(Config())), encoding="utf-8")
    with patch.object(
        QtWidgets.QFileDialog, "getOpenFileName", return_value=(str(valid), "JSON")
    ):
        w.load_config()
    wait()
    assert w.config() == Config() and w.result.config == Config()
    w.auto.setChecked(True)
    # 展开实际 Qt 下拉弹层，保存正常与选中项目的对比度证据。
    for combo, name in [(w.controls["family"], "family"), (w.preset, "preset")]:
        combo.showPopup()
        QtTest.QTest.qWait(150)
        combo.view().window().grab().save(str(target / f"dropdown_{name}.png"))
        combo.hidePopup()
    # 使用与界面相同的回调验证滚轮、读数、单图、完整导出及刷新。
    panel = w.link_panel
    panel.canvas.draw()
    ax = panel._axes[0]
    home = ax.get_xlim()
    line = ax.lines[0]
    x, y = line.get_xdata(orig=False), line.get_ydata(orig=False)
    mid = len(x) // 2
    px, py = ax.transData.transform((x[mid], y[mid]))
    hover = MouseEvent("motion_notify_event", panel.canvas, px, py)
    panel.on_motion(hover)
    assert "光标坐标" not in panel.readout.text()
    assert any(v.get_visible() for v in panel._annotations.values())
    w.grab().save(str(target / "hover.png"))
    scroll = MouseEvent(
        "scroll_event", panel.canvas, px, py, button="up", step=2, key="x"
    )
    panel.on_scroll(scroll)
    assert np.isclose(np.ptp(ax.get_xlim()), np.ptp(home) * 0.8**2)
    panel.toggle_focus(ax)
    panel.canvas.draw()
    assert sum(a.get_visible() for a in panel.fig.axes) == 1
    w.grab().save(str(target / "single_view.png"))
    zoomed = ax.get_xlim()
    w.export_to(target / "focused_export")
    assert panel._focused is ax and np.allclose(ax.get_xlim(), zoomed)
    panel.reset_view()
    assert all(a.get_visible() for a in panel.fig.axes)
    assert np.allclose(ax.get_xlim(), home)
    assert (Path(__file__).resolve().parents[1] / "docs" / "使用手册.html").exists()
    records = []
    for i, (name, changes) in enumerate(PRESETS.items()):
        c = replace(Config(), **changes)
        w.set_config(c)
        w.run_link()
        wait()
        assert w.result.config == c, (name, "configuration mismatch")
        assert w.result.metrics["bits"] == c.payload_bits
        assert w.run_btn.isEnabled() and w.export_btn.isEnabled()
        records.append({"preset": name, **w.result.metrics})
        print(
            json.dumps(
                {
                    "preset": name,
                    "ber": w.result.metrics["ber"],
                    "evm": w.result.metrics["evm_percent"],
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        if i in (0, 6, 8):
            w.tabs.setCurrentIndex(0)
            QtTest.QTest.qWait(100)
            w.grab().save(str(target / f"preset_{i}.png"))
    w.set_config(Config())
    w.run_link()
    wait()
    for tab, name in [(0, "link"), (1, "spectrum"), (2, "frame")]:
        w.tabs.setCurrentIndex(tab)
        QtTest.QTest.qWait(100)
        w.grab().save(str(target / (name + "_desktop.png")))
    w.tabs.setCurrentIndex(3)
    for index in range(7):
        w.exp_combo.setCurrentIndex(index)
        w.run_experiment()
        wait()
        assert w.experiment_kind == "exp" + str(index), (index, w.message.text())
        assert len(w.exp_panel._axes) > 0
        w.exp_panel.fig.savefig(target / f"experiment_{index}.png", dpi=130)
        w.grab().save(str(target / f"experiment_{index}_desktop.png"))
        exported = w.export_to(target / f"export_{index}")
        metrics = json.loads((exported / "metrics.json").read_text(encoding="utf-8"))
        assert metrics == w.result.metrics
        if index == 0:
            (target / "ber_results.json").write_text(
                json.dumps(w.experiment_data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        print(
            json.dumps({"experiment": index, "exported": True}, ensure_ascii=False),
            flush=True,
        )
    # 点击方式验证自动参数更新，并在忙时修改参数，检查排队刷新。
    w.tabs.setCurrentIndex(0)
    w.controls["snr_db"].setValue(6)
    start = time.monotonic()
    while w.result.config.snr_db != 6 or w.busy:
        app.processEvents()
        time.sleep(0.01)
        assert time.monotonic() - start < 30
    assert w.result.metrics["evm_percent"] > 10
    w.run_link()
    w.controls["snr_db"].setValue(8)
    start = time.monotonic()
    while w.result.config.snr_db != 8 or w.busy:
        app.processEvents()
        time.sleep(0.01)
        assert time.monotonic() - start < 30
    # 运行与取消长实验，取消后仍可重新运行链路。
    w.tabs.setCurrentIndex(3)
    w.exp_combo.setCurrentIndex(0)
    w.run_experiment()
    w.cancel_task()
    wait()
    assert "取消" in w.message.text()
    w.set_config(Config())
    w.run_link()
    wait()
    # 小窗口和无效输入反馈，不应清空已有结果或导致界面崩溃。
    w.resize(1120, 760)
    w.tabs.setCurrentIndex(0)
    QtTest.QTest.qWait(150)
    w.grab().save(str(target / "compact.png"))
    panel.axes_combo.setCurrentIndex(2)
    QtTest.QTest.mouseClick(panel.focus_btn, QtCore.Qt.MouseButton.LeftButton)
    panel.canvas.draw()
    w.grab().save(str(target / "compact_single.png"))
    assert panel._focused is panel._axes[2]
    QtTest.QTest.mouseClick(panel.reset_btn, QtCore.Qt.MouseButton.LeftButton)
    w.auto.setChecked(False)
    w.controls["frequency_offset"].setValue(100)
    w.run_link()
    assert "频偏" in w.message.text() and not w.busy
    w.set_config(Config(symbol_rate=10, carrier_hz=10000, sps=8, payload_bits=256))
    w.run_link()
    wait()
    assert w.result.config.symbol_rate == 10
    w.set_config(Config(order=64, payload_bits=257, crc=False, noiseless=True))
    w.run_link()
    wait()
    w.tabs.setCurrentIndex(2)
    QtTest.QTest.qWait(150)
    assert w.result.metrics["errors"] == 0
    assert w.metric_labels["crc"].text() == "关闭"
    assert all("CRC" not in v.get_label() for v in w.frame_panel.fig.axes[2].containers)
    w.frame_panel.canvas.draw()
    renderer = w.frame_panel.canvas.get_renderer()
    frame_ax = w.frame_panel.fig.axes[2]
    legend_box = frame_ax.get_legend().get_window_extent(renderer)
    xlabel_box = frame_ax.xaxis.label.get_window_extent(renderer)
    assert legend_box.y1 < xlabel_box.y0
    for text in w.frame_panel.fig.axes[3].texts:
        box = text.get_window_extent(renderer)
        assert box.y0 >= 0 and box.y1 <= w.frame_panel.fig.bbox.height
    w.grab().save(str(target / "short_frame_crc_off.png"))
    w.tabs.setCurrentIndex(0)
    QtTest.QTest.qWait(150)
    assert (
        len(w.link_panel.fig.axes[3].lines) == 35
    )  # 34 个有效负载眼图轨迹 + 判决虚线。
    w.grab().save(str(target / "short_frame_eye.png"))
    w.set_config(Config(symbol_rate=1000, carrier_hz=100, snr_db=0, payload_bits=256))
    w.run_link()
    wait()
    assert not w.result.metrics["bandpass_valid"]
    # 自定义幅度曲线必须与标准 OOK 分组，CSV 保留原始幅度定义。
    w.set_config(Config(family="ASK", order=2, ask_levels="1,2"))
    w.run_link()
    wait()
    w.tabs.setCurrentIndex(3)
    w.exp_combo.setCurrentIndex(0)
    w.run_experiment()
    wait()
    rows = w.experiment_data
    names = set(row["name"] for row in rows)
    assert len(names) == 6
    assert all(sum(row["name"] == name for row in rows) == 10 for name in names)
    assert len(w.exp_panel.fig.axes[0].get_legend().get_texts()) == 6
    w.resize(1460, 940)
    QtTest.QTest.qWait(200)
    w.grab().save(str(target / "custom_ask_ber.png"))
    w.resize(1120, 760)
    QtTest.QTest.qWait(200)
    w.grab().save(str(target / "custom_ask_ber_compact.png"))
    custom_export = w.export_to(target / "custom_ask_export")
    import csv

    with (custom_export / "experiment/ber.csv").open(
        encoding="utf-8-sig", newline=""
    ) as f:
        exported_rows = list(csv.DictReader(f))
    assert len(exported_rows) == 60
    custom_rows = [row for row in exported_rows if "自定义幅度" in row["name"]]
    assert len(custom_rows) == 10 and all(
        row["ask_levels"] == "1,2" for row in custom_rows
    )
    (target / "preset_metrics.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (target / "summary.json").write_text(
        json.dumps(
            {
                "presets": len(records),
                "experiments": 7,
                "export_validation": True,
                "boundary_validation": True,
                "curve_interaction_validation": True,
                "focused_export_validation": True,
                "dropdown_popup_rendered": True,
                "config_import_validation": True,
                "custom_ask_ber_export_validation": True,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    w.close()
    print("AUDIT_COMPLETE", flush=True)


if __name__ == "__main__":
    run()
