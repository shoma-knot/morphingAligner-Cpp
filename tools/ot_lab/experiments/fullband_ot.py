"""実験（2026-12-14）: 周波数アンカーを使わず、全帯域を変位補間でモーフィングする（愚直な1回目）。

比べるもの（どれも率 0.5、時間アンカーは使う）:
  anchor_avg      … 周波数アンカーあり、tcmorph の平均（アプリの既定）
  anchor_ot       … 周波数アンカーあり、現行の OT（5〜12 kHz）
  time_avg        … 周波数アンカーなし、tcmorph の平均（時間だけ揃えて dB で平均）
  time_full:γ     … 周波数アンカーなし、全帯域（50 Hz〜）の変位補間（ot_full）

指標は、周波数アンカーを外したダンプの base / target（時間だけ揃え、周波数はワープしていない）を共通の基準にして
測る。アンカーありのダンプの base / target はワープ済みなので、それを基準にするとアンカーなしと比べられないため。

使い方（リポジトリのルートで）:
  ./bin/ot_lab dump <セッション> --out .eval/ot_lab/<名前>_r050          --rate 0.5
  ./bin/ot_lab dump <セッション> --out .eval/ot_lab/<名前>_r050_timeonly --rate 0.5 --anchors time --range 50-24000
  .env/bin/python tools/ot_lab/experiments/fullband_ot.py <名前> [...]
出力: 指標の表、.eval/ot_lab/fullband/<名前>/*.wav と spec.png、.eval/ot_lab/fullband/metrics.csv
（2026-12-14 に、言語情報の指標（中間性・フォルマントの軌跡・MFA の尤度）を足した。base / target は、時間だけ
揃えた包絡を、モーフ後の f0 / ap で合成したもの）
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from otlab import dump as dmp    # noqa: E402
from otlab import metrics, mfa, variants    # noqa: E402
from otlab.dump import REPO_ROOT    # noqa: E402
from otlab.plotting import plt, setup_japanese_font    # noqa: E402

EVAL = REPO_ROOT / ".eval" / "ot_lab"
OUT = EVAL / "fullband"
RANGES = [(300.0, 5500.0), (5000.0, 12000.0)]
GAMMAS = [0.1, 0.3, 1.0]
COLUMNS = ["contrast", "centroid_dev_hz", "frame_diff_db", "frame_diff_ref_db"]
# 言語情報の指標（範囲によらない）。mfa_rel は、同じ f0 / ap で合成した base / target の尤度を率で補間した値との差。
LING = ["between", "out_of_lens", "f1_err_bark", "f2_err_bark", "f2_jump_ratio", "mfa_ll", "mfa_rel"]
TRANSCRIPTS = {"hai": "はい"}    # セッションに書き起こしが無い組

setup_japanese_font()


def db(x: np.ndarray) -> np.ndarray:
    return 10.0 * np.log10(np.maximum(x, 1e-300))


def candidates(anch: dmp.Dump, time: dmp.Dump) -> list[tuple[str, np.ndarray, dmp.Dump]]:
    """(名前, 包絡, 合成に使うダンプ)。f0 / ap はダンプによって違う（ap も周波数アンカーでワープされる）。"""
    out = [("base", time.ref, time), ("target", time.tgt, time),
           ("anchor_avg", anch.avg, anch), ("anchor_ot", anch.ot, anch), ("time_avg", time.avg, time)]
    for g in GAMMAS:
        out.append((f"time_full_g{g:g}", variants.run(time, f"ot_full:gamma={g}"), time))
    return out


def plot_spec(name: str, time: dmp.Dump, cands, path: Path) -> None:
    """0〜8 kHz のスペクトログラム（dB）を並べる。上段の2つは時間だけ揃えた base / target。"""
    items = [("base（時間だけ揃えた）", time.ref), ("target（時間だけ揃えた）", time.tgt)]
    items += [(n, sp) for n, sp, _ in cands if n in ("anchor_avg", "time_avg", "time_full_g0.3", "time_full_g1")]
    f = time.freqs()
    sel = f <= 8000
    t = np.asarray(time.meta["temporal_positions"])
    vmax = max(db(sp[:, sel]).max() for _, sp in items)
    fig, axes = plt.subplots(len(items) // 2, 2, figsize=(12, 2.6 * (len(items) // 2)), sharex=True, sharey=True)
    for ax, (label, sp) in zip(axes.ravel(), items):
        ax.pcolormesh(t, f[sel], db(sp[:, sel]).T, vmin=vmax - 70, vmax=vmax, cmap="viridis", shading="auto")
        ax.set_title(label, fontsize=10)
    for ax in axes[:, 0]:
        ax.set_ylabel("周波数 [Hz]")
    for ax in axes[-1]:
        ax.set_xlabel("時刻 [s]（モーフ後）")
    fig.suptitle(f"{name}（率 0.5）")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def main() -> int:
    names = sys.argv[1:] or ["harigane", "hai"]
    rows = []
    for name in names:
        anch = dmp.load(EVAL / f"{name}_r050")
        time = dmp.load(EVAL / f"{name}_r050_timeonly")
        assert anch.ref.shape == time.ref.shape, "時間の格子が違います（率と時間アンカーを同じにしてください）"
        cands = candidates(anch, time)
        out = OUT / name
        out.mkdir(parents=True, exist_ok=True)
        wavs = {cname: d.synth(sp, out / f"{cname}.wav") for cname, sp, d in cands}
        text = TRANSCRIPTS.get(name) or time.transcript()
        print(f"\n{name}: MFA で整列中（書き起こし「{text}」）...", flush=True)
        scores = mfa.score(wavs, text)
        want = (1 - time.sl) * scores["base"]["mfa_ll"] + time.sl * scores["target"]["mfa_ll"]
        for cname in scores:
            scores[cname]["mfa_rel"] = scores[cname]["mfa_ll"] - want

        for lo, hi in RANGES:
            print(f"\n{name}  包絡の形 {lo:g}〜{hi:g} Hz（基準: 時間だけ揃えた base / target）")
            print(f"  {'方式':<16}" + "".join(f"{c:>18}" for c in COLUMNS))
            for cname, sp, _ in cands:
                m = metrics.evaluate(time, sp, lo, hi)
                m.update(scores[cname])
                print(f"  {cname:<16}" + "".join(f"{m[c]:>18.3f}" for c in COLUMNS))
                rows.append({"pair": name, "method": cname, **m})
        print(f"\n{name}  言語情報（中間性・フォルマントは 50〜8000 Hz / 有声のフレーム、MFA は WAV 全体）")
        print(f"  {'方式':<16}" + "".join(f"{c:>14}" for c in LING))
        for r in rows[-len(cands):]:
            print(f"  {r['method']:<16}" + "".join(f"{r.get(c, float('nan')):>14.3f}" for c in LING))
        plot_spec(name, time, cands, out / "spec.png")
        print(f"  WAV と図: {out}")

    with open(OUT / "metrics.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
