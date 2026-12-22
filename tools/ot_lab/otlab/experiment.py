"""実験のスクリプト（experiments/*.py）が共通に使う、比べて表にする部分。

周波数アンカーありのダンプ（<名前>_r<率>、既定 r050）と、外したダンプ（<名前>_r<率>_timeonly）の両方を読み、案ごとに包絡を
作って WAV にし、MFA の尤度と指標を測って表と CSV とスペクトログラムの図を出す。指標の基準は、周波数アンカーを
外したダンプの base / target（時間だけ揃え、周波数はワープしていない）。
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

import numpy as np

from . import dump as dmp
from . import metrics, mfa, variants, voice
from .dump import REPO_ROOT
from .plotting import plt, setup_japanese_font

EVAL = REPO_ROOT / ".eval" / "ot_lab"
RANGES = [(300.0, 5500.0), (5000.0, 12000.0)]
LING = ["between", "out_of_lens", "f1_err_bark", "f2_err_bark", "f2_jump_ratio", "mfa_rel"]
FORM_NOISE = ["centroid_dev_hz", "contrast", "frame_diff_ratio", "hi_noise_rel_db", "hi_flicker_ratio", "jag_ratio",
              "cpps_rel"]
TRANSCRIPTS = {"hai": "はい"}    # セッションに書き起こしが無い組


def db(x: np.ndarray) -> np.ndarray:
    return 10.0 * np.log10(np.maximum(x, 1e-300))


def plot_spec(name: str, time: dmp.Dump, envs: dict[str, np.ndarray], panels: list[str], path: Path) -> None:
    """0〜8 kHz のスペクトログラム（dB）を2列に並べる。"""
    setup_japanese_font()
    f = time.freqs()
    sel = f <= 8000
    t = np.asarray(time.meta["temporal_positions"])
    vmax = max(db(envs[n][:, sel]).max() for n in panels)
    rows = (len(panels) + 1) // 2
    fig, axes = plt.subplots(rows, 2, figsize=(12, 2.6 * rows), sharex=True, sharey=True, squeeze=False)
    for ax in axes.ravel()[len(panels):]:
        ax.set_visible(False)
    for ax, n in zip(axes.ravel(), panels):
        ax.pcolormesh(t, f[sel], db(envs[n][:, sel]).T, vmin=vmax - 70, vmax=vmax, cmap="viridis", shading="auto")
        ax.set_title(n, fontsize=10)
    for ax in axes[:, 0]:
        ax.set_ylabel("周波数 [Hz]")
    for ax in axes[-1]:
        ax.set_xlabel("時刻 [s]（モーフ後）")
    fig.suptitle(f"{name}（率 {time.sl:g}）")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def run(names: list[str], candidates: list[tuple[str, str, str]], out_root: Path, panels: list[str],
        rate: float = 0.5) -> list[dict]:
    """candidates は (名前, 使うダンプ（"anchor" か "time"）, 案)。名前 "base" と "target" は、MFA の尤度と CPPS の
    基準に使うので必ず入れる。表は2つ出す（言語情報、包絡の形とノイズ感）。見出しの印は metrics.DIRECTIONS。
    CSV には、包絡の形の指標を RANGES の範囲ごとに書く。rate はダンプの率（5軸とも同じ率で書き出したもの。
    `bin/ot_lab dump ... --rate 0.25` なら <名前>_r025 と <名前>_r025_timeonly を用意する）。"""
    rows = []
    tag = f"r{round(rate * 100):03d}"
    for name in names:
        dumps = {"anchor": dmp.load(EVAL / f"{name}_{tag}"), "time": dmp.load(EVAL / f"{name}_{tag}_timeonly")}
        time = dumps["time"]
        assert dumps["anchor"].ref.shape == time.ref.shape, "時間の格子が違います"
        out = out_root / name
        out.mkdir(parents=True, exist_ok=True)

        envs, wavs = {}, {}
        for cname, which, spec in candidates:
            d = dumps[which]
            envs[cname] = variants.run(d, spec)
            wavs[cname] = d.synth(envs[cname], out / f"{re.sub(r'[^0-9A-Za-z_.-]+', '_', cname)}.wav")
        text = TRANSCRIPTS.get(name) or time.transcript()
        print(f"\n{name}: MFA で整列中（書き起こし「{text}」）...", flush=True)
        scores = mfa.score(wavs, text)
        cpps = {c: voice.cpps(w) for c, w in wavs.items()}
        s = time.sl
        want_ll = (1 - s) * scores["base"]["mfa_ll"] + s * scores["target"]["mfa_ll"]
        want_cpps = (1 - s) * cpps["base"] + s * cpps["target"]

        start = len(rows)
        for lo, hi in RANGES:
            for cname, which, spec in candidates:
                m = metrics.evaluate(time, envs[cname], lo, hi, ap=dumps[which].ap)
                m.update(scores[cname])
                m["mfa_rel"] = m["mfa_ll"] - want_ll
                m["cpps"] = cpps[cname]
                m["cpps_rel"] = cpps[cname] - want_cpps
                rows.append({"pair": name, "rate": s, "method": cname, "spec": spec, "lo_hz": lo, "hi_hz": hi, **m})
        low = rows[start:start + len(candidates)]    # 包絡の形は 300〜5500 Hz の行で表に出す
        print_table(f"{name}（率 {s:g}）  言語情報（中間性・フォルマントは 50〜8000 Hz / 有声のフレーム、MFA は WAV 全体）",
                    low, LING)
        print_table(f"{name}（率 {s:g}）  包絡の形（300〜5500 Hz）とノイズ感", low, FORM_NOISE)
        plot_spec(name, time, envs, panels, out / "spec.png")
        print(f"  WAV と図: {out}")

    with open(out_root / "metrics.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader()
        w.writerows(rows)
    return rows


def print_table(title: str, rows: list[dict], cols: list[str]) -> None:
    """見出しに良い向きの印（↑ / ↓ / →1）を付けた表を出す。"""
    print(f"\n{title}")
    print(f"  {'方式':<22}" + "".join(f"{metrics.header(c):>17}" for c in cols))
    for r in rows:
        print(f"  {r['method']:<22}" + "".join(f"{r.get(c, float('nan')):>17.3f}" for c in cols))
