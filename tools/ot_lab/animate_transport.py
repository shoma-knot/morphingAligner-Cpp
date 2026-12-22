"""変位補間の様子をアニメーション（GIF か MP4）にする。

使い方:
  .env/bin/python tools/ot_lab/animate_transport.py <dump のフォルダ> [--variant ot_full:gamma=0.3]
      [--sweep rate|time|spectrogram] [--frame j | --time 秒] [--rate r] [--steps 41] [--fps 12] [--fmax 8000]
      [--quantiles 24] [--out 出力.gif|.mp4]

--sweep rate（既定）: 1つのフレームで、スペクトルの率 s を 0 → 1 → 0 と動かす。3段の図を描く。
  上: dB の包絡。揃えた base / target（細線）、平均（破線）、案（太線）
  中: OT が運ぶ「質量」（パワーの γ 乗を、帯の中で面積 1 にそろえた密度）。base / target と、その率の案
  下: 分位点の軌跡。横軸は周波数、縦軸は率。各分位点（質量の累積が u になる位置）は、base の位置（s = 0）から
      target の位置（s = 1）へ直線で動く（これが変位補間）。横線が今の率、点が今の分位点の位置
  分位点の軌跡を描くのは、案が ot_full・ot_detilt・ot_detilt_smooth・ot のとき（帯がわかるもの）だけ。ot_detilt と
  ot_detilt_smooth では、中段と下段は傾きを除いた残り（運ぶもの）で描き、上段に傾き（点線）も描く。
  ot_detilt_smooth の下段の軌跡は、時間方向に平滑化した分位関数のもの。平滑化の効きを率で変える（taper）ので、
  軌跡は直線にならず、両端では平滑化前の位置に戻る。中段の base / target の密度は、そのフレームの
  （平滑化前の）もので、質量の下限（eps）は描かない。
--sweep time: 率を --rate（既定はダンプの率）に固定して、フレームを頭から順に送る。上は dB の包絡、下は案の
  スペクトログラムと今の時刻。時間方向のちらつきを見るのに使う。
--sweep spectrogram: 発話全体のスペクトログラムで、スペクトルの率 s を 0 → 1 → 0 と動かす。--compare で案を足すと
  縦に並べて比べられる。左の列: 平均（dB の線形補間）と各案、右の列: 各案 − 平均 [dB]（案が平均よりパワーを
  足した所が赤、減らした所が青。範囲は --diff-range）。案が2つのときは右上に 案2 − 案1 も描く。
  時間の軸はダンプの格子のまま（時間の率 tx はダンプの値に固定。動くのはスペクトルの率 sl だけ）。

--frame / --time を省くと、base と target の包絡がいちばん違う有声のフレーム（メルケプストラム距離が最大）を選ぶ。
出力の既定は <dump>/anim/<案>_frame<j>.gif（time のときは <案>_time_r<率>.gif、spectrogram のときは
<案>_vs_<案>_spectrogram.gif）。
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass
import math
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from otlab import dump as dmp    # noqa: E402
from otlab import metrics, variants    # noqa: E402
from otlab.plotting import plt, setup_japanese_font    # noqa: E402
from otlab.transport import band_cdf, quantiles    # noqa: E402

from matplotlib import animation    # noqa: E402

BASE_COLOR, TARGET_COLOR, VARIANT_COLOR = "tab:blue", "tab:orange", "tab:red"


def db(x: np.ndarray) -> np.ndarray:
    return 10.0 * np.log10(np.maximum(x, 1e-300))


def pick_frame(d: dmp.Dump) -> int:
    """base と target がいちばん違う、無音でない有声のフレーム。"""
    ok = np.flatnonzero((d.state != dmp.SILENT) & d.voiced())
    if len(ok) == 0:
        ok = np.arange(len(d.state))
    c_b, c_t = metrics.mel_cepstrum(d, d.ref[ok]), metrics.mel_cepstrum(d, d.tgt[ok])
    return int(ok[np.argmax(metrics.mel_dist(c_b, c_t))])


@dataclass
class TransportView:
    """案がフレーム j で運ぶもの。bands は帯（bin の単位）、mass_ref / mass_tgt は運ぶ元と先の包絡（線形パワー。
    ot_detilt では傾きを除いた残り）、trend は (傾き_base, 傾き_target) [dB]（ot_detilt のときだけ）。"""

    bands: list
    gamma: float
    mass_ref: np.ndarray
    mass_tgt: np.ndarray
    trend: tuple[np.ndarray, np.ndarray] | None = None
    # ot_detilt_smooth: 分位点の格子 u と、率 s での分位関数（u での位置、bin の単位）を返す関数。あれば軌跡は
    # これで描く（平滑化の効きを率で変えるので、軌跡は直線にならない）。
    u: np.ndarray | None = None
    q_at: Callable[[float], np.ndarray] | None = None

    def mass_of(self, env: np.ndarray, s: float) -> np.ndarray:
        """率 s の案の包絡を、運ぶ量（ot_detilt なら傾きの補間で割った残り）にする。"""
        if self.trend is None:
            return env
        return env / 10.0 ** (((1 - s) * self.trend[0] + s * self.trend[1]) / 10.0)


def transport_view(d: dmp.Dump, j: int, spec: str) -> TransportView | None:
    """案が運ぶ帯と質量。帯のわからない案は None。"""
    _, name, params = variants.parse_spec(spec)
    lo, hi = params.get("lo_hz", 50.0), params.get("hi_hz", 1e9)
    if name == "ot_full":
        return TransportView([variants.full_band(d, lo, hi)], params.get("gamma", 0.3), d.ref[j], d.tgt[j])
    if name == "ot_detilt":
        t_ref, t_tgt, r_ref, r_tgt = variants.detilt(d.frames([j]), int(params.get("order", 2)), lo, hi)
        return TransportView([variants.full_band(d, lo, hi)], params.get("gamma", 0.3), r_ref[0], r_tgt[0],
                             (t_ref[0], t_tgt[0]))
    if name == "ot_detilt_smooth":
        sub, jj = window(d, j, params)
        keys = ("gamma", "order", "lo_hz", "hi_hz", "sigma", "eps", "nu", "taper")
        kw = {k: params[k] for k in keys if k in params}
        if "order" in kw:
            kw["order"] = int(kw["order"])
        if "nu" in kw:
            kw["nu"] = int(kw["nu"])
        if "taper" in kw:
            kw["taper"] = bool(kw["taper"])
        p = variants.detilt_smooth_plan(sub, **kw)
        return TransportView([variants.full_band(d, lo, hi)], params.get("gamma", 0.3), p.residual[0][jj],
                             p.residual[1][jj], (p.trend[0][jj], p.trend[1][jj]), p.u, lambda s: p.at(jj, s)[0])
    if name == "ot":
        return TransportView(d.bands[j], params.get("gamma", d.gamma), d.ref[j], d.tgt[j])
    return None


def window(d: dmp.Dump, j: int, params: dict) -> tuple[dmp.Dump, int]:
    """時間方向に平滑化する案のために、フレーム j の前後 ±3σ（＋1）を取り出したダンプと、その中での j の位置。
    平滑化は同じ区切りの中の ±3σ しか見ないので、j の結果は全体で計算したときと同じになる。"""
    half = int(np.ceil(3 * params.get("sigma", 1.0))) + 1
    lo, hi = max(0, j - half), min(len(d.state), j + half + 1)
    return d.frames(np.arange(lo, hi)), j - lo


def band_density(p: np.ndarray, band: dmp.Band, side: str, gamma: float, hz: float):
    """帯の中の、パワーの γ 乗を面積 1 にそろえた密度（横軸は Hz）。"""
    a, b = (band.a_ref, band.b_ref) if side == "ref" else (band.a_tgt, band.b_tgt)
    x, dens, cdf = band_cdf(p, a, b, gamma)
    return x * hz, dens / (cdf[-1] * hz) if cdf[-1] > 0 else dens


def quantile_paths(d: dmp.Dump, tv: TransportView, nq: int, fmax: float):
    """各帯の分位点の軌跡。帯ごとに (率 s → 分位点の位置 [Hz] を返す関数, u)。分位点は帯ごとに nq 個。

    分位点は、描く範囲（fmax まで）に入る質量の割合の中で等間隔に取る。帯が描く範囲より広いとき（全帯域を運ぶ
    案）、0〜1 で等間隔に取ると、範囲の外にばかり分位点が並ぶため。
    """
    out = []
    if tv.q_at is not None:    # 平滑化した分位関数（全帯域の1つの帯）
        b_max = fmax / d.hz_per_bin
        u_max = max(np.interp(b_max, tv.q_at(0.0), tv.u), np.interp(b_max, tv.q_at(1.0), tv.u))
        us = (np.arange(nq) + 0.5) / nq * u_max
        return [(lambda s: np.interp(us, tv.u, tv.q_at(s)) * d.hz_per_bin, us / u_max)]
    for band in tv.bands:
        xr, _, cr = band_cdf(tv.mass_ref, band.a_ref, band.b_ref, tv.gamma)
        xt, _, ct = band_cdf(tv.mass_tgt, band.a_tgt, band.b_tgt, tv.gamma)
        if not (cr[-1] > 0 and ct[-1] > 0):
            continue
        b_max = fmax / d.hz_per_bin
        u_max = max(np.interp(b_max, xr, cr) / cr[-1], np.interp(b_max, xt, ct) / ct[-1])
        if u_max <= 0:
            continue
        us = (np.arange(nq) + 0.5) / nq * u_max
        qr, qt = quantiles(xr, cr, us) * d.hz_per_bin, quantiles(xt, ct, us) * d.hz_per_bin
        out.append((lambda s, qr=qr, qt=qt: (1 - s) * qr + s * qt, us / u_max))
    return out


def rate_schedule(steps: int) -> np.ndarray:
    """0 → 1 → 0（両端で少し止める）。"""
    up = np.linspace(0.0, 1.0, steps)
    hold = 4
    return np.concatenate([np.zeros(hold), up, np.ones(hold), up[::-1]])


def animate_rate(d: dmp.Dump, spec: str, j: int, args) -> animation.FuncAnimation:
    if variants.parse_spec(spec)[1] == "ot_cpp":
        raise SystemExit("ot_cpp はダンプの率の出力しかないので、率を動かせません（ot か ot_full を使ってください）")
    _, vname, vparams = variants.parse_spec(spec)
    one, jj = window(d, j, vparams) if vname == "ot_detilt_smooth" else (d.frames([j]), 0)
    f = d.freqs()
    sel = f <= args.fmax
    tb = transport_view(d, j, spec)
    paths = quantile_paths(d, tb, args.quantiles, args.fmax) if tb else []
    gamma = tb.gamma if tb else None

    nrows = 3 if tb else 1
    fig, axes = plt.subplots(nrows, 1, figsize=(10, 3.2 * nrows + 0.6), sharex=True, squeeze=False)
    axes = axes[:, 0]
    ax = axes[0]
    ax.plot(f[sel], db(d.ref[j])[sel], color=BASE_COLOR, lw=0.9, alpha=0.6, label="base（揃えた後）")
    ax.plot(f[sel], db(d.tgt[j])[sel], color=TARGET_COLOR, lw=0.9, alpha=0.6, label="target（揃えた後）")
    (l_avg,) = ax.plot([], [], color="black", lw=1.2, ls="--", label="平均（dB の線形補間）")
    (l_var,) = ax.plot([], [], color=VARIANT_COLOR, lw=1.8, label=spec)
    l_trend = None
    if tb and tb.trend is not None:    # ot_detilt: 傾き（点線）。案の傾きは率で補間したもの
        ax.plot(f[sel], tb.trend[0][sel], color=BASE_COLOR, lw=0.9, ls=":")
        ax.plot(f[sel], tb.trend[1][sel], color=TARGET_COLOR, lw=0.9, ls=":")
        (l_trend,) = ax.plot([], [], color=VARIANT_COLOR, lw=1.0, ls=":", label="傾き（点線）")
    ys = np.concatenate([db(d.ref[j])[sel], db(d.tgt[j])[sel]])
    ax.set_ylim(np.percentile(ys, 1) - 10, ys.max() + 6)
    ax.set_ylabel("パワー [dB]")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(alpha=0.3)

    if tb:
        bands = tb.bands
        axd = axes[1]
        dens_max = 0.0
        for band in bands:
            for p, side, color in ((tb.mass_ref, "ref", BASE_COLOR), (tb.mass_tgt, "tgt", TARGET_COLOR)):
                x, y = band_density(p, band, side, gamma, d.hz_per_bin)
                axd.plot(x, y, color=color, lw=0.9, alpha=0.6)
                dens_max = max(dens_max, y.max())
        (l_mass,) = axd.plot([], [], color=VARIANT_COLOR, lw=1.8)
        axd.set_ylim(0, dens_max * 1.15)
        what = "傾きを除いた残り" if tb.trend is not None else "パワー"
        axd.set_ylabel(f"質量の密度（{what}^{gamma:g}）")
        axd.grid(alpha=0.3)

        axq = axes[2]
        cmap = plt.get_cmap("viridis")
        dots = []
        ss = np.linspace(0.0, 1.0, 41)
        for pos, us in paths:
            track = np.array([pos(s) for s in ss])    # (率, 分位点)
            for k in range(len(us)):
                axq.plot(track[:, k], ss, color=cmap(us[k]), lw=0.8, alpha=0.7)
            dots.append(axq.scatter(track[0], np.zeros_like(us), c=us, cmap="viridis", vmin=0, vmax=1, s=22,
                                    zorder=3, edgecolors="black", linewidths=0.4))
        l_s = axq.axhline(0, color=VARIANT_COLOR, lw=1.2)
        axq.set_ylim(-0.03, 1.03)
        axq.set_ylabel("率 s（0 = base、1 = target）")
        axq.grid(alpha=0.3)
    axes[-1].set_xlabel("周波数 [Hz]")
    axes[-1].set_xlim(0, f[sel][-1])
    title = fig.suptitle("")
    t_j = d.meta["temporal_positions"][j]

    def mass_curve(env):
        """案の包絡を、各帯の中で質量の密度にしたもの（帯をつないで1本の線にする）。"""
        xs, ys_ = [], []
        s = cur["s"]
        for band in bands:
            a, b = (1 - s) * band.a_ref + s * band.a_tgt, (1 - s) * band.b_ref + s * band.b_tgt
            x, dens, cdf = band_cdf(env, a, b, gamma)
            xs.append(x * d.hz_per_bin)
            ys_.append(dens / (cdf[-1] * d.hz_per_bin) if cdf[-1] > 0 else dens)
            xs.append([np.nan])
            ys_.append([np.nan])
        return np.concatenate(xs), np.concatenate(ys_)

    cur = {"s": 0.0}

    def update(s):
        cur["s"] = s
        ds = one.with_sl(s)
        env = variants.run(ds, spec)[jj]
        l_avg.set_data(f[sel], db(ds.avg[jj])[sel])
        l_var.set_data(f[sel], db(env)[sel])
        artists = [l_avg, l_var]
        if l_trend is not None:
            l_trend.set_data(f[sel], ((1 - s) * tb.trend[0] + s * tb.trend[1])[sel])
            artists.append(l_trend)
        if tb:
            l_mass.set_data(*mass_curve(tb.mass_of(env, s)))
            l_s.set_ydata([s, s])
            for dot, (pos, us) in zip(dots, paths):
                dot.set_offsets(np.column_stack([pos(s), np.full_like(us, s)]))
            artists += [l_mass, l_s, *dots]
        title.set_text(f"{d.name}  フレーム {j}（{t_j:.3f} s）  {spec}  率 s = {s:.2f}")
        return artists

    fig.tight_layout(rect=(0, 0, 1, 0.96))    # 上にタイトルの余白
    return animation.FuncAnimation(fig, update, frames=rate_schedule(args.steps), blit=False)


def animate_time(d: dmp.Dump, spec: str, rate: float, args) -> animation.FuncAnimation:
    ds = d if math.isclose(rate, d.sl) else d.with_sl(rate)
    if variants.parse_spec(spec)[1] == "ot_cpp" and ds is not d:
        raise SystemExit("ot_cpp はダンプの率の出力しかありません（--rate を省くか、ot / ot_full を使ってください）")
    full = variants.run(ds, spec)
    f = d.freqs()
    sel = f <= args.fmax
    t = np.asarray(d.meta["temporal_positions"])

    fig, (ax, axs) = plt.subplots(2, 1, figsize=(10, 7.5))
    (l_b,) = ax.plot([], [], color=BASE_COLOR, lw=0.9, alpha=0.6, label="base（揃えた後）")
    (l_t,) = ax.plot([], [], color=TARGET_COLOR, lw=0.9, alpha=0.6, label="target（揃えた後）")
    (l_avg,) = ax.plot([], [], color="black", lw=1.2, ls="--", label="平均（dB の線形補間）")
    (l_var,) = ax.plot([], [], color=VARIANT_COLOR, lw=1.8, label=spec)
    top = max(db(d.ref[:, sel]).max(), db(d.tgt[:, sel]).max())
    ax.set_xlim(0, f[sel][-1])
    ax.set_ylim(top - 80, top + 5)
    ax.set_xlabel("周波数 [Hz]")
    ax.set_ylabel("パワー [dB]")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(alpha=0.3)

    vmax = db(full[:, sel]).max()
    axs.pcolormesh(t, f[sel], db(full[:, sel]).T, vmin=vmax - 70, vmax=vmax, cmap="viridis", shading="auto")
    cursor = axs.axvline(0, color="white", lw=1.2)
    axs.set_xlabel("時刻 [s]（モーフ後）")
    axs.set_ylabel("周波数 [Hz]")
    axs.set_title(f"{spec} のスペクトログラム（率 {rate:g}）", fontsize=10)
    title = fig.suptitle("")

    def update(j):
        l_b.set_data(f[sel], db(d.ref[j])[sel])
        l_t.set_data(f[sel], db(d.tgt[j])[sel])
        l_avg.set_data(f[sel], db(ds.avg[j])[sel])
        l_var.set_data(f[sel], db(full[j])[sel])
        cursor.set_xdata([t[j], t[j]])
        state = "無音" if d.state[j] == dmp.SILENT else ("有声" if d.voiced()[j] else "無声")
        title.set_text(f"{d.name}  フレーム {j}（{t[j]:.3f} s、{state}）  率 {rate:g}")
        return [l_b, l_t, l_avg, l_var, cursor]

    fig.tight_layout(rect=(0, 0, 1, 0.96))    # 上にタイトルの余白
    return animation.FuncAnimation(fig, update, frames=range(len(t)), blit=False)


def animate_spectrogram(d: dmp.Dump, specs: list[str], args) -> animation.FuncAnimation:
    """発話全体のスペクトログラムで、スペクトルの率を 0 → 1 → 0 と動かす。specs の案を縦に並べて比べる。

    左の列: 平均（dB の線形補間）と各案のスペクトログラム。右の列: 各案 − 平均 [dB]。案が2つのときは、右上に
    案2 − 案1 も描く。
    """
    if any(variants.parse_spec(sp)[1] == "ot_cpp" for sp in specs):
        raise SystemExit("ot_cpp はダンプの率の出力しかないので、率を動かせません")
    f = d.freqs()
    sel = f <= args.fmax
    t = np.asarray(d.meta["temporal_positions"])
    # 同じ率は1度だけ計算する（往復で使い回す）。値は (平均, 案1, 案2, ...) の dB。
    cache = {}
    for s in np.linspace(0.0, 1.0, args.steps):
        ds = d.with_sl(float(s))
        cache[round(float(s), 9)] = [db(ds.avg[:, sel])] + [db(variants.run(ds, sp)[:, sel]) for sp in specs]

    vmax = max(db(d.ref[:, sel]).max(), db(d.tgt[:, sel]).max())
    dlim = args.diff_range
    n = 1 + len(specs)
    fig, axes = plt.subplots(n, 2, figsize=(15, 2.9 * n + 0.6), sharex=True, sharey=True, squeeze=False)
    first = cache[0.0]
    spec_kw = dict(shading="nearest", cmap="viridis", vmin=vmax - 70, vmax=vmax)
    diff_kw = dict(shading="nearest", cmap="RdBu_r", vmin=-dlim, vmax=dlim)

    left, right = [], []    # (QuadMesh, 値を作る関数)
    for i, name in enumerate(["平均（dB の線形補間）"] + specs):
        m = axes[i, 0].pcolormesh(t, f[sel], first[i].T, **spec_kw)
        axes[i, 0].set_title(name, fontsize=10)
        fig.colorbar(m, ax=axes[i, 0], label="dB")
        left.append((m, lambda v, i=i: v[i]))
    for i in range(1, n):
        m = axes[i, 1].pcolormesh(t, f[sel], (first[i] - first[0]).T, **diff_kw)
        axes[i, 1].set_title(f"{specs[i - 1]} − 平均", fontsize=10)
        fig.colorbar(m, ax=axes[i, 1], label="dB")
        right.append((m, lambda v, i=i: v[i] - v[0]))
    if len(specs) == 2:
        m = axes[0, 1].pcolormesh(t, f[sel], (first[2] - first[1]).T, **diff_kw)
        axes[0, 1].set_title(f"{specs[1]} − {specs[0]}", fontsize=10)
        fig.colorbar(m, ax=axes[0, 1], label="dB")
        right.append((m, lambda v: v[2] - v[1]))
    else:
        axes[0, 1].axis("off")
    for ax in axes[:, 0]:
        ax.set_ylabel("周波数 [Hz]")
    for ax in axes[-1]:
        ax.set_xlabel("時刻 [s]（揃えた格子）")
    title = fig.suptitle("")

    def update(s):
        v = cache[round(float(s), 9)]
        for m, fn in left + right:
            m.set_array(fn(v).T.ravel())
        title.set_text(f"{d.name}  スペクトルの率 s = {s:.2f}（時間の率 {d.meta['rates']['tx']:g} で固定）")
        return [m for m, _ in left + right]

    fig.tight_layout(rect=(0, 0, 1, 0.97))    # 上にタイトルの余白
    return animation.FuncAnimation(fig, update, frames=rate_schedule(args.steps), blit=False)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir")
    ap.add_argument("--variant", default="ot_full:gamma=0.3")
    ap.add_argument("--sweep", choices=["rate", "time", "spectrogram"], default="rate")
    ap.add_argument("--frame", type=int)
    ap.add_argument("--time", type=float, help="フレームをモーフ後の時刻 [s] で選ぶ")
    ap.add_argument("--rate", type=float, help="--sweep time のときの率（既定: ダンプの率）")
    ap.add_argument("--steps", type=int, default=41, help="率を 0 から 1 まで動かす刻みの数")
    ap.add_argument("--fps", type=int, default=12)
    ap.add_argument("--fmax", type=float, default=8000.0, help="描く周波数の上限 [Hz]")
    ap.add_argument("--quantiles", type=int, default=24, help="軌跡を描く分位点の数（帯ごと。描く範囲の中で等間隔）")
    ap.add_argument("--compare", action="append", default=[],
                    help="--sweep spectrogram で並べる案（--variant の下に足す。何度でも指定できる）")
    ap.add_argument("--diff-range", type=float, default=10.0, help="--sweep spectrogram の差の色の範囲 [±dB]")
    ap.add_argument("--out")
    args = ap.parse_args()

    setup_japanese_font()
    d = dmp.load(args.dir)
    spec = args.variant
    tag = re.sub(r"[^0-9A-Za-z_.=-]+", "_", spec)
    if args.sweep == "rate":
        if args.time is not None:
            j = int(np.argmin(np.abs(np.asarray(d.meta["temporal_positions"]) - args.time)))
        else:
            j = pick_frame(d) if args.frame is None else args.frame
        anim = animate_rate(d, spec, j, args)
        default = d.dir / "anim" / f"{tag}_frame{j:04d}.gif"
    elif args.sweep == "spectrogram":
        anim = animate_spectrogram(d, [spec] + args.compare, args)
        tags = "_vs_".join(re.sub(r"[^0-9A-Za-z_.=-]+", "_", sp) for sp in [spec] + args.compare)
        default = d.dir / "anim" / f"{tags}_spectrogram.gif"
    else:
        rate = d.sl if args.rate is None else args.rate
        anim = animate_time(d, spec, rate, args)
        default = d.dir / "anim" / f"{tag}_time_r{round(rate * 100):03d}.gif"

    out = Path(args.out) if args.out else default
    out.parent.mkdir(parents=True, exist_ok=True)
    writer = animation.FFMpegWriter(fps=args.fps) if out.suffix.lower() == ".mp4" else animation.PillowWriter(fps=args.fps)
    anim.save(out, writer=writer, dpi=90)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
