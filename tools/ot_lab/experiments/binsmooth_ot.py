"""実験（2026-12-16）: 時間方向の平滑化を、分位関数でかけるか、出力のビンごとにかけるかを比べる。

ot_detilt_smooth（s1_taper）は、base / target の分位関数（パワーの配置）を時間方向に平均してから補間する。
ot_detilt_binsmooth（b1_taper）は、ot_detilt の出力の dB 包絡を各ビンで時間方向に平均する（スペクトログラムの
時間方向のローパス）。窓（σ = 1 フレーム）、区切り、率による効きの弱め方（w(s) = 4s(1−s)）はそろえてある。

base / target だけに平滑化をかけて比べたところ（taper なし）、フォルマントの位置と帯域幅はどちらもほぼ同じで、
分位関数のほうは深い谷が 3〜5 dB 埋まり（ビンごとは 1 dB 未満）、フレーム間の変化はよく残った。モーフの出力でも
同じ傾向か、ちらつきがどれだけ減るかを見る。

使い方（リポジトリのルートで。ダンプは taper_ot.py と同じものを使う）:
  .env/bin/python tools/ot_lab/experiments/binsmooth_ot.py [<名前> ...]
出力: 率ごとの指標の表、.eval/ot_lab/binsmooth/r025/<名前>/*.wav と spec.png、.eval/ot_lab/binsmooth/r025/metrics.csv など
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from otlab import experiment    # noqa: E402

OUT = experiment.EVAL / "binsmooth"
RATES = [0.25, 0.5, 0.75]

# (名前, 使うダンプ（"anchor" か "time"）, 案)
CANDIDATES = [
    ("base", "time", "ref"),
    ("target", "time", "tgt"),
    ("anchor_avg", "anchor", "avg"),
    ("detilt", "time", "ot_detilt:gamma=0.3,order=2"),
    ("s1_taper", "time", "ot_detilt_smooth:gamma=0.3,order=2,sigma=1,taper=1"),
    ("b1_taper", "time", "ot_detilt_binsmooth:gamma=0.3,order=2,sigma=1,taper=1"),
]
SPEC_PANELS = ["base", "target", "anchor_avg", "detilt", "s1_taper", "b1_taper"]


def main() -> int:
    names = sys.argv[1:] or ["harigane", "hai"]
    for rate in RATES:
        experiment.run(names, CANDIDATES, OUT / f"r{round(rate * 100):03d}", SPEC_PANELS, rate=rate)
    return 0


if __name__ == "__main__":
    sys.exit(main())
