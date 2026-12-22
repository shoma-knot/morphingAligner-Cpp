"""実験（2026-12-14）: ot_detilt_smooth の時間方向の平滑化の効きを、率で変える（taper）。

最初の版（taper = 0）は、base / target の分位関数を先に平滑化してから補間していたので、率 0 と 1 でも base /
target に戻らなかった（最大 20 dB 以上ずれた）。taper = 1（既定）は平滑化の効きを w(s) = 4s(1−s) で弱め、率 0 と
1 では平滑化が効かない。率 0.5 では両者は同じ。端に近い率 0.25 と 0.75 で、ちらつきが戻らないかを確かめる。

使い方（リポジトリのルートで。先に率 0.25 / 0.5 / 0.75 のダンプを、周波数アンカーあり（<名前>_r025 など）と
--anchors time（<名前>_r025_timeonly など）で書き出しておく）:
  .env/bin/python tools/ot_lab/experiments/taper_ot.py [<名前> ...]
出力: 率ごとの指標の表、.eval/ot_lab/taper/r025/<名前>/*.wav と spec.png、.eval/ot_lab/taper/r025/metrics.csv など
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from otlab import experiment    # noqa: E402

OUT = experiment.EVAL / "taper"
RATES = [0.25, 0.5, 0.75]
D = "ot_detilt_smooth:gamma=0.3,order=2,sigma=1"

# (名前, 使うダンプ（"anchor" か "time"）, 案)
CANDIDATES = [
    ("base", "time", "ref"),
    ("target", "time", "tgt"),
    ("anchor_avg", "anchor", "avg"),
    ("time_avg", "time", "avg"),
    ("detilt", "time", "ot_detilt:gamma=0.3,order=2"),
    ("s1_flat", "time", f"{D},taper=0"),
    ("s1_taper", "time", f"{D},taper=1"),
]
SPEC_PANELS = ["base", "target", "anchor_avg", "detilt", "s1_flat", "s1_taper"]


def main() -> int:
    names = sys.argv[1:] or ["harigane", "hai"]
    for rate in RATES:
        experiment.run(names, CANDIDATES, OUT / f"r{round(rate * 100):03d}", SPEC_PANELS, rate=rate)
    return 0


if __name__ == "__main__":
    sys.exit(main())
