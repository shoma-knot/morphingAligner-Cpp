"""現行の OT の Python 版（otlab.transport）が、C++ の出力（ot.npy）を再現するかを確かめる。

使い方: .env/bin/python tools/ot_lab/check_repro.py <dump のフォルダ> [...]
各フォルダについて、OT で運んだフレームの dB の差の最大を出す。許容（既定 1e-6 dB）を超えたら終了コード 1。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from otlab import dump as dmp    # noqa: E402
from otlab.transport import transport_envelopes    # noqa: E402


def db(x: np.ndarray) -> np.ndarray:
    return 10.0 * np.log10(np.maximum(x, 1e-300))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--tol-db", type=float, default=1e-6)
    args = ap.parse_args()

    ok = True
    for p in args.dirs:
        d = dmp.load(p)
        py = transport_envelopes(d)
        diff = np.abs(db(py) - db(d.ot))
        worst = float(diff.max())
        j, b = np.unravel_index(int(diff.argmax()), diff.shape)
        changed = int((np.abs(db(d.ot) - db(d.avg)) > 1e-9).any(axis=1).sum())
        mark = "OK" if worst <= args.tol_db else "NG"
        ok &= worst <= args.tol_db
        print(f"[{mark}] {d.name}: 最大の差 {worst:.3g} dB（フレーム {j}, bin {b}）。"
              f"OT で形が変わったフレーム {changed} / {len(d.state)}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
