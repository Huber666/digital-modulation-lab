from dataclasses import replace
import json
import numpy as np
import pytest
from scipy.special import ndtr
from modlab.core import Config, constellation, simulate, ber_theory, export_result
from modlab.experiments import sync_study, channel_study, sampling_study

CASES = [
    ("ASK", 2),
    ("ASK", 4),
    ("ASK", 8),
    ("PSK", 2),
    ("PSK", 4),
    ("PSK", 8),
    ("PSK", 16),
    ("QAM", 4),
    ("QAM", 16),
    ("QAM", 64),
]


def test_rc_before_sync_samples_have_one_gain_correction():
    c = Config(pulse="RC", noiseless=True)
    r = simulate(c)
    first = c.guard_symbols + c.pilot_symbols
    stop = first + c.payload_bits // 4
    np.testing.assert_allclose(r.raw_samples[first:stop], r.symbols[first:stop], atol=1e-12)
    np.testing.assert_allclose(r.raw_samples, r.samples, atol=1e-12)


@pytest.mark.parametrize("pulse,edge", [("RC", 275), ("RRC", 275), ("Rect", 500)])
def test_nominal_band_edges_may_touch(pulse, edge):
    c = Config(pulse=pulse, rolloff=0.1, symbol_rate=500, payload_bits=256)
    for delta, valid in [(-1, False), (0, True), (1, True)]:
        r = simulate(replace(c, carrier_hz=edge + delta))
        assert r.metrics["bandpass_valid"] == valid


@pytest.mark.parametrize("family,order", CASES)
@pytest.mark.parametrize("mapping", ["Gray", "Natural"])
@pytest.mark.parametrize("pulse", ["Rect", "RC", "RRC"])
def test_noiseless_recovery(family, order, mapping, pulse):
    c = Config(
        family=family,
        order=order,
        mapping=mapping,
        pulse=pulse,
        noiseless=True,
        payload_bits=4097,
        phase_deg=23,
    )
    r = simulate(c)
    assert r.metrics["errors"] == 0
    assert r.metrics["crc_ok"]
    assert np.mean(abs(r.points) ** 2) == pytest.approx(1)
    assert np.isfinite(r.samples).all()


@pytest.mark.parametrize("sps", [8, 16, 32])
def test_matched_awgn_matches_theory(sps):
    c = Config(
        family="PSK",
        order=2,
        payload_bits=131072,
        noise_mode="Eb/N0",
        snr_db=4,
        sps=sps,
    )
    r = simulate(c)
    theory = ndtr(-np.sqrt(2 * 10**0.4))
    se = np.sqrt(theory * (1 - theory) / r.metrics["bits"])
    assert abs(r.metrics["ber"] - theory) < 5 * se


@pytest.mark.parametrize("family,order,factor", [("ASK", 2, 1), ("QAM", 4, 2)])
def test_high_snr_ber_matches_closed_form(family, order, factor):
    from math import erfc, sqrt

    db = np.array([0., 8., 14., 16., 18., 20., 24.])
    expected = [0.5 * erfc(sqrt(factor * 10 ** (x / 10) / 2)) for x in db]
    actual = ber_theory(Config(family=family, order=order), db)
    np.testing.assert_allclose(actual, expected, rtol=3e-13, atol=0)


@pytest.mark.parametrize(
    "family,order", [("ASK", 2), ("ASK", 4), ("QAM", 16), ("QAM", 64)]
)
def test_theory_against_independent_montecarlo(family, order):
    c = Config(family=family, order=order)
    rng = np.random.default_rng(739)
    pts = constellation(c)
    k = int(np.log2(order))
    n = 160000
    db = 5
    labels = rng.integers(0, order, n)
    y = pts[labels] + (rng.standard_normal(n) + 1j * rng.standard_normal(n)) / np.sqrt(
        2 * k * 10 ** (db / 10)
    )
    # Independent direct detector, without importing decide.
    detected = np.argmin(abs(y[:, None] - pts[None, :]), axis=1)
    differences = labels ^ detected
    errors = sum(int(v).bit_count() for v in differences)
    theory = float(ber_theory(c, [db])[0])
    se = np.sqrt(theory * (1 - theory) / (n * k))
    assert abs(errors / (n * k) - theory) < 6 * se


@pytest.mark.parametrize("family,order", [("ASK", 4), ("PSK", 8), ("QAM", 16)])
def test_sync_estimates_injected_impairments(family, order):
    before, after = sync_study(Config(family=family, order=order))
    assert before.metrics["ber"] > 0.2
    assert after.metrics["ber"] < 0.002
    assert abs(after.metrics["frequency_est_hz"] - 12.5) < 0.05
    assert abs(after.metrics["timing_est_symbols"] - 0.37) < 0.025
    assert abs(after.metrics["phase_est_deg"] - 38) < 2


def test_equalizer_improves_two_path_channel():
    c = Config(
        channel="Multipath",
        echo_gain=0.65,
        echo_delay=1,
        echo_phase=40,
        snr_db=24,
        noise_mode="Eb/N0",
        synchronize=True,
    )
    before = simulate(c)
    after = simulate(replace(c, equalizer=True))
    assert before.metrics["ber"] > 0.1
    assert after.metrics["ber"] < 0.01
    assert after.metrics["evm_percent"] < before.metrics["evm_percent"] / 2


def test_bandwidth_and_aliasing():
    results = channel_study(Config())
    assert results[0].metrics["ber"] == 0
    assert results[-1].metrics["ber"] > 0.1
    traces, _ = sampling_study(Config())
    assert traces[0]["alias_hz"] == pytest.approx(1200)
    assert traces[0]["rmse"] > 0.5
    assert traces[-1]["rmse"] < 0.02


def test_export_reproducibility_and_crc(tmp_path):
    r = simulate(Config(payload_bits=4099))
    export_result(r, tmp_path)
    config = Config(
        **json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    )
    again = simulate(config)
    assert np.array_equal(again.rx, r.rx)
    bits = np.loadtxt(tmp_path / "bits.csv", delimiter=",", skiprows=1, dtype=int)
    assert np.count_nonzero(bits[:, 1] != bits[:, 2]) == r.metrics["errors"]
    assert len(bits) == 4099
    assert r.metrics == json.loads(
        (tmp_path / "metrics.json").read_text(encoding="utf-8")
    )


@pytest.mark.parametrize(
    "changes",
    [
        dict(order=8),
        dict(snr_db=31),
        dict(frequency_offset=100),
        dict(family="ASK", order=4, ask_levels="0,1,1,3"),
        dict(symbol_rate=0),
        dict(channel="Bandlimited", cutoff_hz=9000),
        dict(payload_bits=1024.5),
        dict(snr_db=float("nan")),
    ],
)
def test_invalid_config(changes):
    with pytest.raises(ValueError):
        replace(Config(), **changes).validate()


@pytest.mark.parametrize("family,order", CASES)
@pytest.mark.parametrize("offset", [-0.12, 0.12])
def test_sync_range_without_knowledge_of_true_offset(family, order, offset):
    c = Config(
        family=family,
        order=order,
        payload_bits=1024,
        frequency_offset=offset * 500,
        phase_offset=-110,
        timing_offset=0.82,
        synchronize=True,
        noise_mode="Eb/N0",
        snr_db=30,
    )
    r = simulate(c)
    assert abs(r.metrics["frequency_est_hz"] - c.frequency_offset) < 0.2
    assert abs(r.metrics["timing_est_symbols"] - 0.82) < 0.06
    assert r.metrics["ber"] < 0.02


def test_waveform_rc_noise_gain_and_custom_ask():
    # 单端 RC 的采样噪声增益必须保留，不能当成 RRC 匹配接收。
    c = Config(
        family="PSK",
        order=2,
        pulse="RC",
        noise_mode="Eb/N0",
        snr_db=8,
        payload_bits=131072,
    )
    r = simulate(c)
    assert r.metrics["ber"] > 0.05
    custom = simulate(
        Config(
            family="ASK", order=4, ask_levels="0,1,3,6", phase_deg=35, noiseless=True
        )
    )
    assert custom.metrics["errors"] == 0
    assert custom.metrics["crc_ok"]


def test_constellation_view_excludes_guard_symbols():
    from modlab import plots

    c = Config(family="QAM", order=16, payload_bits=256, noiseless=True)
    r = simulate(c)
    fig = plots.figure()
    ax = fig.subplots()
    plots._constellation(ax, r)
    offsets = np.asarray(ax.collections[0].get_offsets())
    assert len(offsets) == 64
    assert np.min(np.linalg.norm(offsets, axis=1)) > 0.3


@pytest.mark.parametrize("pulse", ["Rect", "RC"])
def test_channel_study_fixes_declared_rrc_condition(pulse):
    results = channel_study(Config(pulse=pulse, payload_bits=256))
    assert all(r.config.pulse == "RRC" for r in results)
    assert [r.config.symbol_rate for r in results] == [125, 250, 500, 1000]


def test_evm_uses_payload_symbols_and_short_eye_excludes_frame_tail():
    from modlab import plots

    c = Config(order=64, payload_bits=257, noise_mode="Eb/N0", snr_db=8)
    r = simulate(c)
    first = c.guard_symbols + c.pilot_symbols
    count = (c.payload_bits + 5) // 6
    target = r.symbols[first : first + count]
    actual = r.samples[first : first + count]
    expected = 100 * np.sqrt(
        np.sum(abs(actual - target) ** 2) / np.sum(abs(target) ** 2)
    )
    assert r.metrics["evm_percent"] == pytest.approx(expected)
    fig = plots.figure()
    ax = fig.subplots()
    plots._eye(ax, r)
    traces = ax.lines[:-1]  # 最后一条为判决时刻虚线。
    assert len(traces) == count - 9
    for j, line in enumerate(traces):
        center = first + 8 + j
        assert center + 1 < first + count
        assert line.get_ydata()[c.sps] == pytest.approx(
            r.matched[int(r.sample_positions[center])].real
        )


@pytest.mark.parametrize(
    "changes",
    [
        dict(ask_levels=None),
        dict(snr_db="12"),
        dict(symbol_rate=None),
        dict(synchronize="false"),
        dict(crc=1),
        dict(seed=True),
        dict(noiseless=[]),
        dict(rolloff=True),
    ],
)
def test_malformed_json_parameter_types_are_rejected(changes):
    with pytest.raises(ValueError):
        replace(Config(), **changes).validate()


@pytest.mark.parametrize(
    "levels",
    ["0,1e280,2e280,3e280", "0,1e-280,2e-280,3e-280", "0,1e-320,2e-320,3e-320"],
)
def test_custom_ask_normalization_is_independent_of_amplitude_scale(levels):
    c = Config(
        family="ASK", order=4, ask_levels=levels, noiseless=True, payload_bits=256
    )
    np.testing.assert_allclose(
        constellation(c), constellation(replace(c, ask_levels=""))
    )
    r = simulate(c)
    assert r.metrics["errors"] == 0 and r.metrics["crc_ok"]


@pytest.mark.parametrize(
    "pulse,sps", [("RRC", 8), ("RRC", 16), ("RRC", 32), ("Rect", 16), ("RC", 16)]
)
def test_noise_power_and_receive_filter_gain(pulse, sps):
    c = Config(
        family="PSK",
        order=2,
        pulse=pulse,
        sps=sps,
        payload_bits=32768,
        noise_mode="Eb/N0",
        snr_db=6,
    )
    noisy = simulate(c)
    clean = simulate(replace(c, noiseless=True))
    noise = noisy.rx - clean.rx
    n0 = 10 ** (-0.6)
    assert np.mean(abs(noise) ** 2) == pytest.approx(n0, rel=0.02)
    first = c.guard_symbols + c.pilot_symbols
    sample_noise = (noisy.samples - clean.samples)[first : first + c.payload_bits]
    gain = 1 / clean.tx_taps[len(clean.tx_taps) // 2] ** 2 if pulse == "RC" else 1
    assert np.mean(abs(sample_noise) ** 2) == pytest.approx(n0 * gain, rel=0.03)


@pytest.mark.parametrize("levels,expected_cases", [("1,2", 6), ("0,2", 5)])
def test_ber_custom_ask_series_remain_distinct(levels, expected_cases):
    from modlab.experiments import ber_sweep
    from modlab import plots

    rows = ber_sweep(Config(family="ASK", order=2, ask_levels=levels), bit_budget=1200)
    names = set(v["name"] for v in rows)
    assert len(names) == expected_cases
    for name in names:
        group = [v for v in rows if v["name"] == name]
        assert len(group) == 10
        assert len({v["ebn0_db"] for v in group}) == 10
        assert len({v["ask_levels"] for v in group}) == 1
    if expected_cases == 6:
        custom = [v for v in rows if "自定义幅度" in v["name"]]
        assert len(custom) == 10 and all(v["ask_levels"] == levels for v in custom)
        assert custom[0]["theory"] > next(
            v["theory"] for v in rows if v["name"] == "2-ASK" and v["ebn0_db"] == 0
        )
    fig = plots.figure()
    plots.draw_ber(fig, rows)
    assert len(fig.axes[0].get_legend().get_texts()) == expected_cases


def test_inactive_ask_levels_do_not_duplicate_psk_ber_series():
    from modlab.experiments import ber_sweep

    rows = ber_sweep(
        Config(family="PSK", order=4, ask_levels="0,1,2,3"), bit_budget=1200
    )
    assert len(rows) == 50 and all(v["ask_levels"] == "" for v in rows)
