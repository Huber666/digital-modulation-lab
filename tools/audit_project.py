"""完整可重放验收：所有预设、专项实验、导出和实际 Qt 窗口渲染。"""

import sys
import json
import time
from pathlib import Path
from dataclasses import replace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6 import QtWidgets, QtTest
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
    w.auto.setChecked(False)
    w.controls["frequency_offset"].setValue(100)
    w.run_link()
    assert "频偏" in w.message.text() and not w.busy
    w.set_config(Config(symbol_rate=10, carrier_hz=10000, sps=8, payload_bits=256))
    w.run_link()
    wait()
    assert w.result.config.symbol_rate == 10
    w.set_config(Config(symbol_rate=1000, carrier_hz=100, snr_db=0, payload_bits=256))
    w.run_link()
    wait()
    assert not w.result.metrics["bandpass_valid"]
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
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    w.close()
    print("AUDIT_COMPLETE", flush=True)


if __name__ == "__main__":
    run()
