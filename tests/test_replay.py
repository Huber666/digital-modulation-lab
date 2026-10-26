"""回放数据必须与接收处理节点、比特索引和场景坐标一致。"""

import time
import numpy as np
import pytest
from PySide6 import QtWidgets
from modlab.core import Config, interpolate
from modlab.replay import prepare_replay, ReplayBridge


@pytest.mark.parametrize(
    "family,order", [("ASK", 2), ("ASK", 8), ("PSK", 8), ("QAM", 16), ("QAM", 64)]
)
@pytest.mark.parametrize("pulse", ["RRC", "RC", "Rect"])
def test_replay_input_indices_and_scale(family, order, pulse):
    c = Config(family=family, order=order, pulse=pulse, payload_bits=257)
    d = prepare_replay(c)
    b, a = d["before"], d["after"]
    assert np.array_equal(b.rx, a.rx)
    assert np.array_equal(b.payload, a.payload)
    assert d["count"] == int(np.ceil(257 / np.log2(order)))
    assert d["indices"][0] == c.guard_symbols + c.pilot_symbols
    for r in (a, b):
        assert not r.config.equalizer
        np.testing.assert_allclose(
            interpolate(r.matched, r.sample_positions[d["indices"]]),
            r.samples[d["indices"]],
        )
        assert np.max(abs(r.samples[d["indices"]].real)) < d["amplitude"]
        assert np.max(abs(r.samples[d["indices"]].imag)) < d["amplitude"]


def test_sync_demo_and_reproducibility():
    c = Config(
        frequency_offset=12.5,
        phase_offset=38,
        timing_offset=0.37,
        noise_mode="Eb/N0",
        snr_db=20,
    )
    d, e = prepare_replay(c), prepare_replay(c)
    assert d["before"].metrics["ber"] > 0.4
    assert d["after"].metrics["ber"] == 0
    assert abs(d["after"].metrics["frequency_est_hz"] - 12.5) < 0.1
    assert abs(d["after"].metrics["timing_est_symbols"] - 0.37) < 0.02
    np.testing.assert_array_equal(d["after"].samples, e["after"].samples)


def test_marker_readout_timeline_and_end_behavior():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    b = ReplayBridge(Config(payload_bits=257))
    b.loaded(prepare_replay(b.config))
    for index in (0, 31, b.count - 1):
        b.seek(index)
        for name in ("before", "after"):
            r = b.data[name]
            v = r.samples[b.data["indices"][index]]
            p = b.marker(name)
            assert np.isclose(p.x(), v.real / b.amplitude * 150)
            assert np.isclose(p.y(), v.imag / b.amplitude * 150)
            left, right = b.window()
            assert np.isclose(p.z(), (index - left) / (right - left) * 320 - 160)
            vertex = b.vertices(r)[(index - left) * r.config.sps]
            np.testing.assert_allclose(vertex, [p.x(), p.y(), p.z()], atol=2e-5)
        assert f"符号 {index + 1} /" in b.readout
    assert "发送 0 " in b.readout or "发送 1 " in b.readout
    b.seek(-10)
    assert b.index == 0
    b.seek(b.count + 1)
    assert b.index == b.count - 1
    b.setLoop(False)
    b.seek(b.count - 2)
    b.toggle()
    b.setSpeed(128)
    b._last = time.monotonic() - 0.2
    b.tick()
    assert b.index == b.count - 1 and not b.playing
    b.setLoop(True)
    b.seek(b.count - 2)
    b._playing = True
    b._last = time.monotonic() - 0.2
    b.tick()
    assert b.index == 0 and b.playing
    b.step(1)
    assert b.index == 1 and not b.playing
    b.timer.stop()
    app.processEvents()
