"""比べる混ぜ方の一覧。改良案はここに関数を書き、VARIANTS に1行足す。

各案は ``fn(d: Dump, **params) -> np.ndarray`` で、dump の入力（d.ref / d.tgt / d.avg / d.bands など）から
(n_frames, n_bins) の線形パワーの包絡を返す。params は run.py の ``名前:キー=値,キー=値`` で渡る（値は数）。

フレームの帯は d.bands（C++ が決めたもの）を使う。帯の決め方そのものを変える案は、d.bands を使わずに
自分で決めてよい（そのときは d.meta の値や d.freqs() を使う）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np

from .dump import SILENT, Band, Dump
from .transport import band_grid, quantiles, transport_band, transport_envelopes

Variant = Callable[..., np.ndarray]


def avg(d: Dump) -> np.ndarray:
    """tcmorph の平均のまま。"""
    return d.avg


def ot_cpp(d: Dump) -> np.ndarray:
    """現行の OT の C++ の出力（dump の ot.npy）。"""
    return d.ot


def ot(d: Dump, gamma: float | None = None) -> np.ndarray:
    """現行の OT の Python 版（gamma を変えて試せる。既定は dump の値）。"""
    return transport_envelopes(d, gamma=gamma)


def ot_full(d: Dump, gamma: float = 0.3, lo_hz: float = 50.0, hi_hz: float = 1e9) -> np.ndarray:
    """周波数アンカーの帯を使わず、lo_hz〜hi_hz を1つの帯として全体を変位補間する（2026-12-14 の愚直な試し）。

    帯の端は base / target とも同じ周波数（ワープしない）。無音に近いフレーム（frame_state が SILENT）は平均の
    まま。各フレームのパワーの和は平均のまま。hi_hz はナイキスト周波数の手前（最後の bin）で切り詰める。
    周波数アンカーを外したダンプ（ot_lab dump --anchors time）に当てれば「アンカーを使わない」モーフィング、
    周波数アンカーのあるダンプに当てれば、ワープした後の包絡を全帯域で運ぶことになる。
    """
    band = full_band(d, lo_hz, hi_hz)
    mix = d.avg.copy()
    s = d.sl
    for j in np.flatnonzero(d.state != SILENT):
        before = mix[j].sum()
        transport_band(d.ref[j], d.tgt[j], mix[j], band, s, gamma)
        mix[j] *= before / mix[j].sum()
    return mix


# トレンドを求め、変位補間する範囲の下限 [Hz]。アプリの Harvest の F0 の探索範囲の下限（src/analysis.hpp の
# AnalysisOptions::f0_floor、40 Hz）に合わせる（2026-12-22 にユーザーの指示で 50 Hz から変えた）。
LO_HZ = 40.0


def _mel(f):
    return 1127.0 * np.log1p(np.asarray(f) / 700.0)


def trend_basis(f: np.ndarray, order: int, lo_hz: float, hi_hz: float) -> tuple[np.ndarray, np.ndarray]:
    """spectral_trend の係数を求める重み W (order+1, n_bins) と、基底を bin で引いた B (n_bins, order+1)。

    範囲 lo_hz〜hi_hz をメル周波数で 0〜1 に写した u の上で、余弦の基底 ψ_0 = 1、ψ_k = √2 cos(πku)（k ≥ 1。
    du について正規直交）を使う。係数 a_k = ∫ y(u) ψ_k(u) du を、範囲の中の全 bin と範囲の両端を節点にした
    台形則で求める（両端の値は隣の bin から線形補間）。a = W @ y、傾き = B @ a。範囲の外の bin は、u を 0〜1 に
    切り詰めて端の値で延ばす。
    """
    m = _mel(f)
    m_lo, m_hi = _mel(lo_hz), _mel(min(hi_hz, f[-1]))
    u = (m - m_lo) / (m_hi - m_lo)
    inner = np.flatnonzero((u > 0.0) & (u < 1.0))
    nodes = np.concatenate([[0.0], u[inner], [1.0]])
    w = np.empty_like(nodes)    # 台形則の重み
    w[1:-1] = (nodes[2:] - nodes[:-2]) / 2.0
    w[0] = (nodes[1] - nodes[0]) / 2.0
    w[-1] = (nodes[-1] - nodes[-2]) / 2.0
    k = np.arange(order + 1)

    def psi(x):
        return np.where(k == 0, 1.0, np.sqrt(2.0) * np.cos(np.pi * np.outer(x, k)))

    wp = w[:, None] * psi(nodes)    # (節点, order+1)
    W = np.zeros((order + 1, len(f)))
    W[:, inner] += wp[1:-1].T
    for row, x in ((wp[0], 0.0), (wp[-1], 1.0)):    # 端の節点は、両隣の bin に線形補間の比で配る
        i = int(np.clip(np.searchsorted(u, x) - 1, 0, len(f) - 2))
        t = (x - u[i]) / (u[i + 1] - u[i])
        W[:, i] += (1.0 - t) * row
        W[:, i + 1] += t * row
    return W, psi(np.clip(u, 0.0, 1.0))


def spectral_trend(d: Dump, sp: np.ndarray, order: int, lo_hz: float = LO_HZ, hi_hz: float = 1e9) -> np.ndarray:
    """包絡の大まかな形（傾き）[dB]、(n_frames, n_bins)。

    dB の包絡を、lo_hz〜hi_hz をメル周波数で 0〜1 に写した軸の上の余弦級数で、0〜order 次まで近似する
    （trend_basis）。係数は全 bin を使った積分で求めるので、点の数のようなパラメータは無い（2026-12-15 から。
    それまではメル周波数の等間隔 256 点に再標本化して DCT-II をかけていたが、高域で点が粗く、細かい凹凸の山と谷の
    どちらを拾うかで傾きが最大 1 dB ほどずれた）。k 次の基底は範囲全体で半周期 × k の余弦なので、order = 1 は
    単調な傾き（直線ではなく、範囲の両端で平らになる半周期の余弦）、2 は中ほどのたわみ、4 は大きな山や谷が2つ程度
    まで含む。範囲の外は、範囲の端の値で延ばす。
    """
    W, B = trend_basis(d.freqs(), int(order), lo_hz, hi_hz)
    y = 10.0 * np.log10(np.maximum(sp, 1e-300))
    return (y @ W.T) @ B.T


def detilt(d: Dump, order: int, lo_hz: float = LO_HZ, hi_hz: float = 1e9):
    """(傾き_base, 傾き_target, 残り_base, 残り_target)。傾きは dB、残りは線形パワー（包絡 ÷ 傾き）。"""
    t_ref = spectral_trend(d, d.ref, order, lo_hz, hi_hz)
    t_tgt = spectral_trend(d, d.tgt, order, lo_hz, hi_hz)
    return t_ref, t_tgt, d.ref / 10.0 ** (t_ref / 10.0), d.tgt / 10.0 ** (t_tgt / 10.0)


def full_band(d: Dump, lo_hz: float, hi_hz: float) -> Band:
    """lo_hz〜hi_hz を1つの帯にしたもの（bin の単位。base / target で同じ端）。"""
    n = d.ref.shape[1]
    a = max(lo_hz / d.hz_per_bin, 1.0)
    b = min(hi_hz / d.hz_per_bin, float(n - 1))
    return Band(a, b, a, b)


def ot_detilt(d: Dump, gamma: float = 0.3, order: int = 2, lo_hz: float = LO_HZ, hi_hz: float = 1e9) -> np.ndarray:
    """傾きを除いてから全帯域を変位補間する（2026-12-14）。

    全帯域を1つの分布として運ぶと（ot_full）、base と target の傾き（低域と高域の比）の違いをそろえるために、質量が
    周波数をまたいで遠くまで動いた。そこで、フレームごとに包絡の大まかな形（spectral_trend、DCT の 0〜order 次）を
    base / target で別々に求めて引き、残り（細かい凹凸）だけを全帯域の変位補間で運ぶ。傾きは dB で線形に補間して
    戻す。範囲の外と無音に近いフレームは平均のまま（残りの幾何補間 × 傾きの補間 ＝ 平均になる）。各フレームの
    パワーの和は平均のまま。
    """
    order = int(order)
    t_ref, t_tgt, r_ref, r_tgt = detilt(d, order, lo_hz, hi_hz)
    band = full_band(d, lo_hz, hi_hz)
    s = d.sl
    mix = d.avg.copy()
    for j in np.flatnonzero(d.state != SILENT):
        before = mix[j].sum()
        res = np.exp((1 - s) * np.log(np.maximum(r_ref[j], 1e-300)) + s * np.log(np.maximum(r_tgt[j], 1e-300)))
        # transport_band の中の質量の合計（ms、幾何補間）は出力に効かない。帯全体にかかる定数倍なので、そのあとの
        # 帯の両端の補正（dB で直線）で打ち消される（2026-12-15 に確かめた。ms を算術平均や 1 に変えても差は 1e-13 dB 以下）。
        transport_band(r_ref[j], r_tgt[j], res, band, s, gamma)
        mix[j] = res * 10.0 ** (((1 - s) * t_ref[j] + s * t_tgt[j]) / 10.0)
        mix[j] *= before / mix[j].sum()
    return mix


@dataclass
class SmoothPlan:
    """ot_detilt_smooth の途中の値（アニメーションでも使う）。

    x は帯の格子（bin の単位。全フレーム共通）、u は分位点の共通の格子（0〜1）。q_ref / q_tgt は平滑化した分位関数
    （(n_frames, len(u))、bin の単位）、m_ref / m_tgt は平滑化した帯の質量の合計、mass_ref / mass_tgt は下限を足した
    質量の密度（平滑化前、(n_frames, len(x))）。trend は (傾き_base, 傾き_target) [dB]。frames は運ぶフレーム。
    q_ref_raw / q_tgt_raw / m_ref_raw / m_tgt_raw は平滑化する前の分位関数と質量の合計。taper は平滑化の効きを率で
    変えるか（weight を参照）。
    """

    x: np.ndarray
    u: np.ndarray
    q_ref: np.ndarray
    q_tgt: np.ndarray
    m_ref: np.ndarray
    m_tgt: np.ndarray
    mass_ref: np.ndarray
    mass_tgt: np.ndarray
    trend: tuple[np.ndarray, np.ndarray]
    residual: tuple[np.ndarray, np.ndarray]
    frames: np.ndarray
    q_ref_raw: np.ndarray | None = None
    q_tgt_raw: np.ndarray | None = None
    m_ref_raw: np.ndarray | None = None
    m_tgt_raw: np.ndarray | None = None
    taper: bool = True

    def weight(self, s: float) -> float:
        """率 s での平滑化の重み w(s)。taper なら 4s(1−s)（s = 0, 1 で 0、s = 0.5 で 1）、そうでなければ常に 1。

        w = 0 は平滑化なし、w = 1 は平滑化したものだけを使う。運ぶことで生じるフレームごとの揺れは、端（s = 0, 1）
        では 0 で中央で最も大きいので、効きもそれに合わせる。こうすると s = 0, 1 で base / target に戻る。
        """
        return 4.0 * s * (1.0 - s) if self.taper else 1.0

    def at(self, j: int, s: float) -> tuple[np.ndarray, float]:
        """フレーム j の、率 s での分位関数（bin の単位）と質量の合計。

        平滑化したものと平滑化前のものを w(s) で混ぜてから、base と target を率で補間する（平滑化は線形なので、
        補間した分位関数を平滑化して w(s) で混ぜるのと同じ）。質量の合計は対数で混ぜる。

        返す質量の合計は、ot_detilt_smooth の出力には効かない。帯全体にかかる定数倍なので、そのあとの帯の両端の
        補正（dB で直線）で打ち消される（2026-12-15 に確かめた。1000 倍しても差は 1e-13 dB 以下）。
        """
        w = self.weight(s)
        q_r = (1 - w) * self.q_ref_raw[j] + w * self.q_ref[j]
        q_t = (1 - w) * self.q_tgt_raw[j] + w * self.q_tgt[j]
        lm = lambda m: np.log(max(float(m), 1e-300))    # noqa: E731
        lm_r = (1 - w) * lm(self.m_ref_raw[j]) + w * lm(self.m_ref[j])
        lm_t = (1 - w) * lm(self.m_tgt_raw[j]) + w * lm(self.m_tgt[j])
        return (1 - s) * q_r + s * q_t, float(np.exp((1 - s) * lm_r + s * lm_t))


def smoothing_segments(d: Dump) -> np.ndarray:
    """時間方向の平滑化でまたがない区切り（フレームごとの番号。同じ番号のフレームどうしだけを平均する）。

    無音のフレーム（SILENT）と、有声（base と target の両方で有声）かどうかが変わる所で区切る。
    """
    key = np.where(d.state == SILENT, -1, d.voiced().astype(int))
    return np.concatenate(([0], np.cumsum(key[1:] != key[:-1])))


def smooth_in_time(v: np.ndarray, seg: np.ndarray, frames: np.ndarray, sigma: float) -> np.ndarray:
    """v（(n_frames, ...)）を、frames のフレームについて、同じ区切りの中のガウス窓（標準偏差 sigma フレーム、
    ±3σ）で平均する。sigma <= 0 なら何もしない。frames 以外の行はそのまま返す。"""
    if sigma <= 0:
        return v
    out = v.copy()
    half = int(np.ceil(3 * sigma))
    in_frames = np.zeros(len(v), dtype=bool)
    in_frames[frames] = True
    for j in frames:
        k = np.arange(max(0, j - half), min(len(v), j + half + 1))
        k = k[(seg[k] == seg[j]) & in_frames[k]]
        w = np.exp(-0.5 * ((k - j) / sigma) ** 2)
        out[j] = np.tensordot(w / w.sum(), v[k], axes=1)
    return out


def detilt_smooth_plan(d: Dump, gamma: float = 0.3, order: int = 2, lo_hz: float = LO_HZ, hi_hz: float = 1e9,
                       sigma: float = 1.0, eps: float = 0.0, nu: int = 32768, taper: bool = True) -> SmoothPlan:
    t_ref, t_tgt, r_ref, r_tgt = detilt(d, int(order), lo_hz, hi_hz)
    band = full_band(d, lo_hz, hi_hz)
    x = band_grid(band.a_ref, band.b_ref)
    u = np.linspace(0.0, 1.0, int(nu))
    frames = np.flatnonzero(d.state != SILENT)
    seg = smoothing_segments(d)

    def masses(r):
        """下限を足した質量の密度と、分位関数・質量の合計（平滑化前）。"""
        dens = np.power(np.maximum(value_at_rows(r, x), 0.0), gamma)
        dens = dens + eps * dens.mean(axis=1, keepdims=True)    # 案2: 下限（フレームの平均の密度の eps 倍）
        cdf = np.zeros_like(dens)
        cdf[:, 1:] = np.cumsum(0.5 * (dens[:, :-1] + dens[:, 1:]) * np.diff(x), axis=1)
        q = np.zeros((len(r), len(u)))
        for j in frames:
            q[j] = quantiles(x, cdf[j], u)
        return dens, q, cdf[:, -1]

    dens_ref, q_ref_raw, m_ref_raw = masses(r_ref)
    dens_tgt, q_tgt_raw, m_tgt_raw = masses(r_tgt)
    # 案1: 分位関数を時間方向に平均する（1次元の Wasserstein の重心）。質量の合計は対数で平均する
    # （質量の合計は出力に効かない。SmoothPlan.at を参照）。
    q_ref, q_tgt = smooth_in_time(q_ref_raw, seg, frames, sigma), smooth_in_time(q_tgt_raw, seg, frames, sigma)
    log_m = lambda m: np.log(np.maximum(m, 1e-300))    # noqa: E731
    m_ref = np.exp(smooth_in_time(log_m(m_ref_raw), seg, frames, sigma))
    m_tgt = np.exp(smooth_in_time(log_m(m_tgt_raw), seg, frames, sigma))
    return SmoothPlan(x, u, q_ref, q_tgt, m_ref, m_tgt, dens_ref, dens_tgt, (t_ref, t_tgt), (r_ref, r_tgt), frames,
                      q_ref_raw, q_tgt_raw, m_ref_raw, m_tgt_raw, bool(taper))


def value_at_rows(p: np.ndarray, x: np.ndarray) -> np.ndarray:
    """各行 p[j] の実数の位置 x での値（隣の点との線形補間）。(n_rows, len(x))。"""
    n = p.shape[1]
    k = np.clip(np.floor(x).astype(int), 0, n - 2)
    t = x - k
    return p[:, k] * (1.0 - t) + p[:, k + 1] * t


def density_from_quantiles(u: np.ndarray, q: np.ndarray, total: float, first: int, last: int, a: float,
                           b: float, gamma: float) -> np.ndarray:
    """分位関数 q（u での位置、bin の単位）から、bin first〜last のパワーを作る（transport_band の手順3・4と同じ）。"""
    idx = np.arange(first, last + 1)
    edges = np.concatenate(([max(a, first - 0.5)], np.minimum(b, idx + 0.5)))
    F = np.interp(edges, q, u)    # q は単調（同じ値が続く所は np.interp がどちらかを取る）
    width = np.diff(edges)
    with np.errstate(divide="ignore", invalid="ignore"):
        dens = np.where(width > 0, np.diff(F) / width, 0.0)
    return np.power(np.maximum(total * dens, 0.0), 1.0 / gamma)


def ot_detilt_smooth(d: Dump, gamma: float = 0.3, order: int = 2, lo_hz: float = LO_HZ, hi_hz: float = 1e9,
                     sigma: float = 1.0, eps: float = 0.0, nu: int = 32768, taper: float = 1.0) -> np.ndarray:
    """ot_detilt に、時間方向の平滑化（案1）と質量の下限（案2）を足したもの（2026-12-14）。

    - 案1（sigma）: base / target の分位関数を、共通の u の格子（nu 点）で求め、時間方向にガウス窓（標準偏差 sigma
      フレーム）で平均してから補間する。1次元では分位関数の平均が Wasserstein 距離での重心なので、山の高さを
      ならさずに位置だけを前後のフレームでそろえる。無音のフレームと、有声かどうかが変わる所はまたがない。
      帯の質量の合計も対数で同じように平均する。
    - taper（既定 1、2026-12-14）: 平滑化の効きを率 s に合わせて w(s) = 4s(1−s) で弱める（SmoothPlan.weight）。
      s = 0, 1 では平滑化が効かず、base / target に戻る。s = 0.5 では効きが最大で、taper = 0 と同じ結果になる。
      taper = 0 は、どの率でも平滑化したものだけを使う（2026-12-14 の最初の版。s = 0, 1 でも base / target を
      平滑化したものになり、最大 20 dB 以上ずれた）。
    - 案2（eps）: 質量（傾きを除いた残りの γ 乗）に、フレームの平均の密度の eps 倍を足してから運ぶ。密度の小さい所
      （谷や平らな高域）で分位点が大きく動くのを抑える。足した分は引かないので、谷はその高さまで浅くなる。
    - sigma = 0・eps = 0 なら ot_detilt とほぼ同じ（u を共通の格子で引くぶんの差だけ。harigane で、nu = 8192 点では
      最大 1.1 dB、32768 点では最大 0.34 dB 違った。既定は 32768 点）。
    帯の両端は、平均（両側の値の幾何補間）と一致するよう dB で直線の補正を足す。各フレームのパワーの和は平均のまま。
    """
    p = detilt_smooth_plan(d, gamma, order, lo_hz, hi_hz, sigma, eps, nu, taper=bool(taper))
    band = full_band(d, lo_hz, hi_hz)
    a, b = band.a_ref, band.b_ref
    first, last = int(np.floor(a)) + 1, int(np.ceil(b)) - 1
    s = d.sl
    t_ref, t_tgt = p.trend
    r_ref, r_tgt = p.residual
    mix = d.avg.copy()
    for j in p.frames:
        before = mix[j].sum()
        res = np.exp((1 - s) * np.log(np.maximum(r_ref[j], 1e-300)) + s * np.log(np.maximum(r_tgt[j], 1e-300)))
        q_s, m_s = p.at(j, s)    # m_s は下の両端の補正で打ち消されるので、出力に効かない
        q_s[0], q_s[-1] = a, b
        out = density_from_quantiles(p.u, q_s, m_s, first, last, a, b, gamma)
        ok = out > 0
        if ok.sum() < 2:
            continue
        # 帯の両端を平均の値に合わせる（dB で直線の補正）。
        idx = np.arange(first, last + 1)
        sh_a = 10 * np.log10(res[first] / out[0]) if out[0] > 0 else 0.0
        sh_b = 10 * np.log10(res[last] / out[-1]) if out[-1] > 0 else 0.0
        shift = sh_a + (sh_b - sh_a) * (idx - first) / max(last - first, 1)
        res[idx[ok]] = out[ok] * 10.0 ** (shift[ok] / 10.0)
        mix[j] = res * 10.0 ** (((1 - s) * t_ref[j] + s * t_tgt[j]) / 10.0)
        mix[j] *= before / mix[j].sum()
    return mix


def ot_detilt_binsmooth(d: Dump, gamma: float = 0.3, order: int = 2, lo_hz: float = LO_HZ, hi_hz: float = 1e9,
                        sigma: float = 1.0, taper: float = 1.0) -> np.ndarray:
    """ot_detilt の出力を、ビンごとに時間方向に平滑化したもの（2026-12-16。ot_detilt_smooth との比較用）。

    ot_detilt の出力の dB 包絡を、各ビンで時間方向にガウス窓（標準偏差 sigma フレーム）で平均する。窓と区切りは
    ot_detilt_smooth と同じ（smooth_in_time。無音のフレームと、有声かどうかが変わる所はまたがない）。
    ot_detilt_smooth が「パワーの配置（分位関数）」を平均するのに対し、こちらは「各周波数の強さ」を平均する。
    - taper（既定 1）: ot_detilt_smooth と同じく、平滑化の効きを w(s) = 4s(1−s) で弱める（dB で
      (1 − w)·平滑化前 + w·平滑化後）。taper = 0 なら、どの率でも平滑化したものだけを使う。
    最後に、各フレームのパワーの和を平滑化前（＝平均のパワーの和）にそろえる。
    """
    raw = ot_detilt(d, gamma, order, lo_hz, hi_hz)
    s = d.sl
    w = 4.0 * s * (1.0 - s) if taper else 1.0
    frames = np.flatnonzero(d.state != SILENT)
    y = 10.0 * np.log10(np.maximum(raw, 1e-300))
    y_s = smooth_in_time(y, smoothing_segments(d), frames, sigma)
    out = raw.copy()
    out[frames] = 10.0 ** (((1.0 - w) * y[frames] + w * y_s[frames]) / 10.0)
    out[frames] *= (raw[frames].sum(axis=1) / out[frames].sum(axis=1))[:, None]
    return out


def ref(d: Dump) -> np.ndarray:
    """揃えた base そのもの（指標の目安用。率によらず base のまま）。"""
    return d.ref


def tgt(d: Dump) -> np.ndarray:
    """揃えた target そのもの（指標の目安用）。"""
    return d.tgt


VARIANTS: dict[str, Variant] = {
    "ref": ref,
    "tgt": tgt,
    "avg": avg,
    "ot_cpp": ot_cpp,
    "ot": ot,
    "ot_full": ot_full,
    "ot_detilt": ot_detilt,
    "ot_detilt_smooth": ot_detilt_smooth,
    "ot_detilt_binsmooth": ot_detilt_binsmooth,
}


def parse_spec(spec: str) -> tuple[str, str, dict[str, float]]:
    """``名前:キー=値,キー=値`` を (表示名, 名前, params) にする。表示名は spec そのもの。"""
    name, _, rest = spec.partition(":")
    if name not in VARIANTS:
        raise SystemExit(f"知らない案です: {name}（{', '.join(VARIANTS)}）")
    params: dict[str, float] = {}
    for item in filter(None, rest.split(",")):
        k, _, v = item.partition("=")
        params[k] = float(v)
    return spec, name, params


def run(d: Dump, spec: str) -> np.ndarray:
    _, name, params = parse_spec(spec)
    return VARIANTS[name](d, **params)
