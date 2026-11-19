"""可复现的复基带链路；实际带通信号另由同一包络合成。

成型脉冲单位离散能量，星座平均 Es=1，复白噪声 E|w|²=N0。
因此 Eb/N0=1/(k*N0)，波形样本 SNR≈Es/N0/sps。
"""

from __future__ import annotations
from dataclasses import dataclass, asdict, replace
import json
import zlib
from pathlib import Path
import numpy as np
from scipy import signal, optimize, special


@dataclass(frozen=True)
class Config:
    family: str = "QAM"
    order: int = 16
    mapping: str = "Gray"
    phase_deg: float = 0.0
    ask_levels: str = ""
    carrier_hz: float = 4000.0
    symbol_rate: float = 500.0
    snr_db: float = 12.0
    noise_mode: str = "SNR"
    pulse: str = "RRC"
    rolloff: float = 0.35
    sps: int = 16
    span: int = 12
    payload_bits: int = 8192
    pilot_symbols: int = 256
    guard_symbols: int = 24
    seed: int = 2026
    channel: str = "AWGN"
    cutoff_hz: float = 400.0
    echo_gain: float = 0.45
    echo_delay: float = 0.65
    echo_phase: float = 55.0
    equalizer: bool = False
    frequency_offset: float = 0.0
    phase_offset: float = 0.0
    timing_offset: float = 0.0
    phase_noise_deg: float = 0.0
    synchronize: bool = False
    crc: bool = True
    noiseless: bool = False

    @property
    def fs(self):
        return self.sps * self.symbol_rate

    def validate(self):
        for name, value in asdict(self).items():
            kind = self.__annotations__[name]
            if kind == "bool" and not isinstance(value, bool):
                raise ValueError(f"参数 {name} 必须为布尔值")
            if kind == "str" and not isinstance(value, str):
                raise ValueError(f"参数 {name} 必须为文本")
            if kind in ("int", "float") and (
                not isinstance(value, (int, float)) or isinstance(value, bool)
            ):
                raise ValueError(f"参数 {name} 必须为数值")
            if kind in ("int", "float") and not np.isfinite(value):
                raise ValueError(f"参数 {name} 必须为有限数值")
        for name in (
            "order",
            "sps",
            "span",
            "payload_bits",
            "pilot_symbols",
            "guard_symbols",
            "seed",
        ):
            if not isinstance(getattr(self, name), int) or isinstance(
                getattr(self, name), bool
            ):
                raise ValueError(f"参数 {name} 必须为整数")
        allowed = {"ASK": (2, 4, 8), "PSK": (2, 4, 8, 16), "QAM": (4, 16, 64)}
        if self.family not in allowed or self.order not in allowed[self.family]:
            raise ValueError("不支持的调制方式或阶数")
        if self.mapping not in ("Gray", "Natural"):
            raise ValueError("映射必须为 Gray 或 Natural")
        if not 100 <= self.carrier_hz <= 10000 or not 10 <= self.symbol_rate <= 1000:
            raise ValueError("载波范围 100–10000 Hz，符号率范围 10–1000 Baud")
        if not 0 <= self.snr_db <= 30 or self.noise_mode not in ("SNR", "Eb/N0"):
            raise ValueError("噪声参数范围 0–30 dB")
        if self.pulse not in ("RRC", "RC", "Rect") or not 0.05 <= self.rolloff <= 1:
            raise ValueError("成型方式或滚降系数无效")
        if self.sps not in (8, 16, 32) or self.span not in (8, 12, 16):
            raise ValueError("每符号采样点数或滤波跨度无效")
        if (
            not 256 <= self.payload_bits <= 131072
            or not 64 <= self.pilot_symbols <= 1024
        ):
            raise ValueError("负载 256–131072 bit，训练序列 64–1024 符号")
        if not 16 <= self.guard_symbols <= 128 or not 0 <= self.seed < 2**32:
            raise ValueError("保护间隔或随机种子无效")
        if self.channel not in ("AWGN", "Bandlimited", "Multipath"):
            raise ValueError("信道类型无效")
        if self.channel == "Bandlimited" and not 0 < self.cutoff_hz < self.fs / 2:
            raise ValueError("带限信道截止频率必须低于包络采样率的一半")
        if not 0 <= self.echo_gain <= 0.9 or not 0.1 <= self.echo_delay <= 2:
            raise ValueError("回波幅度或时延无效")
        if not all(
            -180 <= v <= 180
            for v in (self.phase_deg, self.phase_offset, self.echo_phase)
        ):
            raise ValueError("相位参数范围为 −180° 至 180°")
        if abs(self.frequency_offset) > 0.15 * self.symbol_rate:
            raise ValueError("频偏绝对值须不超过符号率的 15%")
        if not 0 <= self.timing_offset <= 0.95 or not 0 <= self.phase_noise_deg <= 15:
            raise ValueError("定时偏移范围 0–0.95T，相位随机游走步长范围 0–15°/符号")
        constellation(self)
        return self


def int_to_bits(values, width):
    values = np.asarray(values, dtype=np.int64).reshape(-1)
    return (
        ((values[:, None] >> np.arange(width - 1, -1, -1)) & 1).astype(np.uint8).ravel()
    )


def bits_to_int(bits, width):
    a = np.asarray(bits, dtype=np.uint8).reshape(-1, width)
    return a @ (1 << np.arange(width - 1, -1, -1))


def _gray_inverse(g):
    out = np.asarray(g).copy()
    shift = out >> 1
    while np.any(shift):
        out ^= shift
        shift >>= 1
    return out


def constellation(c: Config):
    """返回以比特标签整数索引的星座，归一化到均匀输入 Es=1。"""
    m = c.order
    idx = np.arange(m)
    pos = _gray_inverse(idx) if c.mapping == "Gray" else idx
    if c.family == "ASK":
        levels = np.arange(m, dtype=float)
        if c.ask_levels.strip():
            levels = np.array(
                [float(v) for v in c.ask_levels.replace("，", ",").split(",")]
            )
            if (
                len(levels) != m
                or not np.isfinite(levels).all()
                or np.any(levels < 0)
                or np.any(np.diff(levels) <= 0)
            ):
                raise ValueError("ASK 级别须为 M 个严格递增的非负数，用逗号分隔")
        pts = levels[pos].astype(complex)
    elif c.family == "PSK":
        pts = np.exp(2j * np.pi * pos / m)
    else:
        side = int(np.sqrt(m))
        axis = np.arange(side)
        axis = _gray_inverse(axis) if c.mapping == "Gray" else axis
        pts = (2 * axis[idx // side] - side + 1) + 1j * (
            2 * axis[idx % side] - side + 1
        )
    # 先缩放再计算能量，使合法的极大/极小 ASK 幅度也能稳定归一化。
    scale = np.max(np.abs(pts))
    # 极小复数的除法会在内部计算倒数时溢出；实虚部独立相除保持有限比值。
    pts = pts.real / scale + 1j * (pts.imag / scale)
    pts = pts / np.sqrt(np.mean(np.abs(pts) ** 2))
    return pts * np.exp(1j * np.deg2rad(c.phase_deg))


def decide(samples, points):
    samples = np.asarray(samples).reshape(-1)
    out = np.empty(len(samples), dtype=np.int64)
    for start in range(0, len(samples), 16384):
        chunk = samples[start : start + 16384]
        out[start : start + len(chunk)] = np.argmin(
            np.abs(chunk[:, None] - points[None, :]) ** 2, axis=1
        )
    return out


def pulse_taps(c: Config):
    if c.pulse == "Rect":
        return np.ones(c.sps) / np.sqrt(c.sps)
    t = np.arange(-c.span * c.sps // 2, c.span * c.sps // 2 + 1) / c.sps
    b = c.rolloff
    if c.pulse == "RC":
        with np.errstate(divide="ignore", invalid="ignore"):
            h = np.sinc(t) * np.cos(np.pi * b * t) / (1 - (2 * b * t) ** 2)
        at = np.isclose(np.abs(t), 1 / (2 * b))
        h[at] = np.pi / 4 * np.sinc(1 / (2 * b))
    else:
        with np.errstate(divide="ignore", invalid="ignore"):
            h = (
                np.sin(np.pi * t * (1 - b)) + 4 * b * t * np.cos(np.pi * t * (1 + b))
            ) / (np.pi * t * (1 - (4 * b * t) ** 2))
        h[np.isclose(t, 0)] = 1 + b * (4 / np.pi - 1)
        at = np.isclose(np.abs(t), 1 / (4 * b))
        h[at] = (
            b
            / np.sqrt(2)
            * (
                (1 + 2 / np.pi) * np.sin(np.pi / (4 * b))
                + (1 - 2 / np.pi) * np.cos(np.pi / (4 * b))
            )
        )
    return h / np.linalg.norm(h)


def interpolate(x, positions):
    n = np.arange(len(x))
    return np.interp(positions, n, x.real, left=0, right=0) + 1j * np.interp(
        positions, n, x.imag, left=0, right=0
    )


def fractional_delay(x, delay, taps=65):
    integer = int(np.floor(delay))
    frac = delay - integer
    if frac < 1e-10:
        return np.pad(x, (integer, 0))
    n = np.arange(taps) - (taps - 1) / 2
    h = np.sinc(n - frac) * np.kaiser(taps, 8.6)
    h /= h.sum()
    y = signal.fftconvolve(x, h)
    return np.pad(y[(taps - 1) // 2 :], (integer, 0))


def _crc_bits(bits):
    packed = np.packbits(bits).tobytes()
    return int_to_bits([zlib.crc32(packed)], 32)


def make_frame(c, rng, points):
    k = int(np.log2(c.order))
    pilots = points[rng.integers(0, c.order, c.pilot_symbols)]
    payload = rng.integers(0, 2, c.payload_bits, dtype=np.uint8)
    coded = np.r_[payload, _crc_bits(payload)] if c.crc else payload.copy()
    pad = (-len(coded)) % k
    coded = np.pad(coded, (0, pad))
    symbols = np.r_[
        np.zeros(c.guard_symbols),
        pilots,
        points[bits_to_int(coded, k)],
        np.zeros(c.guard_symbols),
    ]
    return symbols, pilots, payload, coded


def estimate_sync(matched, pilots, start, sps):
    """已知帧起点下，训练辅助联合频偏、相位、分数定时估计。

    搜索只接收训练符号与接收波形，不使用注入的真实偏移参数。
    不估计持续采样时钟漂移；搜索范围 -0.25T 至 1.25T，频偏 ±0.18Rs。
    """
    n = np.arange(len(pilots))
    fftlen = 8192
    freqs = np.fft.fftfreq(fftlen)
    mask = np.abs(freqs) <= 0.18

    def score(tau, refine=False):
        y = interpolate(matched, start + tau + n * sps)
        z = y * pilots.conj()
        spectrum = np.abs(np.fft.fft(z, fftlen))
        f = freqs[np.flatnonzero(mask)[np.argmax(spectrum[mask])]]
        if refine:
            f = optimize.minimize_scalar(
                lambda f: -(abs(np.sum(z * np.exp(-2j * np.pi * f * n))) ** 2),
                bounds=(f - 2 / fftlen, f + 2 / fftlen),
                method="bounded",
                options={"xatol": 1e-10},
            ).x
        coherent = np.sum(z * np.exp(-2j * np.pi * f * n))
        metric = abs(coherent) ** 2 / max(
            np.vdot(y, y).real * np.vdot(pilots, pilots).real, 1e-20
        )
        phase = np.angle(coherent) - 2 * np.pi * f * (start + tau) / sps
        return metric, f, phase

    grid = np.linspace(-0.25 * sps, 1.25 * sps, 49)
    metrics = np.array([score(t)[0] for t in grid])
    best = int(np.argmax(metrics))
    lo, hi = grid[max(best - 1, 0)], grid[min(best + 1, len(grid) - 1)]
    opt = optimize.minimize_scalar(
        lambda tau: -score(tau, True)[0],
        bounds=(lo, hi),
        method="bounded",
        options={"xatol": 1e-4},
    )
    tau = float(opt.x)
    metric, f, phase = score(tau, True)
    return {
        "timing_samples": tau,
        "frequency_per_symbol": float(f),
        "phase_rad": float(phase),
        "training_coherence": float(metric),
    }


def fit_equalizer(samples, pilots, pilot_start, taps=11):
    """训练序列上估计非因果 FIR 均衡器，用于离线分组接收。"""
    half = taps // 2
    padded = np.pad(samples, (half, half))
    windows = np.lib.stride_tricks.sliding_window_view(padded, taps)
    train = windows[pilot_start + half : pilot_start + len(pilots) - half]
    target = pilots[half:-half]
    ridge = 1e-3 * np.trace(train.conj().T @ train).real / taps
    weights = np.linalg.solve(
        train.conj().T @ train + ridge * np.eye(taps), train.conj().T @ target
    )
    return windows @ weights, weights


@dataclass
class Result:
    config: Config
    points: np.ndarray
    symbols: np.ndarray
    payload: np.ndarray
    received_bits: np.ndarray
    tx: np.ndarray
    rx: np.ndarray
    matched: np.ndarray
    raw_samples: np.ndarray
    samples: np.ndarray
    sample_positions: np.ndarray
    tx_taps: np.ndarray
    metrics: dict
    sync: dict


def simulate(c: Config):
    c.validate()
    rng = np.random.default_rng(c.seed)
    pts = constellation(c)
    k = int(np.log2(c.order))
    syms, pilots, payload, coded = make_frame(c, rng, pts)
    h = pulse_taps(c)
    tx = signal.upfirdn(h, syms, up=c.sps)
    channel_delay = 0
    clean = tx.copy()
    if c.channel == "Bandlimited":
        ch = signal.firwin(129, c.cutoff_hz, fs=c.fs, window=("kaiser", 8.6))
        clean = signal.fftconvolve(clean, ch)
        channel_delay = (len(ch) - 1) // 2
    elif c.channel == "Multipath":
        # 归一化固定两径抽头能量；echo_phase 为路径相位，非接收机先验。
        echo = fractional_delay(clean, c.echo_delay * c.sps)
        clean = (
            np.pad(clean, (0, len(echo) - len(clean)))
            + c.echo_gain * np.exp(1j * np.deg2rad(c.echo_phase)) * echo
        ) / np.sqrt(1 + c.echo_gain**2)
    clean = fractional_delay(clean, c.timing_offset * c.sps)
    n = np.arange(len(clean))
    phase = 2 * np.pi * c.frequency_offset * n / c.fs + np.deg2rad(c.phase_offset)
    if c.phase_noise_deg:
        phase = phase + np.cumsum(
            rng.normal(0, np.deg2rad(c.phase_noise_deg) / np.sqrt(c.sps), len(n))
        )
    clean = clean * np.exp(1j * phase)
    # SNR 在信道输出、接收滤波之前定义；忽略保护区与滤波瞬态测量信号功率。
    left = (c.guard_symbols + c.span) * c.sps + channel_delay
    right = min(len(clean), (len(syms) - c.guard_symbols) * c.sps)
    power = float(np.mean(abs(clean[left:right]) ** 2))
    n0 = (
        power / 10 ** (c.snr_db / 10)
        if c.noise_mode == "SNR"
        else 1 / (k * 10 ** (c.snr_db / 10))
    )
    if c.noiseless:
        n0 = 0.0
    noise = np.sqrt(n0 / 2) * (
        rng.normal(size=len(clean)) + 1j * rng.normal(size=len(clean))
    )
    rx = clean + noise
    # RRC 与矩形采用匹配滤波；单端 RC 接收端不再串接 RC，避免破坏 Nyquist 零点。
    hr = h[::-1] if c.pulse != "RC" else np.array([1.0])
    delay = (len(h) - 1) / 2 + (len(hr) - 1) / 2 + channel_delay
    matched_raw = signal.fftconvolve(rx, hr)
    raw = interpolate(matched_raw, delay + np.arange(len(syms)) * c.sps)
    if c.pulse == "RC":
        raw /= h[len(h) // 2]
    start = delay + c.guard_symbols * c.sps
    sync = {
        "timing_samples": 0.0,
        "frequency_per_symbol": 0.0,
        "phase_rad": 0.0,
        "training_coherence": 0.0,
    }
    matched = matched_raw
    if c.synchronize:
        sync = estimate_sync(matched_raw, pilots, start, c.sps)
        # 频偏首先在接收滤波前消除，再匹配滤波，随后重新估计定时与剩余相位。
        f = sync["frequency_per_symbol"]
        corrected = rx * np.exp(-2j * np.pi * f * np.arange(len(rx)) / c.sps)
        matched = signal.fftconvolve(corrected, hr)
        second = estimate_sync(matched, pilots, start, c.sps)
        residual = second["frequency_per_symbol"]
        total_f = f + residual
        corrected = rx * np.exp(-2j * np.pi * total_f * np.arange(len(rx)) / c.sps)
        matched = signal.fftconvolve(corrected, hr)
        positions = delay + second["timing_samples"] + np.arange(len(syms)) * c.sps
        sampled = interpolate(matched, positions)
        gain = np.vdot(
            pilots, sampled[c.guard_symbols : c.guard_symbols + len(pilots)]
        ) / np.vdot(pilots, pilots)
        if abs(gain) > 1e-8:
            matched /= gain
        sync.update(
            timing_samples=second["timing_samples"],
            frequency_per_symbol=total_f,
            phase_rad=float(np.angle(gain)),
            training_coherence=second["training_coherence"],
        )
    positions = delay + sync["timing_samples"] + np.arange(len(syms)) * c.sps
    sampled = interpolate(matched, positions)
    # 单端 RC 的抽样幅度为 h(0)，按已知发射脉冲校准。
    if c.pulse == "RC" and not c.synchronize:
        sampled /= h[len(h) // 2]
        matched /= h[len(h) // 2]
    if c.equalizer:
        sampled, weights = fit_equalizer(sampled, pilots, c.guard_symbols)
    payload_start = c.guard_symbols + c.pilot_symbols
    received = int_to_bits(
        decide(sampled[payload_start : payload_start + len(coded) // k], pts), k
    )
    errors = int(np.count_nonzero(payload != received[: len(payload)]))
    payload_symbols = (len(payload) + k - 1) // k
    target = syms[payload_start : payload_start + payload_symbols]
    actual = sampled[payload_start : payload_start + payload_symbols]
    evm = float(np.sqrt(np.mean(abs(actual - target) ** 2) / np.mean(abs(target) ** 2)))
    crc_ok = (
        bool(
            np.array_equal(
                _crc_bits(received[: len(payload)]),
                received[len(payload) : len(payload) + 32],
            )
        )
        if c.crc
        else None
    )
    # RRC/RC 的理论零到零占用带宽；矩形报告首零点带宽，其频谱非严格带限。
    bandwidth = (
        (1 + c.rolloff) * c.symbol_rate if c.pulse != "Rect" else 2 * c.symbol_rate
    )
    bandpass_valid = c.carrier_hz >= bandwidth / 2 or bool(
        np.isclose(c.carrier_hz, bandwidth / 2, rtol=1e-14, atol=0)
    )
    metrics = dict(
        ber=errors / len(payload),
        errors=errors,
        bits=len(payload),
        evm_percent=100 * evm,
        crc_ok=crc_ok,
        bit_rate=k * c.symbol_rate,
        bandwidth_hz=bandwidth,
        spectral_efficiency=k * c.symbol_rate / bandwidth,
        frame_efficiency=len(payload) / (len(syms) * k),
        sample_snr_db=float(10 * np.log10(power / n0)) if n0 else None,
        ebn0_db=float(10 * np.log10(1 / (k * n0))) if n0 else None,
        n0=float(n0),
        signal_power=power,
        bandpass_valid=bandpass_valid,
        frequency_est_hz=sync["frequency_per_symbol"] * c.symbol_rate,
        timing_est_symbols=sync["timing_samples"] / c.sps,
        phase_est_deg=float(np.rad2deg(sync["phase_rad"])),
    )
    return Result(
        c,
        pts,
        syms,
        payload,
        received,
        tx,
        rx,
        matched,
        raw,
        sampled,
        positions,
        h,
        metrics,
        sync,
    )


def ber_theory(c, ebn0_db):
    """AWGN、理想同步、均匀独立符号。ASK 与方形 QAM 为精确 bit 转移概率。"""
    e = np.asarray(ebn0_db, dtype=float)
    k = int(np.log2(c.order))
    sigma = np.sqrt(1 / (2 * k * 10 ** (e / 10)))
    if c.family == "PSK":
        if c.order == 2:
            return special.ndtr(-np.sqrt(2 * 10 ** (e / 10)))
        if c.order == 4 and c.mapping == "Gray":
            return special.ndtr(-np.sqrt(2 * 10 ** (e / 10)))
        # 对高阶或自然映射 PSK 采用最近邻近似，在图例与 CSV 中明确标注。
        label = np.arange(c.order)
        labels = label ^ (label >> 1) if c.mapping == "Gray" else label
        distance = np.mean(
            [int(a ^ b).bit_count() for a, b in zip(labels, np.roll(labels, -1))]
        )
        return (
            2
            * distance
            / k
            * special.ndtr(-np.sqrt(2 * k * 10 ** (e / 10)) * np.sin(np.pi / c.order))
        )
    if c.family == "ASK":
        pts = constellation(replace(c, phase_deg=0)).real
        axis_k = k
    else:
        side = int(np.sqrt(c.order))
        pts = constellation(replace(c, phase_deg=0)).reshape(side, side)[:, 0].real
        axis_k = k // 2
    order = np.argsort(pts)
    levels = pts[order]
    edges = np.r_[-np.inf, (levels[:-1] + levels[1:]) / 2, np.inf]
    out = np.zeros_like(e)
    for i in range(len(pts)):
        for j, label in enumerate(order):
            lower = edges[j] - pts[i]
            upper = edges[j + 1] - pts[i]
            # 右尾按高斯对称性转为左尾，避免两个接近 1 的累积概率相减。
            if lower >= 0:
                lower, upper = -upper, -lower
            prob = special.ndtr(upper / sigma) - special.ndtr(lower / sigma)
            out += prob * int(i ^ int(label)).bit_count() / (len(pts) * axis_k)
    return out


def export_result(r: Result, destination):
    path = Path(destination)
    path.mkdir(parents=True, exist_ok=True)
    (path / "config.json").write_text(
        json.dumps(asdict(r.config), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (path / "metrics.json").write_text(
        json.dumps(r.metrics, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    n = len(r.payload)
    np.savetxt(
        path / "bits.csv",
        np.c_[np.arange(n), r.payload, r.received_bits[:n]],
        delimiter=",",
        header="bit_index,transmit,receive",
        comments="",
        fmt="%d",
    )
    np.savez_compressed(
        path / "waveforms.npz",
        tx=r.tx,
        rx=r.rx,
        matched=r.matched,
        tx_symbols=r.symbols,
        rx_symbols=r.samples,
        sample_positions=r.sample_positions,
        fs=r.config.fs,
    )
    return path
