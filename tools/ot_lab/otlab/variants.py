"""比べる混ぜ方の一覧。改良案はここに関数を書き、VARIANTS に1行足す。

各案は ``fn(d: Dump, **params) -> np.ndarray`` で、dump の入力（d.ref / d.tgt / d.avg / d.bands など）から
(n_frames, n_bins) の線形パワーの包絡を返す。params は run.py の ``名前:キー=値,キー=値`` で渡る（値は数）。

フレームの帯は d.bands（C++ が決めたもの）を使う。帯の決め方そのものを変える案は、d.bands を使わずに
自分で決めてよい（そのときは d.meta の値や d.freqs() を使う）。
"""

from __future__ import annotations

from typing import Callable

import numpy as np

from .dump import Dump
from .transport import transport_envelopes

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


VARIANTS: dict[str, Variant] = {
    "avg": avg,
    "ot_cpp": ot_cpp,
    "ot": ot,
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
