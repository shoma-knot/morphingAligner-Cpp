"""比べる混ぜ方の一覧。改良案はここに関数を書き、VARIANTS に1行足す。

各案は ``fn(d: Dump, **params) -> np.ndarray`` で、dump の入力（d.ref / d.tgt / d.avg / d.bands など）から
(n_frames, n_bins) の線形パワーの包絡を返す。params は run.py の ``名前:キー=値,キー=値`` で渡る（値は数）。

フレームの帯は d.bands（C++ が決めたもの）を使う。帯の決め方そのものを変える案は、d.bands を使わずに
自分で決めてよい（そのときは d.meta の値や d.freqs() を使う）。
"""

from __future__ import annotations

from typing import Callable

import numpy as np

from .dump import SILENT, Band, Dump
from .transport import transport_band, transport_envelopes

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
    n = d.ref.shape[1]
    a = max(lo_hz / d.hz_per_bin, 1.0)
    b = min(hi_hz / d.hz_per_bin, float(n - 1))
    band = Band(a, b, a, b)
    mix = d.avg.copy()
    s = d.sl
    for j in np.flatnonzero(d.state != SILENT):
        before = mix[j].sum()
        transport_band(d.ref[j], d.tgt[j], mix[j], band, s, gamma)
        mix[j] *= before / mix[j].sum()
    return mix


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
