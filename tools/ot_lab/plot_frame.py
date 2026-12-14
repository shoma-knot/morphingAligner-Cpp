"""1フレームの包絡を、揃えた base / target・平均・各案で重ねて描く（PNG）。

使い方:
  .env/bin/python tools/ot_lab/plot_frame.py <dump のフォルダ> [--frame j] [--variants ot,ot:gamma=1]
                                           [--range 下限-上限] [--out 出力.png]

--frame を省くと、平均の重心のずれがいちばん大きいフレームを選ぶ。帯（補間後の位置）は灰色の縦線で示す。
出力の既定は <dump>/plots/frame_<j>.png。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt    # noqa: E402
import numpy as np    # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from otlab import dump as dmp    # noqa: E402
from otlab import variants    # noqa: E402

# 日本語の凡例を出すため、同梱のフォントがあれば使う。
_FONT = Path(__file__).resolve().parents[2] / "font" / "Gen Interface JP" / "GenInterfaceJP-Regular.ttf"
if _FONT.exists():
    matplotlib.font_manager.fontManager.addfont(str(_FONT))
    plt.rcParams["font.family"] = matplotlib.font_manager.FontProperties(fname=str(_FONT)).get_name()


def db(x: np.ndarray) -> np.ndarray:
    return 10.0 * np.log10(np.maximum(x, 1e-300))


def worst_frame(d: dmp.Dump, lo: float, hi: float) -> int:
    f = d.freqs()
    sel = (f >= lo) & (f <= hi)

    def cen(sp):
        w = sp[:, sel]
        return (w * f[sel]).sum(axis=1) / np.maximum(w.sum(axis=1), 1e-300)

    dev = np.abs(cen(d.avg) - ((1 - d.sl) * cen(d.ref) + d.sl * cen(d.tgt)))
    dev[d.state == dmp.SILENT] = -1
    return int(dev.argmax())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir")
    ap.add_argument("--frame", type=int)
    ap.add_argument("--variants", default="ot")
    ap.add_argument("--range", help="描く範囲 [Hz]（既定: OT の範囲の少し外まで）")
    ap.add_argument("--out")
    args = ap.parse_args()

    d = dmp.load(args.dir)
    lo, hi = d.range_hz
    if args.range:
        lo, hi = (float(v) for v in args.range.split("-"))
    j = worst_frame(d, lo, hi) if args.frame is None else args.frame
    specs = re.split(r",(?=[A-Za-z_][A-Za-z0-9_]*(?::|,|$))", args.variants) if args.variants else []
    f = d.freqs()

    fig, ax = plt.subplots(figsize=(10, 5))
    # base / target は細い薄い線、案は太い線（base / target と重ならない色）。
    ax.plot(f, db(d.ref[j]), color="tab:blue", lw=0.9, alpha=0.55, label="base（揃えた後）")
    ax.plot(f, db(d.tgt[j]), color="tab:orange", lw=0.9, alpha=0.55, label="target（揃えた後）")
    ax.plot(f, db(d.avg[j]), color="black", lw=1.5, ls="--", label="平均（tcmorph）")
    colors = ["tab:green", "tab:red", "tab:purple", "tab:brown", "tab:pink", "tab:olive", "tab:cyan"]
    for k, spec in enumerate(specs):
        ax.plot(f, db(variants.run(d, spec)[j]), color=colors[k % len(colors)], lw=1.6, label=spec)
    s = d.sl
    for b in d.bands[j]:
        for x in ((1 - s) * b.a_ref + s * b.a_tgt, (1 - s) * b.b_ref + s * b.b_tgt):
            ax.axvline(x * d.hz_per_bin, color="gray", lw=0.6, alpha=0.6)
    margin = 0.1 * (hi - lo)
    ax.set_xlim(max(0, lo - margin), hi + margin)
    sel = (f >= lo) & (f <= hi)
    ys = np.concatenate([db(a[j])[sel] for a in (d.ref, d.tgt, d.avg)])
    ax.set_ylim(np.percentile(ys, 1) - 10, ys.max() + 5)
    ax.set_xlabel("周波数 [Hz]（中間の軸）")
    ax.set_ylabel("パワー [dB]")
    state = ["無音", "帯を決められない", "運ぶ帯が無い", f"帯 {len(d.bands[j])} 個"][d.state[j]]
    ax.set_title(f"{d.name}  フレーム {j}（{d.meta['temporal_positions'][j]:.3f} s、{state}）  sl = {s}")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(alpha=0.3)

    out = Path(args.out) if args.out else d.dir / "plots" / f"frame_{j:04d}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
