"""実験（2026-12-14）: 傾きを除いてから全帯域を変位補間する（ot_detilt）。

全帯域の変位補間（ot_full）では、base と target の傾き（低域と高域の比）の違いに引っぱられて、質量が周波数を
またいで遠くまで動いた（experiments/fullband_ot.py）。ot_detilt は、フレームごとに包絡の大まかな形（メル周波数の
DCT の 0〜order 次）を base / target で別々に引いてから運び、傾きは dB で線形に補間して戻す。

比べるもの（率 0.5、時間アンカーは使う）: 時間だけ揃えた base / target、周波数アンカーありの平均と現行の OT、
周波数アンカーなしの平均、ot_full（γ = 0.1 / 0.3）、ot_detilt（次数と γ と範囲を変える）。
指標の基準は、周波数アンカーを外したダンプの base / target（fullband_ot.py と同じ）。

使い方（リポジトリのルートで。ダンプの作り方は fullband_ot.py と同じ）:
  .env/bin/python tools/ot_lab/experiments/detilt_ot.py [<名前> ...]
出力: 指標の表、.eval/ot_lab/detilt/<名前>/*.wav と spec.png、.eval/ot_lab/detilt/metrics.csv
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from otlab import experiment    # noqa: E402

OUT = experiment.EVAL / "detilt"

# (名前, 使うダンプ（"anchor" か "time"）, 案)
CANDIDATES = [
    ("base", "time", "ref"),
    ("target", "time", "tgt"),
    ("anchor_avg", "anchor", "avg"),
    ("anchor_ot", "anchor", "ot_cpp"),
    ("time_avg", "time", "avg"),
    ("full_g0.1", "time", "ot_full:gamma=0.1"),
    ("full_g0.3", "time", "ot_full:gamma=0.3"),
    ("detilt_o1_g0.3", "time", "ot_detilt:gamma=0.3,order=1"),
    ("detilt_o2_g0.1", "time", "ot_detilt:gamma=0.1,order=2"),
    ("detilt_o2_g0.3", "time", "ot_detilt:gamma=0.3,order=2"),
    ("detilt_o2_g0.5", "time", "ot_detilt:gamma=0.5,order=2"),
    ("detilt_o2_g1", "time", "ot_detilt:gamma=1,order=2"),
    ("detilt_o4_g0.3", "time", "ot_detilt:gamma=0.3,order=4"),
    ("detilt_o2_g0.3_8k", "time", "ot_detilt:gamma=0.3,order=2,hi_hz=8000"),
]
SPEC_PANELS = ["base", "target", "anchor_avg", "time_avg", "full_g0.3", "detilt_o2_g0.3"]


def main() -> int:
    experiment.run(sys.argv[1:] or ["harigane", "hai"], CANDIDATES, OUT, SPEC_PANELS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
