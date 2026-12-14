"""混ぜた包絡の評価の指標。

どの指標も、周波数の範囲（既定は dump の OT の範囲）と、無音でないフレーム（frame_state が SILENT 以外）
だけで測る。「補間した値」は、揃えた base / target（ref / tgt）で同じ量を測り、率 s で線形に補間したもの。
平均（tcmorph のまま）は山が低く広くなり、時間方向にもならされる。それがどれだけ戻るかを見る。

- contrast: 凹凸の強さの、補間した値に対する比（1 に近いほど良い。平均は 1 より小さくなる）。
  凹凸の強さは、範囲の dB 包絡から両端を結ぶ直線を引き、周期 300 Hz 以上の構造を DST-I で表したときの
  係数（k = 1 を除く）の大きさ。src/morphing.cpp の envelope_contrast と同じ作り（範囲だけ変えられる）。
  DEVLOG の「凹凸 A」（DCT のエネルギーの比）とは定義が違うので、値はそのまま比べられない。
- centroid_dev_hz: パワーで重み付けした周波数の平均（重心）の、補間した値からのずれの絶対値 [Hz]。
- frame_diff_db: 隣り合うフレームの dB 包絡の差の RMS の平均 [dB]。frame_diff_ref_db がその補間した値
  （時間方向のなめらかさの基準。平均は小さめ、強すぎる運び方は大きめに出る）。
- change_db: 平均（avg）からの dB の差の RMS [dB]。その方法がどれだけ形を変えたかの目安。
"""

from __future__ import annotations

import math

import numpy as np

from .dump import SILENT, Dump

MIN_PERIOD_HZ = 300.0


def _db(x: np.ndarray) -> np.ndarray:
    return 10.0 * np.log10(np.maximum(x, 1e-300))


def _range_bins(d: Dump, lo_hz: float, hi_hz: float) -> tuple[int, int]:
    f = d.freqs()
    first = int(np.searchsorted(f, lo_hz, side="left"))
    last = int(np.searchsorted(f, hi_hz, side="right")) - 1
    return first, min(last, len(f) - 1)


def _dst_basis(count: int, df: float) -> np.ndarray | None:
    """両端を含む count 点の範囲の、内側の点に対する DST-I（正規直交）の基底 k = 2..K（行が基底）。"""
    n = count - 2
    K = min(n, math.floor(2.0 * (count - 1) * df / MIN_PERIOD_HZ))
    if n < 4 or K < 2:
        return None
    i = np.arange(1, n + 1)
    k = np.arange(2, K + 1)[:, None]
    return math.sqrt(2.0 / (n + 1)) * np.sin(np.pi * k * i / (n + 1))


def _contrast(sp: np.ndarray, first: int, last: int, basis: np.ndarray) -> np.ndarray:
    """フレームごとの凹凸の強さ。sp は (n_frames, n_bins)。"""
    y = _db(sp[:, first:last + 1])
    m = y.shape[1] - 1
    line = y[:, :1] + (y[:, -1:] - y[:, :1]) * (np.arange(m + 1) / m)
    inner = (y - line)[:, 1:-1]
    return np.linalg.norm(inner @ basis.T, axis=1)


def _centroid(sp: np.ndarray, f: np.ndarray) -> np.ndarray:
    w = sp.sum(axis=1)
    return (sp * f).sum(axis=1) / np.where(w > 0, w, 1.0)


def _frame_diff(sp_db: np.ndarray, frames: np.ndarray) -> float:
    """隣り合うフレーム（どちらも frames に入るもの）の dB の差の RMS の平均。"""
    keep = np.zeros(len(sp_db), dtype=bool)
    keep[frames] = True
    pair = keep[:-1] & keep[1:]
    if not pair.any():
        return float("nan")
    d = np.diff(sp_db, axis=0)[pair]
    return float(np.sqrt((d ** 2).mean(axis=1)).mean())


def evaluate(d: Dump, sp: np.ndarray, lo_hz: float | None = None, hi_hz: float | None = None) -> dict[str, float]:
    lo, hi = d.range_hz
    lo = lo if lo_hz is None else lo_hz
    hi = hi if hi_hz is None else hi_hz
    first, last = _range_bins(d, lo, hi)
    frames = np.flatnonzero(d.state != SILENT)
    s = d.sl
    f = d.freqs()[first:last + 1]
    cut = lambda x: x[frames, first:last + 1]    # noqa: E731

    out: dict[str, float] = {"frames": float(len(frames)), "lo_hz": lo, "hi_hz": hi}

    basis = _dst_basis(last - first + 1, d.hz_per_bin)
    if basis is not None:
        c = _contrast(sp[frames], first, last, basis)
        c_ref = (1 - s) * _contrast(d.ref[frames], first, last, basis) + s * _contrast(d.tgt[frames], first, last, basis)
        valid = c_ref > 0
        out["contrast"] = float((c[valid] / c_ref[valid]).mean())

    cen = _centroid(cut(sp), f)
    cen_ref = (1 - s) * _centroid(cut(d.ref), f) + s * _centroid(cut(d.tgt), f)
    out["centroid_dev_hz"] = float(np.abs(cen - cen_ref).mean())

    band = slice(first, last + 1)
    out["frame_diff_db"] = _frame_diff(_db(sp[:, band]), frames)
    out["frame_diff_ref_db"] = (1 - s) * _frame_diff(_db(d.ref[:, band]), frames) + s * _frame_diff(
        _db(d.tgt[:, band]), frames)

    diff = _db(cut(sp)) - _db(cut(d.avg))
    out["change_db"] = float(np.sqrt((diff ** 2).mean()))
    return out
