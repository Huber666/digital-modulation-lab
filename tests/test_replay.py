"""回放数据必须与接收处理节点、比特索引和场景坐标一致。"""

import time
import numpy as np
import pytest
from PySide6 import QtWidgets
from modlab.core import Config, interpolate
from modlab.replay import prepare_replay, ReplayBridge, tube_mesh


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


def test_tube_thickness_gradient_and_degenerate_path():
    points = np.column_stack([np.zeros(5), np.zeros(5), np.arange(5.0)])
    mesh = tube_mesh(points)
    assert mesh.shape == (4 * 6 * 6, 7)
    assert np.isfinite(mesh).all()
    np.testing.assert_allclose(np.linalg.norm(mesh[:, :2], axis=1), 1.6, atol=1e-6)
    np.testing.assert_allclose(mesh[:, 3], 0.25 + 0.75 * mesh[:, 2] / 4)
    assert np.all(mesh[:, 6] == 1)
    assert tube_mesh(np.zeros((2, 3))).shape == (0, 7)
    assert tube_mesh([]).shape == (0, 7)


def test_continuous_cursor_window_and_context_cache():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    b = ReplayBridge(
        Config(payload_bits=257, timing_offset=0.37, frequency_offset=12.5)
    )
    b.loaded(prepare_replay(b.config))
    original = b.data["after"].matched.copy()
    for span in (8, 16, 32):
        b.setSpan(span)
        for pos in (0.0, 7.25, 15.9, 16.1, b.count - 1.0):
            b.seek(int(pos))
            left, right = b.window()
            base = b.wave(b.data["after"])
            decision = b.marker("after")
            readout = b.readout
            b._position = pos
            b.update_frame()
            assert b.window() == (left, right)
            assert b.wave(b.data["after"]) is base
            assert b.marker("after") == decision and b.readout == readout
            result = b.data["after"]
            sample_pos = np.interp(
                pos, np.arange(b.count), result.sample_positions[b.data["indices"]]
            )
            v = interpolate(result.matched, np.array([sample_pos]))[0]
            p = b.afterCursor
            np.testing.assert_allclose(
                [p.x(), p.y()],
                np.array([v.real, v.imag]) / b.amplitude * 150,
                atol=2e-5,
            )
            assert np.isclose(p.z(), (pos - left) / max(1, right - left) * 320 - 160)
            np.testing.assert_allclose(
                b.trail(result)[-1], [p.x(), p.y(), p.z()], atol=2e-5
            )
    b.setSpan(99)
    assert b._span == 32
    b.setSpan(16)
    b.seek(20)
    assert b.window() == (16, 32)
    np.testing.assert_array_equal(original, b.data["after"].matched)
    b.timer.stop()
    app.processEvents()
