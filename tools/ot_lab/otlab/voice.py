"""WAV から測る声の指標（parselmouth＝Praat）。

- cpps: CPPS（Cepstral Peak Prominence, smoothed）[dB]。平滑化したパワーケプストラムで、F0 の位置のピークが、
  ケプストラムの傾き（回帰直線）よりどれだけ高いか。声の雑音っぽさ（気息性など）の標準的な指標で、低いほど
  雑音っぽい。Praat の既定に近い設定（ピッチの探索範囲 60〜330 Hz、時間方向 10 ms・ケフレンシー方向 1 ms の平滑化、
  傾きは指数減衰で robust に当てはめる）。
"""

from __future__ import annotations

from pathlib import Path

import parselmouth
from parselmouth.praat import call


def cpps(wav: str | Path) -> float:
    snd = parselmouth.Sound(str(wav))
    cep = call(snd, "To PowerCepstrogram", 60, 0.002, 5000, 50)
    return float(call(cep, "Get CPPS", True, 0.01, 0.001, 60, 330, 0.05, "Parabolic", 0.001, 0.05,
                      "Exponential decay", "Robust slow"))
