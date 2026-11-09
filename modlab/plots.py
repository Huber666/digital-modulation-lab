"""所有视图共享绘图标准，坐标与处理节点明确标注。"""

import numpy as np
from scipy import signal
from matplotlib.figure import Figure
import matplotlib as mpl
from .core import interpolate

TEAL = "#087f8c"
BLUE = "#4169b1"
ORANGE = "#e59b35"
RED = "#cf5365"
INK = "#18314b"
COLORS = [TEAL, BLUE, ORANGE, RED, "#8b68ad", "#699639"]
mpl.rcParams.update(
    {
        "font.family": ["Microsoft YaHei", "DejaVu Sans"],
        "axes.unicode_minus": False,
        "font.size": 9,
        "axes.titlesize": 11,
        "axes.titleweight": "bold",
        "axes.labelsize": 9,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.edgecolor": "#cbd5df",
        "axes.labelcolor": INK,
        "text.color": INK,
        "xtick.color": "#5d7084",
        "ytick.color": "#5d7084",
        "grid.color": "#e7edf2",
        "grid.linewidth": 0.7,
        "figure.facecolor": "#ffffff",
        "axes.facecolor": "#ffffff",
        "savefig.facecolor": "#ffffff",
        "legend.frameon": False,
        "lines.linewidth": 1.5,
    }
)


def figure():
    return Figure(figsize=(10, 6.7), layout="constrained")


def axes_grid(fig, rows=2, cols=2):
    fig.clear()
    fig.set_layout_engine("constrained")
    axes = np.atleast_1d(fig.subplots(rows, cols)).ravel()
    for ax in axes:
        ax.grid(True, alpha=0.8)
        ax.set_axisbelow(True)
    return axes


def _segment(r, symbols=12):
    c = r.config
    first = c.guard_symbols + c.pilot_symbols + 4
    delay = (len(r.tx_taps) - 1) / 2
    start = int(first * c.sps + delay)
    return first, start, min(start + symbols * c.sps, len(r.tx))


def _eye(ax, r):
    c = r.config
    start = c.guard_symbols + c.pilot_symbols + 8
    payload_end = (
        c.guard_symbols
        + c.pilot_symbols
        + int(np.ceil(c.payload_bits / np.log2(c.order)))
    )
    axis = np.linspace(-1, 1, 2 * c.sps + 1)
    # 两侧各保留一个有效负载符号，避免短帧眼图混入 CRC 或零保护段。
    for i in range(start, min(start + 110, payload_end - 1)):
        pos = r.sample_positions[i] + axis * c.sps
        vals = interpolate(r.matched, pos)
        ax.plot(axis, vals.real, color=TEAL, alpha=0.11, lw=0.8)
    ax.axvline(0, color=ORANGE, lw=1, ls="--")
    ax.set(
        xlabel="相对判决时刻 t/T",
        ylabel="I 支路幅度",
        title="接收滤波输出眼图 · 均衡前",
    )


def _constellation(ax, r, before=False):
    c = r.config
    start = c.guard_symbols + c.pilot_symbols
    payload_symbols = int(np.ceil(c.payload_bits / np.log2(c.order)))
    samples = (r.raw_samples if before else r.samples)[
        start : start + min(1800, payload_symbols)
    ]
    ax.scatter(
        samples.real,
        samples.imag,
        s=5,
        alpha=0.24,
        color=BLUE,
        rasterized=True,
        label="接收符号",
    )
    ax.scatter(
        r.points.real,
        r.points.imag,
        s=42,
        facecolors="none",
        edgecolors=ORANGE,
        lw=1.6,
        label="理想星座",
    )
    lim = max(
        1.25,
        float(np.quantile(np.abs(np.r_[samples.real, samples.imag]), 0.995)) * 1.15,
        float(np.max(abs(r.points))) * 1.18,
    )
    ax.set(
        xlim=(-lim, lim),
        ylim=(-lim, lim),
        xlabel="同相 I",
        ylabel="正交 Q",
        title="接收星座 · " + ("同步前" if before else "判决输入"),
    )
    ax.set_aspect("equal", adjustable="box")
    ax.text(
        0.02,
        0.98,
        "圆环：理想星座  ·  散点：接收符号",
        transform=ax.transAxes,
        va="top",
        fontsize=7,
        color="#607c92",
    )


def draw_link(fig, r):
    a, b, cax, d = axes_grid(fig)
    cfg = r.config
    first, start, end = _segment(r)
    # 高采样率只生成展示片段，避免低符号率下构造数千万点带通信号。
    envelope = r.tx[start:end]
    target_fs = max(cfg.fs, 12 * (cfg.carrier_hz + r.metrics["bandwidth_hz"] / 2))
    up = max(1, int(np.ceil(target_fs / cfg.fs)))
    high = signal.resample_poly(envelope, up, 1)
    fs = cfg.fs * up
    t = np.arange(len(high)) / fs
    passband = np.sqrt(2) * np.real(high * np.exp(2j * np.pi * cfg.carrier_hz * t))
    (wave,) = a.plot(t * 1000, passband, color=BLUE, lw=0.85)
    wave.set_gid("实带通波形")
    a.plot(
        t * 1000, np.sqrt(2) * abs(high), color=ORANGE, lw=0.9, alpha=0.8, label="包络"
    )
    a.set(
        title=f"实带通波形 · {cfg.carrier_hz:g} Hz", xlabel="时间 / ms", ylabel="幅度"
    )
    a.legend(fontsize=8, loc="upper right")
    positions = r.sample_positions[first : first + 12]
    t0 = positions[0]
    idx = np.arange(
        max(0, int(t0 - cfg.sps)), min(len(r.matched), int(positions[-1] + cfg.sps))
    )
    b.plot(
        (idx - t0) / cfg.sps,
        r.matched[idx].real,
        color=TEAL,
        label="接收滤波 I",
        lw=1.15,
    )
    b.step(
        np.arange(12),
        r.symbols[first : first + 12].real,
        where="mid",
        color=ORANGE,
        lw=1,
        label="发送符号 I",
    )
    b.scatter(
        (positions - t0) / cfg.sps,
        r.samples[first : first + 12].real,
        color=RED,
        s=19,
        zorder=3,
        label="判决输入 I",
    )
    b.set(title="基带符号与解调波形", xlabel="相对符号时刻 t/T", ylabel="幅度")
    b.legend(fontsize=8, loc="upper right")
    _constellation(cax, r)
    _eye(d, r)
    fig.suptitle(
        f"{cfg.order}-{cfg.family}  /  {cfg.pulse}  /  {cfg.channel}",
        fontsize=12,
        fontweight="bold",
    )


def draw_spectrum(fig, r):
    a, b, cax, d = axes_grid(fig)
    cfg = r.config

    def psd(ax, x, fs, label, color):
        n = min(4096, len(x))
        f, p = signal.welch(
            x,
            fs=fs,
            nperseg=n,
            noverlap=n // 2,
            return_onesided=False,
            detrend=False,
            scaling="density",
        )
        ix = np.argsort(f)
        ax.plot(
            f[ix], 10 * np.log10(np.maximum(p[ix], 1e-14)), label=label, color=color
        )
        return f[ix], p[ix]

    cut = (cfg.guard_symbols + cfg.span) * cfg.sps
    f, p = psd(a, r.tx[cut:-cut], cfg.fs, "发送包络", TEAL)
    psd(a, r.rx[cut:-cut], cfg.fs, "信道输出", BLUE)
    half = r.metrics["bandwidth_hz"] / 2
    a.axvline(-half, ls="--", color=ORANGE, lw=1)
    a.axvline(half, ls="--", color=ORANGE, lw=1)
    a.set(
        title="复基带双边功率谱密度",
        xlabel="频率 / Hz",
        ylabel="PSD / dB·Hz⁻¹",
        xlim=(-2 * cfg.symbol_rate, 2 * cfg.symbol_rate),
    )
    a.legend(fontsize=8)
    # 对实值 I/Q 独立且圆对称的包络，这一平移给出期望 PSD。
    # ASK 非圆对称，使用真实合成的带通片段计算，保留载波谱线。
    first, start, _ = _segment(r, 128)
    env = r.tx[start : min(len(r.tx), start + 128 * cfg.sps)]
    up = max(1, int(np.ceil(8 * (cfg.carrier_hz + half) / cfg.fs)))
    high = signal.resample_poly(env, up, 1)
    fs = cfg.fs * up
    tt = np.arange(len(high)) / fs
    real = np.sqrt(2) * np.real(high * np.exp(2j * np.pi * cfg.carrier_hz * tt))
    psd(b, real, fs, "实带通信号", BLUE)
    b.set(
        title="实带通双边功率谱密度",
        xlabel="频率 / Hz",
        ylabel="PSD / dB·Hz⁻¹",
        xlim=(
            -cfg.carrier_hz - 2 * cfg.symbol_rate,
            cfg.carrier_hz + 2 * cfg.symbol_rate,
        ),
    )
    cax.scatter(r.points.real, r.points.imag, s=65, color=TEAL)
    k = int(np.log2(cfg.order))
    for i, point in enumerate(r.points):
        cax.annotate(
            format(i, f"0{k}b"),
            (point.real, point.imag),
            xytext=(4, 5),
            textcoords="offset points",
            fontsize=7 if cfg.order <= 16 else 5,
        )
    cax.set(title=f"发送星座与 {cfg.mapping} 比特映射", xlabel="I", ylabel="Q")
    cax.margins(0.25)
    cax.set_aspect("equal", adjustable="box")
    bit_rate = r.metrics["bit_rate"]
    eta = r.metrics["spectral_efficiency"]
    d.axis("off")
    summary = (
        f"链路定义与计算口径\n\nEs = 1（均匀星座） · k = {k} bit/符号\nFs = {cfg.fs:g} Hz = {cfg.sps} Rs\n信息比特率 Rb = {bit_rate:g} bit/s\n"
        + ("首零点带宽" if cfg.pulse == "Rect" else "RC 理论带宽")
        + f" B = {r.metrics['bandwidth_hz']:g} Hz\n频谱效率 = {eta:.3f} bit/s/Hz\n帧净负载效率 = {100 * r.metrics['frame_efficiency']:.1f}%\n\n复基带用于计算；带通展示独立高采样率。\n"
        + (
            "载频高于包络半带宽，正负频带分离。"
            if r.metrics["bandpass_valid"]
            else "当前载频低于包络半带宽，实带通频带重叠。"
        )
    )
    d.text(0.03, 0.96, summary, va="top", linespacing=1.35, fontsize=9)


def draw_ber(fig, rows):
    a, b = axes_grid(fig, 1, 2)
    names = list(dict.fromkeys(row["name"] for row in rows))
    for i, name in enumerate(names):
        group = [v for v in rows if v["name"] == name]
        x = np.array([v["ebn0_db"] for v in group])
        y = np.array([v["ber"] for v in group])
        hi = np.array([v["ci_high"] for v in group])
        lo = np.array([v["ci_low"] for v in group])
        theory = np.array([v["theory"] for v in group])
        color = COLORS[i % len(COLORS)]
        nonzero = y > 0
        a.semilogy(
            x,
            np.maximum(theory, 1e-12),
            color=color,
            alpha=0.75,
            label=name
            + " 理论"
            + ("近似" if group[0]["theory_kind"] == "最近邻近似" else ""),
        )
        observed = a.errorbar(
            x[nonzero],
            y[nonzero],
            yerr=[y[nonzero] - lo[nonzero], hi[nonzero] - y[nonzero]],
            fmt="o",
            color=color,
            ms=4,
            capsize=2,
        )
        observed.lines[0].set_gid(name + " 观测 BER")
        upper = a.scatter(x[~nonzero], hi[~nonzero], marker="v", color=color, s=26)
        upper.set_gid(name + " 零误码 95% 上界")
        b.plot(x, hi - lo, "o-", color=color, label=name, ms=3)
    a.set(
        title="理想同步 AWGN · 解析曲线与 Monte Carlo",
        xlabel="Eb/N0 / dB",
        ylabel="比特误码率 BER",
        ylim=(1e-6, 1),
        xlim=(0, 18),
    )
    a.legend(fontsize=8, loc="lower left")
    b.set(title="95% Wilson 区间宽度", xlabel="Eb/N0 / dB", ylabel="置信区间宽度")
    b.set_yscale("log")
    b.legend(fontsize=8)
    fig.supxlabel(
        "圆点：观测 BER 与区间；倒三角：零误码的 95% 上界。矩形/RRC 理想匹配抽样基准，不含带限、多径或同步误差。",
        fontsize=9,
    )


def draw_channel(fig, results):
    axes = axes_grid(fig)
    for ax, r in zip(axes, results):
        _eye(ax, r)
        ax.set_title(
            f"Rs = {r.config.symbol_rate:g} Baud · BER = {r.metrics['ber']:.3g}"
        )
    fig.suptitle(
        "固定低通信道截止频率 180 Hz · QPSK / RRC / Eb/N0 = 24 dB", fontsize=11
    )


def draw_sync(fig, pair):
    before, after = pair
    a, b, cax, d = axes_grid(fig)
    _constellation(a, before, True)
    _constellation(b, after)
    cfg = after.config
    start = cfg.guard_symbols
    for r, label, color in [(before, "同步前", RED), (after, "同步后", TEAL)]:
        e = (
            abs(
                r.samples[start : start + cfg.pilot_symbols]
                - r.symbols[start : start + cfg.pilot_symbols]
            )
            ** 2
        )
        cax.plot(
            np.arange(len(e)),
            10 * np.log10(np.maximum(e, 1e-10)),
            lw=0.8,
            alpha=0.85,
            label=label,
            color=color,
        )
    cax.set(title="训练序列逐符号误差", xlabel="训练符号索引", ylabel="误差功率 / dB")
    cax.legend(fontsize=8)
    d.axis("off")
    text = f"训练辅助载波与定时恢复\n\n注入频偏   {cfg.frequency_offset:.3f} Hz\n估计频偏   {after.metrics['frequency_est_hz']:.3f} Hz\n注入相位   {cfg.phase_offset:.2f}°\n估计相位   {after.metrics['phase_est_deg']:.2f}°\n注入定时   {cfg.timing_offset:.3f} T\n估计定时   {after.metrics['timing_est_symbols']:.3f} T\n\n同步前 BER   {before.metrics['ber']:.5f}\n同步后 BER   {after.metrics['ber']:.5f}\n训练相干度   {after.sync['training_coherence']:.4f}\n\n已知帧起点；估计器仅使用训练符号与接收样本。\n当前实验为静态频偏和定时偏移，不含时钟漂移。"
    text = (
        f"训练辅助载波与定时恢复\n\n"
        f"频偏  {cfg.frequency_offset:.3f} → {after.metrics['frequency_est_hz']:.3f} Hz\n"
        f"相位  {cfg.phase_offset:.2f} → {after.metrics['phase_est_deg']:.2f}°\n"
        f"定时  {cfg.timing_offset:.3f} → {after.metrics['timing_est_symbols']:.3f} T\n\n"
        f"BER  {before.metrics['ber']:.5f} → {after.metrics['ber']:.5f}\n"
        f"训练相干度  {after.sync['training_coherence']:.4f}\n\n"
        "已知帧起点；仅由训练符号估计偏移。\n箭头：注入值 → 估计值；不含时钟漂移。"
    )
    d.text(0.03, 0.97, text, va="top", fontsize=9, linespacing=1.3)


def draw_phase(fig, results):
    axes = axes_grid(fig)
    for ax, r in zip(axes, results):
        _constellation(ax, r)
        ax.set_title(
            f"相位随机游走 {r.config.phase_noise_deg:g}°/√符号 · BER {r.metrics['ber']:.3g}"
        )
    fig.suptitle("相位噪声累积对星座的影响 · Eb/N0 = 22 dB", fontsize=11)


def draw_sampling(fig, data):
    traces, pulses = data
    axes = axes_grid(fig)
    for ax, tr in zip(axes[:3], traces):
        ax.plot(
            tr["t"] * 1000, tr["reference"], color="#acbac7", lw=1.4, label="连续参考"
        )
        ax.plot(
            tr["t"] * 1000, tr["reconstructed"], color=TEAL, label="sinc 重建", lw=1.1
        )
        ax.scatter(
            tr["sample_t"] * 1000,
            tr["sample_y"],
            s=18,
            color=ORANGE,
            label="采样点",
            zorder=3,
        )
        ax.set(
            title=f"Fs/f₀ = {tr['factor']:g} · 混叠后 {tr['alias_hz']:.0f} Hz",
            xlabel="时间 / ms",
            ylabel="幅度",
        )
        ax.legend(fontsize=7, loc="lower right")
    ax = axes[3]
    for p, col in zip(pulses, COLORS):
        ax.plot(p["f"] / 1000, p["db"], label=p["name"], color=col)
    ax.set(
        title="发射成型滤波器幅频响应",
        xlabel="频率 / kHz",
        ylabel="归一化幅度 / dB",
        ylim=(-80, 3),
        xlim=(0, min(pulses[-1]["f"][-1], 4 * 1000) / 1000),
    )
    ax.legend()
    fig.supxlabel(
        "单音采样实验单独控制 Fs；通信链路保持每符号 8/16/32 点。有限 sinc 核在窗口边缘存在截断误差。",
        fontsize=9,
    )


def draw_frame(fig, r):
    a, b, cax, d = axes_grid(fig)
    c = r.config
    n = min(96, len(r.payload))
    t = np.arange(n)
    a.step(t, r.payload[:n], where="post", color=TEAL, label="发送比特")
    a.step(
        t,
        r.received_bits[:n] - 0.04,
        where="post",
        color=ORANGE,
        alpha=0.8,
        label="恢复比特（下移 0.04）",
    )
    bad = np.flatnonzero(r.payload[:n] != r.received_bits[:n])
    a.scatter(bad, np.ones(len(bad)) * 0.5, color=RED, s=22, label="错误位置")
    a.set(
        title="负载二进制序列 · 前 96 bit",
        xlabel="比特索引",
        ylabel="比特值",
        ylim=(-0.2, 1.2),
    )
    a.legend(fontsize=8)
    length = 256
    block = []
    rates = []
    for start in range(0, len(r.payload), length):
        end = min(start + length, len(r.payload))
        block.append(start)
        rates.append(np.mean(r.payload[start:end] != r.received_bits[start:end]))
    b.bar(block, rates, width=length * 0.85, color=BLUE)
    b.set(title="分块误码分布", xlabel="负载比特起点", ylabel="块 BER")
    b.set_ylim(0, max(0.02, max(rates) * 1.2))
    k = int(np.log2(c.order))
    parts = [
        c.guard_symbols,
        c.pilot_symbols,
        int(np.ceil((c.payload_bits + (32 if c.crc else 0)) / k)),
        c.guard_symbols,
    ]
    left = 0
    for size, label, color in zip(
        parts,
        ["保护", "训练", "负载 + CRC" if c.crc else "负载", "保护"],
        ["#c9d5df", BLUE, TEAL, "#c9d5df"],
    ):
        cax.barh(
            0, size, left=left, color=color, height=0.5, label=f"{label} {size} 符号"
        )
        left += size
    cax.set(title="可配置数据帧结构", xlabel="符号索引", yticks=[])
    cax.legend(fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.62), ncol=2)
    d.axis("off")
    text = (
        f"数据与帧指标\n\n随机种子   {c.seed}\n负载长度   {c.payload_bits} bit\n训练长度   {c.pilot_symbols} 符号\n每端保护   {c.guard_symbols} 符号\nCRC-32   "
        + ("开启" if c.crc else "关闭")
        + f"\n净负载效率   {100 * r.metrics['frame_efficiency']:.2f}%\n净有效负载速率   {r.metrics['frame_efficiency'] * r.metrics['bit_rate']:.2f} bit/s\n\n帧效率含训练、CRC、填充和两端保护开销。\n每次运行由配置和种子确定，可完整复现。"
    )
    text = (
        f"数据与帧指标\n\n种子 {c.seed} · 负载 {c.payload_bits} bit\n"
        f"训练 {c.pilot_symbols} 符号 · 每端保护 {c.guard_symbols} 符号\n"
        + ("CRC-32 开启" if c.crc else "CRC-32 关闭")
        + f"\n净负载效率 {100 * r.metrics['frame_efficiency']:.2f}%\n"
        f"净负载速率 {r.metrics['frame_efficiency'] * r.metrics['bit_rate']:.2f} bit/s\n\n"
        "开销含训练、CRC、填充和保护。\n配置与种子确定发送数据。"
    )
    d.text(0.04, 0.97, text, va="top", linespacing=1.1, fontsize=8)


def draw_efficiency(fig, rows):
    a, b, cax, d = axes_grid(fig)
    names = [r["name"] for r in rows]
    x = np.arange(len(rows))
    colors = [{"ASK": TEAL, "PSK": BLUE, "QAM": ORANGE}[r["family"]] for r in rows]
    a.bar(x, [r["minimum_distance"] for r in rows], color=colors)
    a.set(title="相同平均符号能量 Es=1 · 最小欧氏距离", ylabel="dmin")
    a.set_xticks(x, names, rotation=40, ha="right")
    b.bar(x, [r["spectral_efficiency"] for r in rows], color=colors)
    b.set(title="相同滚降系数 · 频谱效率", ylabel="bit/s/Hz")
    b.set_xticks(x, names, rotation=40, ha="right")
    cax.bar(x, [r["ebn0_at_1e3"] for r in rows], color=colors)
    cax.set(title="达到 BER = 10⁻³ 所需 Eb/N0", ylabel="Eb/N0 / dB")
    cax.set_xticks(x, names, rotation=40, ha="right")
    d.axis("off")
    d.text(
        0.03,
        0.97,
        "比较条件与接收要求\n\n三类星座均采用 Gray 映射，Es=1。\n频谱效率采用 RC 理论带宽 B=(1+α)Rs。\nASK 为单极性幅度星座，包含载波功率。\n高阶 PSK 门限采用最近邻 BER 近似。\n\nASK：幅度判决；幅度动态范围随阶数增加。\nPSK：相位判决；高阶星座对相位误差敏感。\nQAM：I/Q 双支路；同时要求幅度与相位精度。\n\n相同 Rs 时，高阶调制提高信息速率。\n相同 Eb/N0 下，抗噪性能由星座几何决定。\n实际包络起伏还取决于成型滤波。",
        va="top",
        linespacing=1.1,
        fontsize=8,
    )


def draw_pulse(fig, results):
    a, b, cax, d = axes_grid(fig)
    for r, color in zip(results, COLORS):
        c = r.config
        first, start, end = _segment(r, 16)
        env = r.tx[start:end]
        t = np.arange(len(env)) / c.sps
        a.plot(t, np.unwrap(np.angle(env)), label=c.pulse, color=color)
        n = min(4096, len(r.tx))
        f, p = signal.welch(
            r.tx, fs=c.fs, nperseg=n, return_onesided=False, detrend=False
        )
        ix = np.argsort(f)
        b.plot(
            f[ix] / c.symbol_rate,
            10 * np.log10(np.maximum(p[ix] / max(p), 1e-12)),
            label=c.pulse,
            color=color,
        )
    a.set(
        title="相同 QPSK 序列 · 包络相位轨迹",
        xlabel="相对符号时刻 t/T",
        ylabel="展开相位 / rad",
    )
    a.legend()
    b.set(
        title="成型方式对频谱旁瓣的影响",
        xlabel="归一化频率 f/Rs",
        ylabel="归一化 PSD / dB",
        xlim=(-3, 3),
        ylim=(-85, 3),
    )
    b.legend()
    _eye(cax, results[0])
    cax.set_title("矩形发送 + 匹配积分 · 无噪声眼图")
    _eye(d, results[1])
    d.set_title("RRC 收发匹配 · 无噪声眼图")
    fig.supxlabel(
        "PSK 的符号相位离散跳变；成型决定连续波形的过渡。零幅度处相位无定义，不能把展开相位作为连续相位调制的证明。",
        fontsize=9,
    )
