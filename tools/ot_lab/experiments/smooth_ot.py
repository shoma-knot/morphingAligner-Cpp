"""実験（2026-12-14）: 傾きを除いた全帯域の変位補間（ot_detilt）に、時間方向の平滑化と質量の下限を足す。

ot_detilt（2次、γ = 0.3）は、言語情報の指標は周波数アンカーありの平均と同じくらいだったが、フレーム間の差が基準を
上回った（ちらつき）。ot_detilt_smooth で次の2つを試す。
  案1（sigma）: base / target の分位関数を時間方向にガウス窓で平均する（1次元の Wasserstein の重心）
  案2（eps）  : 質量に、フレームの平均の密度の eps 倍の下限を足す
フレーム間の差は、基準（揃えた base / target のフレーム間の差を補間した値）に近いのが良い。下回るのは、平均と同じく
時間方向にならしすぎている。

使い方（リポジトリのルートで。ダンプの作り方は fullband_ot.py と同じ）:
  .env/bin/python tools/ot_lab/experiments/smooth_ot.py [<名前> ...]
出力: 指標の表、.eval/ot_lab/smooth/<名前>/*.wav と spec.png、.eval/ot_lab/smooth/metrics.csv
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from otlab import experiment    # noqa: E402

OUT = experiment.EVAL / "smooth"
D = "ot_detilt_smooth:gamma=0.3,order=2"

# (名前, 使うダンプ（"anchor" か "time"）, 案)
CANDIDATES = [
    ("base", "time", "ref"),
    ("target", "time", "tgt"),
    ("anchor_avg", "anchor", "avg"),
    ("time_avg", "time", "avg"),
    ("detilt", "time", "ot_detilt:gamma=0.3,order=2"),
    ("s0.5", "time", f"{D},sigma=0.5"),
    ("s1", "time", f"{D},sigma=1"),
    ("s2", "time", f"{D},sigma=2"),
    ("e0.1", "time", f"{D},sigma=0,eps=0.1"),
    ("e0.3", "time", f"{D},sigma=0,eps=0.3"),
    ("s0.5_e0.1", "time", f"{D},sigma=0.5,eps=0.1"),
    ("s1_e0.1", "time", f"{D},sigma=1,eps=0.1"),
    ("o4_s1", "time", "ot_detilt_smooth:gamma=0.3,order=4,sigma=1"),
]
SPEC_PANELS = ["base", "target", "anchor_avg", "detilt", "s1", "s0.5_e0.1"]


def main() -> int:
    experiment.run(sys.argv[1:] or ["harigane", "hai"], CANDIDATES, OUT, SPEC_PANELS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
