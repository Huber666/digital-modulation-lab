"""Qt 桌面交互界面。所有计算在工作线程运行，主界面持续响应。"""

from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path
import csv
import json
import sys
import traceback
import os

os.environ.setdefault("QSG_RENDER_LOOP", "basic")
from PySide6 import QtCore, QtGui, QtWidgets
import numpy as np
from .core import Config, simulate, export_result
from . import plots, experiments
from .plot_panel import PlotPanel

STYLE = """
QWidget {font-family:"Microsoft YaHei UI";font-size:12px;color:#233c55;}
QMainWindow {background:#edf2f7;}
QFrame#hero {background:#142c44;border-radius:12px;}
QLabel#brand {color:#6ad3d0;font-size:11px;font-weight:700;}
QLabel#title {color:white;font-size:23px;font-weight:700;}
QLabel#subtitle {color:#b8c9da;font-size:11px;}
QLabel#section {font-size:13px;font-weight:700;}
QFrame#card {background:white;border:1px solid #dfe7ee;border-radius:9px;}
QLabel#metricName {color:#697e91;font-size:11px;}
QLabel#metricValue {color:#087f8c;font-size:23px;font-weight:700;}
QLabel#metricDetail {color:#7b8b9e;font-size:10px;}
QTabWidget::pane {border:1px solid #dce5ee;background:white;border-radius:8px;}
QTabBar::tab {padding:10px 17px;background:#e6edf3;color:#657c92;border:none;margin-right:3px;}
QTabBar::tab:selected {background:white;color:#087f8c;font-weight:700;border-bottom:3px solid #087f8c;}
QTabWidget#controls QTabBar::tab {padding:8px 9px;font-size:11px;}
QPushButton {background:white;border:1px solid #cbd9e4;border-radius:6px;padding:7px 11px;}
QPushButton:hover {background:#eaf6f6;border-color:#339ba4;}
QPushButton:disabled {color:#a1afbc;background:#edf1f5;}
QPushButton#primary {background:#087f8c;color:white;border:none;font-weight:700;padding:9px 15px;}
QPushButton#primary:hover {background:#096d78;}
QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit {background:#f6f9fc;border:1px solid #d4dfe9;border-radius:5px;min-height:27px;padding:1px 6px;}
QComboBox QAbstractItemView {background:#ffffff;color:#18334e;selection-background-color:#087f8c;selection-color:#ffffff;border:1px solid #b6ccd9;outline:0;padding:4px;}
QComboBox QAbstractItemView::item {min-height:30px;padding:4px 9px;color:#18334e;background:#ffffff;}
QComboBox QAbstractItemView::item:selected,QComboBox QAbstractItemView::item:hover {background:#087f8c;color:#ffffff;}
QMenu {background:#ffffff;color:#18334e;border:1px solid #b6ccd9;padding:5px;}
QMenu::item {padding:7px 16px;}
QMenu::item:selected {background:#087f8c;color:#ffffff;}
QToolTip {background:#18334e;color:#ffffff;border:1px solid #53738f;padding:7px;}
QCheckBox {spacing:7px;padding:4px 0;}
QScrollArea {border:none;background:white;}
QScrollArea > QWidget > QWidget {background:white;}
QToolBar {border:none;background:white;}
QProgressBar {border:1px solid #d9e4ec;border-radius:3px;background:#edf3f7;height:8px;text-align:center;}
QProgressBar::chunk {background:#25a7ab;}
QStatusBar {color:#647d92;background:#e7eef4;}
"""

PRESETS = {
    "16-QAM · 标准链路": {},
    "OOK · 幅度判决": dict(family="ASK", order=2, snr_db=5),
    "8-PSK · 相位映射": dict(family="PSK", order=8, snr_db=7, phase_deg=22.5),
    "64-QAM · 密集星座": dict(order=64, snr_db=9),
    "带限信道 · 码间串扰": dict(
        family="PSK",
        order=4,
        channel="Bandlimited",
        cutoff_hz=180,
        snr_db=24,
        noise_mode="Eb/N0",
    ),
    "载波与定时 · 同步前": dict(
        frequency_offset=12.5,
        phase_offset=38,
        timing_offset=0.37,
        snr_db=20,
        noise_mode="Eb/N0",
    ),
    "载波与定时 · 同步后": dict(
        frequency_offset=12.5,
        phase_offset=38,
        timing_offset=0.37,
        snr_db=20,
        noise_mode="Eb/N0",
        synchronize=True,
    ),
    "两径衰落 · 均衡前": dict(
        channel="Multipath",
        echo_gain=0.65,
        echo_delay=1,
        echo_phase=40,
        snr_db=24,
        noise_mode="Eb/N0",
        synchronize=True,
    ),
    "两径衰落 · 均衡后": dict(
        channel="Multipath",
        echo_gain=0.65,
        echo_delay=1,
        echo_phase=40,
        snr_db=24,
        noise_mode="Eb/N0",
        synchronize=True,
        equalizer=True,
    ),
    "相位噪声 · 星座旋转": dict(phase_noise_deg=3, snr_db=22, noise_mode="Eb/N0"),
}


class Signals(QtCore.QObject):
    done = QtCore.Signal(str, object)
    failed = QtCore.Signal(str, str)
    progress = QtCore.Signal(int, str)


class Task(QtCore.QRunnable):
    def __init__(self, kind, func):
        super().__init__()
        self.kind = kind
        self.func = func
        self.signals = Signals()
        self.cancelled = False

    @QtCore.Slot()
    def run(self):
        try:
            self.signals.done.emit(
                self.kind, self.func(self.signals.progress.emit, lambda: self.cancelled)
            )
        except Exception:
            self.signals.failed.emit(self.kind, traceback.format_exc())


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("通信原理 · 数字调制实验室")
        self.resize(1460, 940)
        self.setMinimumSize(1120, 760)
        self.setStyleSheet(STYLE)
        self.result = None
        self.experiment_data = None
        self.experiment_kind = None
        self.busy = False
        self.pending = False
        self.controls = {}
        self.task = None
        self.pool = QtCore.QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.debounce = QtCore.QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(450)
        self.debounce.timeout.connect(self.run_link)
        base = QtWidgets.QWidget()
        self.setCentralWidget(base)
        outer = QtWidgets.QVBoxLayout(base)
        outer.setContentsMargins(18, 16, 18, 10)
        outer.setSpacing(12)
        hero = QtWidgets.QFrame()
        hero.setObjectName("hero")
        hl = QtWidgets.QHBoxLayout(hero)
        hl.setContentsMargins(20, 15, 20, 15)
        text = QtWidgets.QVBoxLayout()
        label = QtWidgets.QLabel("通信原理大作业")
        label.setObjectName("title")
        text.addWidget(label)
        subtitle = QtWidgets.QLabel("光电2401 贺博")
        subtitle.setObjectName("subtitle")
        text.addWidget(subtitle)
        hl.addLayout(text)
        hl.addStretch()
        self.preset = QtWidgets.QComboBox()
        self.preset.addItems(PRESETS)
        self.preset.setMinimumWidth(215)
        hl.addWidget(self.preset)
        manual = QtWidgets.QPushButton("使用手册")
        manual.clicked.connect(self.open_manual)
        hl.addWidget(manual)
        self.replay_btn = QtWidgets.QPushButton("动态演示")
        self.replay_btn.clicked.connect(self.open_replay)
        hl.addWidget(self.replay_btn)
        self.export_btn = QtWidgets.QPushButton("导出结果")
        self.export_btn.setObjectName("primary")
        self.export_btn.clicked.connect(self.export_dialog)
        self.export_btn.setEnabled(False)
        hl.addWidget(self.export_btn)
        outer.addWidget(hero)
        cards = QtWidgets.QHBoxLayout()
        self.metric_labels = {}
        for key, title, detail in [
            ("ber", "比特误码率", "负载比特逐位比较"),
            ("evm", "EVM 均方根", "判决输入与发送符号"),
            ("rate", "信息比特率", "不含帧开销的调制速率"),
            ("eff", "频谱效率", "Rb / B"),
            ("crc", "帧校验", "CRC-32"),
        ]:
            card = QtWidgets.QFrame()
            card.setObjectName("card")
            cl = QtWidgets.QVBoxLayout(card)
            cl.setContentsMargins(15, 9, 15, 9)
            name = QtWidgets.QLabel(title)
            name.setObjectName("metricName")
            value = QtWidgets.QLabel("—")
            value.setObjectName("metricValue")
            desc = QtWidgets.QLabel(detail)
            desc.setObjectName("metricDetail")
            cl.addWidget(name)
            cl.addWidget(value)
            cl.addWidget(desc)
            cards.addWidget(card, 1)
            self.metric_labels[key] = value
        outer.addLayout(cards)
        body = QtWidgets.QHBoxLayout()
        body.setSpacing(12)
        outer.addLayout(body, 1)
        left = QtWidgets.QFrame()
        left.setObjectName("card")
        left.setFixedWidth(316)
        ll = QtWidgets.QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 12)
        label = QtWidgets.QLabel("参数控制")
        label.setObjectName("section")
        ll.addWidget(label)
        self.controls_tabs = QtWidgets.QTabWidget()
        self.controls_tabs.setObjectName("controls")
        ll.addWidget(self.controls_tabs, 1)
        forms = []
        for name in ("调制", "信道", "帧与同步"):
            scroll = QtWidgets.QScrollArea()
            scroll.setWidgetResizable(True)
            content = QtWidgets.QWidget()
            form = QtWidgets.QFormLayout(content)
            form.setContentsMargins(7, 12, 7, 10)
            form.setVerticalSpacing(11)
            form.setHorizontalSpacing(9)
            form.setFieldGrowthPolicy(
                QtWidgets.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
            )
            scroll.setWidget(content)
            self.controls_tabs.addTab(scroll, name)
            forms.append(form)
        a, b, c = forms
        self.combo(a, "family", "调制方式", ("ASK", "PSK", "QAM"))
        self.combo(a, "order", "调制阶数", ("4", "16", "64"))
        self.combo(a, "mapping", "比特映射", ("Gray", "Natural"))
        self.number(a, "phase_deg", "映射旋转 / °", -180, 180, 0, 1, 1)
        w = QtWidgets.QLineEdit()
        w.setPlaceholderText("默认等间距")
        w.setToolTip(
            "留空使用 0,1,…,M−1；或输入 M 个递增非负数，用逗号隔开。归一化 Es=1。"
        )
        self.register(a, "ask_levels", "ASK 幅度级别", w, "textChanged")
        self.number(a, "carrier_hz", "载波 / Hz", 100, 10000, 4000, 100)
        self.number(a, "symbol_rate", "符号率 / Baud", 10, 1000, 500, 10)
        self.combo(a, "pulse", "脉冲成型", ("RRC", "RC", "Rect"))
        self.number(a, "rolloff", "滚降系数 α", 0.05, 1, 0.35, 0.05, 2)
        self.combo(a, "sps", "每符号采样点", ("8", "16", "32"))
        self.combo(a, "span", "滤波跨度 / T", ("8", "12", "16"))
        self.note(
            a,
            "RRC：收发各一个根升余弦。RC：单端升余弦，接收直接抽样。Rect：矩形与匹配积分。",
        )
        self.combo(b, "channel", "信道", ("AWGN", "Bandlimited", "Multipath"))
        self.combo(b, "noise_mode", "噪声口径", ("SNR", "Eb/N0"))
        self.number(b, "snr_db", "噪声参数 / dB", 0, 30, 12, 0.5, 1)
        self.check(b, "noiseless", "关闭加性白噪声")
        self.number(b, "cutoff_hz", "低通截止 / Hz", 1, 15000, 400, 20)
        self.number(b, "echo_gain", "回波相对幅度", 0, 0.9, 0.45, 0.05, 2)
        self.number(b, "echo_delay", "回波时延 / T", 0.1, 2, 0.65, 0.05, 2)
        self.number(b, "echo_phase", "回波相位 / °", -180, 180, 55, 5, 1)
        self.check(b, "equalizer", "训练辅助 FIR 均衡")
        self.number(b, "phase_noise_deg", "相噪 / °·符号⁻½", 0, 15, 0, 0.5, 1)
        self.note(
            b,
            "SNR 在信道输出、接收滤波前测量；Eb/N0 以发送 Es=1 标定。两径模型在一帧内保持固定。",
        )
        self.number(
            c, "payload_bits", "负载 / bit", 256, 131072, 8192, 1024, integer=True
        )
        self.number(c, "pilot_symbols", "训练 / 符号", 64, 1024, 256, 64, integer=True)
        self.number(c, "guard_symbols", "两端保护 / 符号", 16, 128, 24, 8, integer=True)
        self.number(c, "seed", "随机种子", 0, 2147483647, 2026, 1, integer=True)
        self.check(c, "crc", "启用 CRC-32", True)
        self.number(c, "frequency_offset", "频偏 / Hz", -150, 150, 0, 1, 2)
        self.number(c, "phase_offset", "接收相偏 / °", -180, 180, 0, 5, 1)
        self.number(c, "timing_offset", "定时偏移 / T", 0, 0.95, 0, 0.01, 2)
        self.check(c, "synchronize", "训练辅助载波与定时同步")
        self.note(
            c,
            "已知帧起点。估计频偏、固定相位与分数定时；不跟踪持续时钟漂移。频偏范围 ±0.15Rs。",
        )
        self.auto = QtWidgets.QCheckBox("修改参数后自动更新")
        self.auto.setChecked(True)
        ll.addWidget(self.auto)
        self.run_btn = QtWidgets.QPushButton("运行当前链路")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(self.run_link)
        ll.addWidget(self.run_btn)
        cfgrow = QtWidgets.QHBoxLayout()
        save = QtWidgets.QPushButton("保存配置")
        load = QtWidgets.QPushButton("读取配置")
        cfgrow.addWidget(save)
        cfgrow.addWidget(load)
        ll.addLayout(cfgrow)
        save.clicked.connect(self.save_config)
        load.clicked.connect(self.load_config)
        self.tabs = QtWidgets.QTabWidget()
        body.addWidget(left)
        body.addWidget(self.tabs, 1)
        self.link_panel = PlotPanel()
        self.spectrum_panel = PlotPanel()
        self.tabs.addTab(self.link_panel, "链路观测")
        self.tabs.addTab(self.spectrum_panel, "频谱与映射")
        self.frame_panel = PlotPanel()
        self.tabs.addTab(self.frame_panel, "比特与帧")
        exp = QtWidgets.QWidget()
        el = QtWidgets.QVBoxLayout(exp)
        el.setContentsMargins(8, 8, 8, 4)
        row = QtWidgets.QHBoxLayout()
        self.exp_combo = QtWidgets.QComboBox()
        self.exp_combo.addItems(
            [
                "误码率综合比较",
                "固定带宽与眼图",
                "载波与定时同步",
                "相位噪声影响",
                "采样定理与成型",
                "调制特征与效率",
                "PSK 跳变与成型",
            ]
        )
        row.addWidget(self.exp_combo, 1)
        self.exp_btn = QtWidgets.QPushButton("运行专项实验")
        self.exp_btn.setObjectName("primary")
        self.exp_btn.clicked.connect(self.run_experiment)
        row.addWidget(self.exp_btn)
        self.cancel_btn = QtWidgets.QPushButton("取消")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel_task)
        row.addWidget(self.cancel_btn)
        el.addLayout(row)
        self.exp_note = QtWidgets.QLabel(
            "选择专项实验，查看条件固定的对比结果。各实验条件随图表和数据一同导出。"
        )
        self.exp_note.setWordWrap(True)
        self.exp_note.setStyleSheet("color:#6c8092;padding:3px;")
        el.addWidget(self.exp_note)
        self.exp_panel = PlotPanel()
        el.addWidget(self.exp_panel, 1)
        self.tabs.addTab(exp, "性能实验")
        ax = self.exp_panel.fig.subplots()
        ax.axis("off")
        ax.text(
            0.5,
            0.58,
            "运行专项实验以获取数据",
            ha="center",
            va="center",
            fontsize=23,
            fontweight="bold",
            color="#858b93",
        )
        ax.text(
            0.5,
            0.44,
            "通讯原理大作业 光电2401 贺博",
            ha="center",
            va="center",
            fontsize=11,
            color="#989ea5",
        )
        self.exp_panel.on_plot_updated()
        # 显式使用白底列表，避免 Windows 深色主题污染下拉菜单。
        for combo in self.findChildren(QtWidgets.QComboBox):
            combo.setView(QtWidgets.QListView())
            palette = combo.view().palette()
            for group in (
                QtGui.QPalette.ColorGroup.Active,
                QtGui.QPalette.ColorGroup.Inactive,
            ):
                palette.setColor(
                    group, QtGui.QPalette.ColorRole.Base, QtGui.QColor("#ffffff")
                )
                palette.setColor(
                    group, QtGui.QPalette.ColorRole.Text, QtGui.QColor("#18334e")
                )
                palette.setColor(
                    group, QtGui.QPalette.ColorRole.Highlight, QtGui.QColor("#087f8c")
                )
                palette.setColor(
                    group,
                    QtGui.QPalette.ColorRole.HighlightedText,
                    QtGui.QColor("#ffffff"),
                )
            combo.view().setPalette(palette)
        footer = QtWidgets.QHBoxLayout()
        self.message = QtWidgets.QLabel("准备计算…")
        self.message.setWordWrap(True)
        footer.addWidget(self.message, 1)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setFixedWidth(170)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        footer.addWidget(self.progress)
        outer.addLayout(footer)
        self.statusBar().showMessage("复基带计算 / 实带通独立高采样率展示 / Es = 1")
        self.preset.currentTextChanged.connect(self.apply_preset)
        self.controls["family"].currentTextChanged.connect(self.family_changed)
        self.set_config(Config())
        QtCore.QTimer.singleShot(100, self.run_link)

    def register(self, form, key, label, widget, signal_name):
        widget.setObjectName(key)
        self.controls[key] = widget
        form.addRow(label, widget)
        getattr(widget, signal_name).connect(self.changed)
        return widget

    def open_manual(self):
        manual = Path(__file__).resolve().parents[1] / "docs" / "使用手册.html"
        if not manual.exists() or not QtGui.QDesktopServices.openUrl(
            QtCore.QUrl.fromLocalFile(str(manual))
        ):
            self.show_error("使用手册打开失败，请在 docs 文件夹中打开使用手册.html。")

    def combo(self, form, key, label, items):
        w = QtWidgets.QComboBox()
        w.addItems(items)
        return self.register(form, key, label, w, "currentTextChanged")

    def number(
        self, form, key, label, low, high, default, step, decimals=0, integer=False
    ):
        w = QtWidgets.QSpinBox() if integer else QtWidgets.QDoubleSpinBox()
        if not integer:
            w.setDecimals(decimals)
        w.setRange(low, high)
        w.setSingleStep(step)
        w.setValue(default)
        return self.register(form, key, label, w, "valueChanged")

    def check(self, form, key, label, default=False):
        w = QtWidgets.QCheckBox(label)
        w.setChecked(default)
        return self.register(form, key, "", w, "toggled")

    def note(self, form, text):
        w = QtWidgets.QLabel(text)
        w.setWordWrap(True)
        w.setStyleSheet("font-size:10px;color:#7890a3;padding:6px 0;")
        form.addRow(w)

    def config(self):
        values = {}
        for key, w in self.controls.items():
            if isinstance(w, QtWidgets.QComboBox):
                values[key] = (
                    int(w.currentText())
                    if key in ("order", "sps", "span")
                    else w.currentText()
                )
            elif isinstance(w, QtWidgets.QCheckBox):
                values[key] = w.isChecked()
            elif isinstance(w, QtWidgets.QLineEdit):
                values[key] = w.text()
            else:
                values[key] = w.value()
        return Config(**values).validate()

    def set_config(self, c):
        for w in self.controls.values():
            w.blockSignals(True)
        self.controls["family"].setCurrentText(c.family)
        order = self.controls["order"]
        order.clear()
        order.addItems(
            [
                str(v)
                for v in {"ASK": (2, 4, 8), "PSK": (2, 4, 8, 16), "QAM": (4, 16, 64)}[
                    c.family
                ]
            ]
        )
        for key, value in asdict(c).items():
            w = self.controls[key]
            if isinstance(w, QtWidgets.QComboBox):
                w.setCurrentText(str(value))
            elif isinstance(w, QtWidgets.QCheckBox):
                w.setChecked(value)
            elif isinstance(w, QtWidgets.QLineEdit):
                w.setText(value)
            else:
                w.setValue(value)
        for w in self.controls.values():
            w.blockSignals(False)
        self.update_enabled()

    def update_enabled(self):
        family = self.controls["family"].currentText()
        channel = self.controls["channel"].currentText()
        self.controls["ask_levels"].setEnabled(family == "ASK")
        self.controls["cutoff_hz"].setEnabled(channel == "Bandlimited")
        for key in ("echo_gain", "echo_delay", "echo_phase"):
            self.controls[key].setEnabled(channel == "Multipath")
        self.controls["rolloff"].setEnabled(
            self.controls["pulse"].currentText() != "Rect"
        )

    def family_changed(self, text):
        order = self.controls["order"]
        old = order.currentText()
        order.blockSignals(True)
        order.clear()
        order.addItems(
            [
                str(v)
                for v in {"ASK": (2, 4, 8), "PSK": (2, 4, 8, 16), "QAM": (4, 16, 64)}[
                    text
                ]
            ]
        )
        if old in [order.itemText(i) for i in range(order.count())]:
            order.setCurrentText(old)
        order.blockSignals(False)
        self.changed()

    def changed(self, *_):
        if not hasattr(self, "auto"):
            return
        self.update_enabled()
        if self.auto.isChecked():
            self.debounce.start()
        else:
            self.message.setText("参数已修改，点击运行刷新结果。")

    def apply_preset(self, name):
        self.set_config(replace(Config(), **PRESETS[name]))
        self.run_link()

    def start(self, kind, func):
        if self.busy:
            return
        self.busy = True
        self.preset.setEnabled(False)
        self.run_btn.setEnabled(False)
        self.exp_btn.setEnabled(False)
        self.export_btn.setEnabled(False)
        self.progress.setValue(0)
        self.cancel_btn.setEnabled(kind != "link")
        self.message.setStyleSheet("color:#526e87;")
        self.message.setText("正在计算，界面可继续操作…")
        self.task = Task(kind, func)
        self.task.signals.done.connect(self.finished)
        self.task.signals.failed.connect(self.failed)
        self.task.signals.progress.connect(self.on_progress)
        self.pool.start(self.task)

    def open_replay(self):
        try:
            from .replay import ReplayWindow

            if not hasattr(self, "replay_window"):
                self.replay_window = ReplayWindow(
                    self.result.config if self.result else self.config()
                )
            elif not self.replay_window.view.isVisible():
                self.replay_window.bridge.config = (
                    self.result.config if self.result else self.config()
                )
                self.replay_window.bridge.load(0)
            self.replay_window.show()
        except Exception as error:
            self.show_error("动态演示打开失败：" + str(error))

    def run_link(self):
        self.debounce.stop()
        if self.busy:
            self.pending = True
            return
        try:
            c = self.config()
        except (ValueError, TypeError) as e:
            self.show_error(str(e))
            return
        self.pending = False
        self.start("link", lambda progress, cancel: simulate(c))

    def run_experiment(self):
        if self.busy:
            return
        try:
            c = self.config()
        except (ValueError, TypeError) as e:
            self.show_error(str(e))
            return
        index = self.exp_combo.currentIndex()
        functions = [
            experiments.ber_sweep,
            experiments.channel_study,
            experiments.sync_study,
            lambda c, p, k: experiments.phase_study(c),
            lambda c, p, k: experiments.sampling_study(c),
            lambda c, p, k: experiments.efficiency_study(c),
            lambda c, p, k: experiments.pulse_study(c),
        ]
        self.running_experiment_config = c
        self.start(
            "exp" + str(index),
            lambda progress, cancel: functions[index](c, progress, cancel),
        )

    def on_progress(self, value, text):
        self.progress.setValue(value)
        self.message.setText(text)

    def reset_busy(self):
        self.busy = False
        self.preset.setEnabled(True)
        self.run_btn.setEnabled(True)
        self.exp_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.export_btn.setEnabled(self.result is not None)

    def finished(self, kind, data):
        self.reset_busy()
        self.progress.setValue(100)
        if kind == "link":
            self.result = data
            self.refresh_link()
        else:
            self.experiment_config = self.running_experiment_config
            self.experiment_kind = kind
            self.experiment_data = data
            funcs = {
                "exp0": plots.draw_ber,
                "exp1": plots.draw_channel,
                "exp2": plots.draw_sync,
                "exp3": plots.draw_phase,
                "exp4": plots.draw_sampling,
                "exp5": plots.draw_efficiency,
                "exp6": plots.draw_pulse,
            }
            funcs[kind](self.exp_panel.fig, data)
            self.exp_panel.on_plot_updated()
            notes = {
                "exp0": "理想匹配抽样 AWGN 基准；每点至少 300 个误码或最多 240000 bit；95% Wilson 区间。",
                "exp1": "QPSK / RRC；固定低通截止 180 Hz；Eb/N0=24 dB；只改变符号率。",
                "exp2": "AWGN；Eb/N0=20 dB；注入 0.025Rs 频偏、38° 相位与 0.37T 定时偏移。",
                "exp3": "AWGN；Eb/N0=22 dB；相位随机游走步长 0、1、3、8°/√符号。",
                "exp4": "单音采样 Fs/f₀ = 1.3、2.2、8；对比矩形、RC、RRC 成型频响。",
                "exp5": "Es=1、相同 Rs 和 α；BER=10⁻³ 的 Eb/N0 门限由解析值或高阶 PSK 最近邻近似计算。",
                "exp6": "QPSK；同一序列、无噪声；矩形相位跳变与 RRC 平滑过渡、PSD、眼图比较。",
            }
            self.exp_note.setText(notes[kind])
            self.message.setText("专项实验完成，可缩放图表或导出数据与图片。")
        if self.pending:
            QtCore.QTimer.singleShot(0, self.run_link)

    def refresh_link(self):
        r = self.result
        m = r.metrics
        self.metric_labels["ber"].setText(f"{m['ber']:.3g}")
        self.metric_labels["evm"].setText(f"{m['evm_percent']:.2f}%")
        self.metric_labels["rate"].setText(f"{m['bit_rate']:,.0f} b/s")
        self.metric_labels["eff"].setText(f"{m['spectral_efficiency']:.2f} b/s/Hz")
        self.metric_labels["crc"].setText(
            "通过" if m["crc_ok"] else ("关闭" if m["crc_ok"] is None else "未通过")
        )
        self.metric_labels["crc"].setStyleSheet(
            "color:" + ("#087f8c" if m["crc_ok"] else "#c27035")
        )
        plots.draw_link(self.link_panel.fig, r)
        plots.draw_spectrum(self.spectrum_panel.fig, r)
        self.link_panel.on_plot_updated()
        self.spectrum_panel.on_plot_updated()
        noise = (
            "无加性噪声"
            if m["n0"] == 0
            else f"SNR {m['sample_snr_db']:.2f} dB / Eb/N0 {m['ebn0_db']:.2f} dB"
        )
        msg = f"{r.config.order}-{r.config.family} · {m['errors']} / {m['bits']} bit 错误 · {noise}"
        if not m["bandpass_valid"]:
            msg += " · 载频低于 B/2，标注带宽内正负频带重叠"
        plots.draw_frame(self.frame_panel.fig, r)
        self.frame_panel.on_plot_updated()
        self.message.setText(msg)
        self.export_btn.setEnabled(True)

    def show_error(self, text):
        self.message.setStyleSheet("color:#bc4359;")
        self.message.setText(text)

    def failed(self, kind, text):
        self.reset_busy()
        self.progress.setValue(0)
        self.show_error(text.strip().splitlines()[-1])
        if "InterruptedError" not in text:
            logs = Path("outputs")
            logs.mkdir(exist_ok=True)
            (logs / "last_error.log").write_text(text, encoding="utf-8")
        if self.pending:
            QtCore.QTimer.singleShot(0, self.run_link)

    def cancel_task(self):
        if self.task:
            self.task.cancelled = True
            self.message.setText("正在停止实验…")

    def save_config(self):
        try:
            c = self.config()
        except ValueError as e:
            self.show_error(str(e))
            return
        filename, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "保存配置", "experiment.json", "JSON (*.json)"
        )
        if filename:
            try:
                Path(filename).write_text(
                    json.dumps(asdict(c), ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                self.message.setText("配置已保存。")
            except OSError as e:
                self.show_error(str(e))

    def load_config(self):
        filename, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "读取配置", "", "JSON (*.json)"
        )
        if filename:
            try:
                c = Config(
                    **json.loads(Path(filename).read_text(encoding="utf-8"))
                ).validate()
                for key, value in asdict(c).items():
                    control = self.controls[key]
                    if isinstance(
                        control, (QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox)
                    ):
                        if not control.minimum() <= value <= control.maximum() or (
                            isinstance(control, QtWidgets.QDoubleSpinBox)
                            and round(value, control.decimals()) != value
                        ):
                            raise ValueError(
                                f"参数 {key} 超出界面范围或小数精度，请调整 JSON 后重新读取"
                            )
                self.set_config(c)
                self.run_link()
            except (OSError, ValueError, TypeError) as e:
                self.show_error("读取失败：" + str(e))

    def export_to(self, path):
        if not self.result:
            raise ValueError("请先运行链路")
        path = export_result(self.result, path)
        for panel, name in [
            (self.link_panel, "link"),
            (self.spectrum_panel, "spectrum"),
            (self.frame_panel, "frame"),
        ]:
            panel.save_full(path / name)
        if self.experiment_data is not None:
            ex = path / "experiment"
            ex.mkdir(exist_ok=True)
            self.exp_panel.save_full(ex / "comparison")
            (ex / "base_config.json").write_text(
                json.dumps(
                    asdict(self.experiment_config), ensure_ascii=False, indent=2
                ),
                encoding="utf-8",
            )
            data = self.experiment_data
            if self.experiment_kind == "exp0":
                with (ex / "ber.csv").open("w", encoding="utf-8-sig", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=list(data[0]))
                    w.writeheader()
                    w.writerows(data)
            elif self.experiment_kind in ("exp1", "exp2", "exp3", "exp6"):
                for i, result in enumerate(data):
                    export_result(result, ex / f"case_{i + 1}")
            elif self.experiment_kind == "exp5":
                with (ex / "efficiency.csv").open(
                    "w", encoding="utf-8-sig", newline=""
                ) as f:
                    w = csv.DictWriter(f, fieldnames=list(data[0]))
                    w.writeheader()
                    w.writerows(data)
            else:
                traces, pulses = data
                for i, tr in enumerate(traces):
                    np.savetxt(
                        ex / f"sampling_{i + 1}.csv",
                        np.c_[tr["t"], tr["reference"], tr["reconstructed"]],
                        delimiter=",",
                        header="time_s,reference,reconstruction",
                        comments="",
                    )
                for p in pulses:
                    np.savetxt(
                        ex / f"pulse_{p['name']}.csv",
                        np.c_[p["f"], p["db"]],
                        delimiter=",",
                        header="frequency_hz,normalized_amplitude_db",
                        comments="",
                    )
        (path / "README.txt").write_text(
            "config.json 保存链路参数；metrics.json 保存指标；bits.csv 为负载逐位比较。\nwaveforms.npz 保存复基带发送、信道输出、接收滤波波形与抽样点。\nexperiment 保存最近一次专项实验及其独立参数。\n零误码表示当前负载的观测结果；BER 专项 CSV 的 ci_high 保存统计上界。\n",
            encoding="utf-8",
        )
        return path

    def export_dialog(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, "选择输出父目录", str(Path.cwd() / "outputs")
        )
        if folder:
            try:
                self.message.setText(
                    "已导出至 "
                    + str(
                        self.export_to(
                            Path(folder) / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                        )
                    )
                )
            except Exception as e:
                self.show_error("导出失败：" + str(e))

    def closeEvent(self, event):
        if self.busy:
            if self.task:
                self.task.cancelled = True
            self.message.setText("正在结束计算，请稍后再次关闭。")
            event.ignore()
        else:
            if hasattr(self, "replay_window"):
                self.replay_window.close()
            event.accept()


def main():
    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("数字调制实验室")
    window = MainWindow()
    window.show()
    return app.exec()
