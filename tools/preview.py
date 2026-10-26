"""直接渲染实际 Qt 窗口与各图表，供布局审查。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6 import QtWidgets, QtTest
from modlab.gui import MainWindow

app = QtWidgets.QApplication([])
app.setStyle("Fusion")
w = MainWindow()
w.show()
for _ in range(600):
    QtTest.QTest.qWait(50)
    if w.result is not None and not w.busy:
        break
else:
    raise RuntimeError(w.message.text())
path = Path("_qa_render")
path.mkdir(exist_ok=True)
w.grab().save(str(path / "desktop.png"))
for i, name in [(0, "link"), (1, "spectrum")]:
    w.tabs.setCurrentIndex(i)
    QtTest.QTest.qWait(300)
    w.grab().save(str(path / (name + ".png")))
    [w.link_panel, w.spectrum_panel][i].fig.savefig(
        path / (name + "_chart.png"), dpi=150
    )
print(w.message.text(), flush=True)
w.close()
