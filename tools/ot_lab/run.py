"""案を dump ごとに走らせ、指標を表と CSV に出す。--synth なら WAV も作る。

使い方:
  .env/bin/python tools/ot_lab/run.py <dump のフォルダ> [...] [--variants avg,ot,ot:gamma=0.5]
                                    [--range 下限-上限] [--synth] [--csv 出力.csv]

案の名前と引数は otlab/variants.py。WAV は <dump>/variants/<案>.wav に書く（聴き比べ用）。
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from otlab import dump as dmp    # noqa: E402
from otlab import metrics, variants    # noqa: E402

COLUMNS = ["contrast", "centroid_dev_hz", "frame_diff_db", "frame_diff_ref_db", "change_db"]


def safe_name(spec: str) -> str:
    return re.sub(r"[^0-9A-Za-z_.=-]+", "_", spec)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--variants", default="avg,ot", help="コンマで区切った案（例: avg,ot,ot:gamma=0.5）")
    ap.add_argument("--range", help="指標を測る範囲 [Hz]（既定: dump の OT の範囲）")
    ap.add_argument("--synth", action="store_true", help="案ごとに WAV を作る")
    ap.add_argument("--csv", help="指標を書く CSV")
    args = ap.parse_args()

    # "ot:gamma=0.3,..." のように案の中にもコンマがあるので、"名前:" の前で区切る。
    specs = re.split(r",(?=[A-Za-z_][A-Za-z0-9_]*(?::|,|$))", args.variants)
    lo = hi = None
    if args.range:
        lo, hi = (float(v) for v in args.range.split("-"))

    rows = []
    for p in args.dirs:
        d = dmp.load(p)
        print(f"\n{d.name}（sl = {d.sl}, γ = {d.gamma}, OT の範囲 {d.range_hz[0]:g}〜{d.range_hz[1]:g} Hz）")
        print(f"  {'案':<24}" + "".join(f"{c:>18}" for c in COLUMNS))
        for spec in specs:
            sp = variants.run(d, spec)
            m = metrics.evaluate(d, sp, lo, hi)
            print(f"  {spec:<24}" + "".join(f"{m.get(c, float('nan')):>18.3f}" for c in COLUMNS))
            rows.append({"dump": d.name, "variant": spec, **m})
            if args.synth:
                d.synth(sp, d.dir / "variants" / f"{safe_name(spec)}.wav")
        if args.synth:
            print(f"  WAV: {d.dir / 'variants'}")

    if args.csv:
        keys = list(dict.fromkeys(k for r in rows for k in r))
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(rows)
        print(f"\nCSV: {args.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
