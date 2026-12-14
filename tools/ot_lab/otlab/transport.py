"""現行の OT（src/envelope_transport.cpp の transport_band / transport_envelopes）の Python 版。

C++ と同じ手順・同じ式で書いてあり、``check_repro.py`` で C++ の出力（ot.npy）と照合する。改良案は、
このファイルを直接書き換えずに、関数を組み合わせるか写して variants.py に足す（現行の再現を基準に残すため）。

1つの帯の変位補間の流れ（transport_band）:
  1. 帯の中の包絡を gamma 乗で圧縮して「質量」にし、累積（台形則）を取る（band_cdf）
  2. 両側の累積の折れ点を合わせた分位点 us で分位関数を引き（quantiles）、率 s で線形に補間する
  3. 補間した分位関数の逆関数（累積）を bin の境目で求め、差分を幅で割って密度にする
  4. 帯の質量の合計（両側の幾何補間）を掛けて 1/gamma 乗で戻す
  5. 帯の両端の値が両側の値の幾何補間になるよう、dB で直線の補正を足す
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np

from .dump import BANDS, Band, Dump


def geo_mix(a: float, b: float, w: float) -> float:
    """a と b の幾何補間（w = 0 で a、1 で b）。a, b > 0 のときだけ使う。"""
    return math.exp((1.0 - w) * math.log(a) + w * math.log(b))


def value_at(p: np.ndarray, x):
    """p の実数の位置 x での値（隣の点との線形補間）。x は数でも配列でもよい。"""
    n = len(p)
    xa = np.asarray(x, dtype=float)
    k = np.clip(np.floor(xa).astype(int), 0, n - 2)
    t = xa - k
    v = p[k] * (1.0 - t) + p[k + 1] * t
    return float(v) if np.ndim(x) == 0 else v


def band_grid(a: float, b: float) -> np.ndarray:
    """帯 [a, b] の格子: 両端と、その内側の bin。"""
    inner = np.arange(math.floor(a) + 1, math.ceil(b), dtype=float)
    inner = inner[inner < b]
    return np.concatenate(([a], inner, [b]))


def band_cdf(p: np.ndarray, a: float, b: float, gamma: float):
    """帯 [a, b] の格子 x と、その上の圧縮した密度 dens と累積質量 cdf（台形則）。"""
    x = band_grid(a, b)
    dens = np.power(np.maximum(value_at(p, x), 0.0), gamma)
    cdf = np.zeros_like(x)
    cdf[1:] = np.cumsum(0.5 * (dens[:-1] + dens[1:]) * np.diff(x))
    return x, dens, cdf


def quantiles(x: np.ndarray, cdf: np.ndarray, us: np.ndarray) -> np.ndarray:
    """分位関数: 昇順の us（0〜1）に当たる位置（累積の逆関数。区間の中は線形に補間）。"""
    total = cdf[-1]
    target = us * total
    k = np.clip(np.searchsorted(cdf, target, side="left"), 1, len(cdf) - 1)
    c0, c1 = cdf[k - 1], cdf[k]
    with np.errstate(divide="ignore", invalid="ignore"):
        a = np.where(c1 > c0, np.clip((target - c0) / (c1 - c0), 0.0, 1.0), 0.0)
    return x[k - 1] + a * (x[k] - x[k - 1])


def transport_band(ref: np.ndarray, tgt: np.ndarray, out: np.ndarray, band: Band, s: float, gamma: float) -> None:
    """1つの帯の変位補間（C++ の transport_band と同じ）。out の、補間後の帯の内側の bin を書き換える。"""
    n = len(ref)
    a_ref, b_ref, a_tgt, b_tgt = band.a_ref, band.b_ref, band.a_tgt, band.b_tgt

    def in_range(a, b):
        return b > a and a >= 0.0 and b <= n - 1

    if n < 2 or not in_range(a_ref, b_ref) or not in_range(a_tgt, b_tgt) or not gamma > 0.0:
        return

    xr, dr, cr = band_cdf(ref, a_ref, b_ref, gamma)
    xt, dt, ct = band_cdf(tgt, a_tgt, b_tgt, gamma)
    mr, mt = cr[-1], ct[-1]
    if not (mr > 0.0 and mt > 0.0) or not math.isfinite(mr) or not math.isfinite(mt):
        return

    # 変位補間: 分位関数どうしを率で線形に補間する。引く点は両側の累積の折れ点を合わせたもの。
    us = np.unique(np.concatenate((cr / mr, ct / mt)))
    qr, qt = quantiles(xr, cr, us), quantiles(xt, ct, us)
    a_s, b_s = (1.0 - s) * a_ref + s * a_tgt, (1.0 - s) * b_ref + s * b_tgt
    qs = (1.0 - s) * qr + s * qt
    qs[0], qs[-1] = a_s, b_s
    if len(qs) < 2:
        return

    # 補間後の帯の内側の bin i の幅 [i-0.5, i+0.5]（帯の端で切る）の境目。
    first, last = math.floor(a_s) + 1, math.ceil(b_s) - 1
    if last < first:
        return
    idx = np.arange(first, last + 1)
    edges = np.concatenate(([max(a_s, first - 0.5)], np.minimum(b_s, idx + 0.5)))

    # 補間後の累積 F_s（Q_s の逆関数）を境目で求める。
    j = np.clip(np.searchsorted(qs, edges, side="left") - 1, 0, len(qs) - 2)
    q0, q1 = qs[j], qs[j + 1]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(q1 > q0, np.clip((edges - q0) / (q1 - q0), 0.0, 1.0), 1.0)
    F = us[j] + t * (us[j + 1] - us[j])

    # 帯の質量の合計は率で幾何補間する。圧縮した密度を戻して（1/gamma 乗）パワーにする。
    ms = geo_mix(mr, mt, s)

    def to_power(d):
        return np.power(np.maximum(ms * d, 0.0), 1.0 / gamma)

    # 帯の両端の値を、端に当たる base 側と target 側の値の幾何補間に合わせる（dB で直線の補正）。
    def edge_db_shift(x_ref, x_tgt, d_ref, d_tgt):
        rr, rt = d_ref / mr, d_tgt / mt
        want = geo_mix(max(value_at(ref, x_ref), 1e-300), max(value_at(tgt, x_tgt), 1e-300), s)
        if not (rr > 0.0 and rt > 0.0):
            return 0.0
        p = float(to_power(1.0 / ((1.0 - s) / rr + s / rt)))
        return 10.0 * math.log10(want / p) if p > 0.0 else 0.0

    shift_a = edge_db_shift(a_ref, a_tgt, dr[0], dt[0])
    shift_b = edge_db_shift(b_ref, b_tgt, dr[-1], dt[-1])

    width = edges[1:] - edges[:-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        p = to_power((F[1:] - F[:-1]) / width)
    shift = shift_a + (shift_b - shift_a) * (idx - a_s) / (b_s - a_s)
    ok = (width > 0.0) & (p > 0.0) & np.isfinite(p)    # 質量の無い所は元のまま
    out[idx[ok]] = p[ok] * np.power(10.0, shift[ok] / 10.0)


BandFn = Callable[[np.ndarray, np.ndarray, np.ndarray, Band, float, float], None]


def transport_envelopes(d: Dump, gamma: float | None = None, band_fn: BandFn = transport_band,
                        base: np.ndarray | None = None) -> np.ndarray:
    """dump の帯ごとに band_fn で運んだ包絡を返す（C++ の transport_envelopes と同じ）。

    base は書き換える元の包絡（既定は tcmorph の平均 avg）。各フレームのパワーの和は base のまま。
    帯は dump に書いてあるもの（C++ の plan_transport_bands の結果）をそのまま使う。
    """
    g = d.gamma if gamma is None else gamma
    mix = (d.avg if base is None else base).copy()
    s = d.sl
    for j in np.flatnonzero(d.state == BANDS):
        before = mix[j].sum()
        for band in d.bands[j]:
            band_fn(d.ref[j], d.tgt[j], mix[j], band, s, g)
        mix[j] *= before / mix[j].sum()    # フレームのパワーの和は平均のまま
    return mix
