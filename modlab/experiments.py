"""独立性能基准与波形专项实验，不将理想抽样基准冒充完整波形接收。"""

from dataclasses import replace
import numpy as np
from scipy import signal
from .core import constellation, decide, int_to_bits, simulate, ber_theory, pulse_taps


def wilson(errors, total):
    z = 1.959963984540054
    p = errors / total
    den = 1 + z * z / total
    center = (p + z * z / (2 * total)) / den
    radius = z * np.sqrt(p * (1 - p) / total + z * z / (4 * total**2)) / den
    return max(0, center - radius), min(1, center + radius)


def ber_sweep(config, progress=None, cancelled=None, bit_budget=240000):
    """理想匹配滤波抽样点 AWGN 基准，Es=1，扫描 Eb/N0。

    每点独立种子，累计至少 300 个误码或达到 bit_budget。
    返回 95% Wilson 区间；零误码保留 errors=0 并报告上界。
    """
    selected = replace(
        config,
        phase_deg=0,
        ask_levels=config.ask_levels if config.family == "ASK" else "",
    )
    cases = [
        replace(
            config, family="ASK", order=2, ask_levels="", mapping="Gray", phase_deg=0
        ),
        replace(
            config, family="PSK", order=2, ask_levels="", mapping="Gray", phase_deg=0
        ),
        replace(
            config, family="PSK", order=4, ask_levels="", mapping="Gray", phase_deg=0
        ),
        replace(
            config, family="QAM", order=16, ask_levels="", mapping="Gray", phase_deg=0
        ),
        replace(
            config, family="QAM", order=64, ask_levels="", mapping="Gray", phase_deg=0
        ),
    ]
    if not any(
        (v.family, v.order, v.mapping)
        == (selected.family, selected.order, selected.mapping)
        and np.allclose(constellation(v), constellation(selected), rtol=1e-13, atol=0)
        for v in cases
    ):
        cases.append(selected)
    x = np.arange(0, 19, 2, dtype=float)
    rows = []
    done = 0
    total = len(cases) * len(x)
    for case_i, c in enumerate(cases):
        pts = constellation(c)
        k = int(np.log2(c.order))
        for db in x:
            rng = np.random.default_rng(
                np.random.SeedSequence([config.seed, case_i, int(db), 911])
            )
            errors = 0
            count = 0
            while count < bit_budget and errors < 300:
                if cancelled and cancelled():
                    raise InterruptedError("实验已取消")
                n = min(12000, (bit_budget - count) // k)
                if n <= 0:
                    break
                labels = rng.integers(0, c.order, n)
                w = (rng.normal(size=n) + 1j * rng.normal(size=n)) / np.sqrt(
                    2 * k * 10 ** (db / 10)
                )
                received = decide(pts[labels] + w, pts)
                errors += int(
                    np.count_nonzero(int_to_bits(labels, k) != int_to_bits(received, k))
                )
                count += n * k
            low, high = wilson(errors, count)
            rows.append(
                dict(
                    name=f"{c.order}-{c.family}"
                    + (" Natural" if c.mapping == "Natural" else "")
                    + (
                        " 自定义幅度"
                        if c.family == "ASK" and c.ask_levels.strip()
                        else ""
                    ),
                    family=c.family,
                    order=c.order,
                    mapping=c.mapping,
                    ask_levels=c.ask_levels,
                    ebn0_db=float(db),
                    ber=errors / count,
                    errors=errors,
                    bits=count,
                    ci_low=low,
                    ci_high=high,
                    theory=float(ber_theory(c, [db])[0]),
                    theory_kind="最近邻近似"
                    if c.family == "PSK"
                    and not (c.order == 2 or c.order == 4 and c.mapping == "Gray")
                    else "解析值",
                )
            )
            done += 1
            if progress:
                progress(int(done / total * 100), f"误码率扫描 {done}/{total}")
    return rows


def channel_study(c, progress=None, cancelled=None):
    results = []
    # 固定绝对信道带宽，只改变符号率，才能观察带宽约束引起的 ISI。
    for i, rs in enumerate((125, 250, 500, 1000)):
        if cancelled and cancelled():
            raise InterruptedError("实验已取消")
        cfg = replace(
            c,
            family="PSK",
            order=4,
            ask_levels="",
            mapping="Gray",
            pulse="RRC",
            symbol_rate=float(rs),
            channel="Bandlimited",
            cutoff_hz=180,
            payload_bits=4096,
            noise_mode="Eb/N0",
            snr_db=24,
            frequency_offset=0,
            phase_offset=0,
            timing_offset=0,
            phase_noise_deg=0,
            synchronize=False,
            equalizer=False,
            noiseless=False,
        )
        results.append(simulate(cfg))
        if progress:
            progress((i + 1) * 25, f"固定信道截止频率 180 Hz · Rs={rs} Baud")
    return results


def sync_study(c, progress=None, cancelled=None):
    cfg = replace(
        c,
        channel="AWGN",
        frequency_offset=0.025 * c.symbol_rate,
        phase_offset=38,
        timing_offset=0.37,
        phase_noise_deg=0,
        noise_mode="Eb/N0",
        snr_db=20,
        payload_bits=8192,
        equalizer=False,
        noiseless=False,
    )
    if progress:
        progress(20, "生成频偏、相位偏移与分数定时偏移")
    before = simulate(replace(cfg, synchronize=False))
    if cancelled and cancelled():
        raise InterruptedError("实验已取消")
    after = simulate(replace(cfg, synchronize=True))
    if progress:
        progress(100, "训练辅助同步完成")
    return before, after


def phase_study(c):
    out = []
    for noise in (0, 1, 3, 8):
        out.append(
            simulate(
                replace(
                    c,
                    phase_noise_deg=noise,
                    frequency_offset=0,
                    phase_offset=0,
                    timing_offset=0,
                    synchronize=False,
                    channel="AWGN",
                    equalizer=False,
                    noise_mode="Eb/N0",
                    snr_db=22,
                    payload_bits=4096,
                    noiseless=False,
                )
            )
        )
    return out


def sampling_study(c):
    """已知带限单音采样：欠采样混叠、足采样 sinc 重建与 RRC 频响。"""
    tone = c.carrier_hz
    duration = 5 / tone
    t = np.linspace(0, duration, 1800)
    traces = []
    for factor in (1.3, 2.2, 8):
        fs = factor * tone
        n = np.arange(-80, int(duration * fs) + 81)
        samples = np.cos(2 * np.pi * tone * n / fs)
        reconstructed = np.sinc(t[:, None] * fs - n) @ samples
        visible = (n >= 0) & (n / fs <= duration)
        alias = abs((tone + fs / 2) % fs - fs / 2)
        traces.append(
            dict(
                factor=factor,
                fs=fs,
                t=t,
                reference=np.cos(2 * np.pi * tone * t),
                sample_t=n[visible] / fs,
                sample_y=samples[visible],
                reconstructed=reconstructed,
                alias_hz=alias,
                rmse=float(
                    np.sqrt(
                        np.mean((reconstructed - np.cos(2 * np.pi * tone * t)) ** 2)
                    )
                ),
            )
        )
    pulses = []
    for pulse in ("Rect", "RC", "RRC"):
        cfg = replace(c, pulse=pulse)
        h = pulse_taps(cfg)
        f, p = signal.freqz(h, worN=4096, fs=c.fs)
        pulses.append(
            dict(
                name=pulse,
                t=(np.arange(len(h)) - (len(h) - 1) / 2) / c.sps,
                h=h,
                f=f,
                db=20 * np.log10(np.maximum(abs(p) / max(abs(p)), 1e-6)),
            )
        )
    return traces, pulses


def efficiency_study(c):
    from scipy.optimize import brentq

    rows = []
    for family, m in [
        ("ASK", 2),
        ("ASK", 4),
        ("ASK", 8),
        ("PSK", 2),
        ("PSK", 4),
        ("PSK", 8),
        ("PSK", 16),
        ("QAM", 16),
        ("QAM", 64),
    ]:
        cfg = replace(
            c, family=family, order=m, mapping="Gray", ask_levels="", phase_deg=0
        )
        pts = constellation(cfg)
        k = int(np.log2(m))
        d = abs(pts[:, None] - pts[None, :])
        np.fill_diagonal(d, np.inf)
        threshold = brentq(lambda db: float(ber_theory(cfg, [db])[0]) - 1e-3, -8, 40)
        complexity = {
            "ASK": "幅度判决；相干接收仍需相位参考",
            "PSK": "相位判决；阶数越高越敏感",
            "QAM": "双支路判决；幅相精度均需控制",
        }[family]
        rows.append(
            dict(
                name=f"{m}-{family}",
                family=family,
                order=m,
                bits_per_symbol=k,
                minimum_distance=float(np.min(d)),
                spectral_efficiency=k / (1 + c.rolloff),
                ebn0_at_1e3=float(threshold),
                bandwidth_hz=(1 + c.rolloff) * c.symbol_rate,
                theory_kind="最近邻近似" if family == "PSK" and m > 4 else "解析值",
                receiver=complexity,
            )
        )
    return rows


def pulse_study(c):
    base = replace(
        c,
        family="PSK",
        order=4,
        ask_levels="",
        channel="AWGN",
        mapping="Gray",
        payload_bits=4096,
        noiseless=True,
        frequency_offset=0,
        phase_offset=0,
        timing_offset=0,
        phase_noise_deg=0,
        synchronize=False,
        equalizer=False,
    )
    return [simulate(replace(base, pulse=p)) for p in ("Rect", "RRC")]
