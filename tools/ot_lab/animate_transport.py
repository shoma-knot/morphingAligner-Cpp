"""変位補間の様子をアニメーション（GIF か MP4）にする。

使い方:
  .env/bin/python tools/ot_lab/animate_transport.py <dump のフォルダ> [--variant ot_full:gamma=0.3]
      [--sweep rate|time] [--frame j | --time 秒] [--rate r] [--steps 41] [--fps 12] [--fmax 8000]
      [--quantiles 24] [--out 出力.gif|.mp4]

--sweep rate（既定）: 1つのフレームで、スペクトルの率 s を 0 → 1 → 0 と動かす。3段の図を描く。
  上: dB の包絡。揃えた base / target（細線）、平均（破線）、案（太線）
  中: OT が運ぶ「質量」（パワーの γ 乗を、帯の中で面積 1 にそろえた密度）。base / target と、その率の案
  下: 分位点の軌跡。横軸は周波数、縦軸は率。各分位点（質量の累積が u になる位置）は、base の位置（s = 0）から
      target の位置（s = 1）へ直線で動く（これが変位補間）。横線が今の率、点が今の分位点の位置
  分位点の軌跡を描くのは、案が ot_full か ot のとき（帯がわかるもの）だけ。
--sweep time: 率を --rate（既定はダンプの率）に固定して、フレームを頭から順に送る。上は dB の包絡、下は案の
  スペクトログラムと今の時刻。時間方向のちらつきを見るのに使う。

--frame / --time を省くと、base と target の包絡がいちばん違う有声のフレーム（メルケプストラム距離が最大）を選ぶ。
出力の既定は <dump>/anim/<案>_frame<j>.gif（time のときは <案>_time_r<率>.gif）。
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from otlab import dump as dmp    # noqa: E402
from otlab import metrics, variants    # noqa: E402
from otlab.plotting import plt, setup_japanese_font    # noqa: E402
from otlab.transport import band_cdf, quantiles    # noqa: E402

from matplotlib import animation    # noqa: E402

BASE_COLOR, TARGET_COLOR, VARIANT_COLOR = "tab:blue", "tab:orange", "tab:red"


def db(x: np.ndarray) -> np.ndarray:
    return 10.0 * np.log10(np.maximum(x, 1e-300))


def pick_frame(d: dmp.Dump) -> int:
    """base と target がいちばん違う、無音でない有声のフレーム。"""
    ok = np.flatnonzero((d.state != dmp.SILENT) & d.voiced())
    if len(ok) == 0:
        ok = np.arange(len(d.state))
    c_b, c_t = metrics.mel_cepstrum(d, d.ref[ok]), metrics.mel_cepstrum(d, d.tgt[ok])
    return int(ok[np.argmax(metrics.mel_dist(c_b, c_t))])


def transport_bands(d: dmp.Dump, j: int, spec: str) -> tuple[list[dmp.Band], float] | None:
    """案が運ぶ帯（bin の単位）と γ。帯のわからない案は None。"""
    _, name, params = variants.parse_spec(spec)
    n = d.ref.shape[1]
    if name == "ot_full":
        lo, hi = params.get("lo_hz", 50.0), params.get("hi_hz", 1e9)
        a, b = max(lo / d.hz_per_bin, 1.0), min(hi / d.hz_per_bin, float(n - 1))
        return [dmp.Band(a, b, a, b)], params.get("gamma", 0.3)
    if name == "ot":
        return d.bands[j], params.get("gamma", d.gamma)
    return None


def band_density(p: np.ndarray, band: dmp.Band, side: str, gamma: float, hz: float):
    """帯の中の、パワーの γ 乗を面積 1 にそろえた密度（横軸は Hz）。"""
    a, b = (band.a_ref, band.b_ref) if side == "ref" else (band.a_tgt, band.b_tgt)
    x, dens, cdf = band_cdf(p, a, b, gamma)
    return x * hz, dens / (cdf[-1] * hz) if cdf[-1] > 0 else dens


def quantile_paths(d: dmp.Dump, j: int, bands: list[dmp.Band], gamma: float, nq: int):
    """各帯の分位点の、base 側と target 側の位置 [Hz]（帯ごとに nq 個）と、その u。"""
    us = (np.arange(nq) + 0.5) / nq
    out = []
    for band in bands:
        xr, _, cr = band_cdf(d.ref[j], band.a_ref, band.b_ref, gamma)
        xt, _, ct = band_cdf(d.tgt[j], band.a_tgt, band.b_tgt, gamma)
        if not (cr[-1] > 0 and ct[-1] > 0):
            continue
        out.append((quantiles(xr, cr, us) * d.hz_per_bin, quantiles(xt, ct, us) * d.hz_per_bin, us))
    return out


def rate_schedule(steps: int) -> np.ndarray:
    """0 → 1 → 0（両端で少し止める）。"""
    up = np.linspace(0.0, 1.0, steps)
    hold = 4
    return np.concatenate([np.zeros(hold), up, np.ones(hold), up[::-1]])


def animate_rate(d: dmp.Dump, spec: str, j: int, args) -> animation.FuncAnimation:
    if variants.parse_spec(spec)[1] == "ot_cpp":
        raise SystemExit("ot_cpp はダンプの率の出力しかないので、率を動かせません（ot か ot_full を使ってください）")
    one = d.frames([j])
    f = d.freqs()
    sel = f <= args.fmax
    tb = transport_bands(d, j, spec)
    paths = quantile_paths(d, j, *tb, args.quantiles) if tb else []
    gamma = tb[1] if tb else None

    nrows = 3 if tb else 1
    fig, axes = plt.subplots(nrows, 1, figsize=(10, 3.2 * nrows + 0.6), sharex=True, squeeze=False)
    axes = axes[:, 0]
    ax = axes[0]
    ax.plot(f[sel], db(d.ref[j])[sel], color=BASE_COLOR, lw=0.9, alpha=0.6, label="base（揃えた後）")
    ax.plot(f[sel], db(d.tgt[j])[sel], color=TARGET_COLOR, lw=0.9, alpha=0.6, label="target（揃えた後）")
    (l_avg,) = ax.plot([], [], color="black", lw=1.2, ls="--", label="平均（dB の線形補間）")
    (l_var,) = ax.plot([], [], color=VARIANT_COLOR, lw=1.8, label=spec)
    ys = np.concatenate([db(d.ref[j])[sel], db(d.tgt[j])[sel]])
    ax.set_ylim(np.percentile(ys, 1) - 10, ys.max() + 6)
    ax.set_ylabel("パワー [dB]")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(alpha=0.3)

    if tb:
        bands, _ = tb
        axd = axes[1]
        dens_max = 0.0
        for band in bands:
            for p, side, color in ((d.ref[j], "ref", BASE_COLOR), (d.tgt[j], "tgt", TARGET_COLOR)):
                x, y = band_density(p, band, side, gamma, d.hz_per_bin)
                axd.plot(x, y, color=color, lw=0.9, alpha=0.6)
                dens_max = max(dens_max, y.max())
        (l_mass,) = axd.plot([], [], color=VARIANT_COLOR, lw=1.8)
        axd.set_ylim(0, dens_max * 1.15)
        axd.set_ylabel(f"質量の密度（パワー^{gamma:g}）")
        axd.grid(alpha=0.3)

        axq = axes[2]
        cmap = plt.get_cmap("viridis")
        dots = []
        for qr, qt, us in paths:
            for k in range(len(us)):
                axq.plot([qr[k], qt[k]], [0, 1], color=cmap(us[k]), lw=0.8, alpha=0.7)
            dots.append(axq.scatter(qr, np.zeros_like(qr), c=us, cmap="viridis", vmin=0, vmax=1, s=22, zorder=3,
                                    edgecolors="black", linewidths=0.4))
        l_s = axq.axhline(0, color=VARIANT_COLOR, lw=1.2)
        axq.set_ylim(-0.03, 1.03)
        axq.set_ylabel("率 s（0 = base、1 = target）")
        axq.grid(alpha=0.3)
    axes[-1].set_xlabel("周波数 [Hz]")
    axes[-1].set_xlim(0, f[sel][-1])
    title = fig.suptitle("")
    t_j = d.meta["temporal_positions"][j]

    def mass_curve(env):
        """案の包絡を、各帯の中で質量の密度にしたもの（帯をつないで1本の線にする）。"""
        xs, ys_ = [], []
        s = cur["s"]
        for band in bands:
            a, b = (1 - s) * band.a_ref + s * band.a_tgt, (1 - s) * band.b_ref + s * band.b_tgt
            x, dens, cdf = band_cdf(env, a, b, gamma)
            xs.append(x * d.hz_per_bin)
            ys_.append(dens / (cdf[-1] * d.hz_per_bin) if cdf[-1] > 0 else dens)
            xs.append([np.nan])
            ys_.append([np.nan])
        return np.concatenate(xs), np.concatenate(ys_)

    cur = {"s": 0.0}

    def update(s):
        cur["s"] = s
        ds = one.with_sl(s)
        env = variants.run(ds, spec)[0]
        l_avg.set_data(f[sel], db(ds.avg[0])[sel])
        l_var.set_data(f[sel], db(env)[sel])
        artists = [l_avg, l_var]
        if tb:
            l_mass.set_data(*mass_curve(env))
            l_s.set_ydata([s, s])
            for dot, (qr, qt, _) in zip(dots, paths):
                dot.set_offsets(np.column_stack([(1 - s) * qr + s * qt, np.full_like(qr, s)]))
            artists += [l_mass, l_s, *dots]
        title.set_text(f"{d.name}  フレーム {j}（{t_j:.3f} s）  {spec}  率 s = {s:.2f}")
        return artists

    fig.tight_layout(rect=(0, 0, 1, 0.96))    # 上にタイトルの余白
    return animation.FuncAnimation(fig, update, frames=rate_schedule(args.steps), blit=False)


def animate_time(d: dmp.Dump, spec: str, rate: float, args) -> animation.FuncAnimation:
    ds = d if math.isclose(rate, d.sl) else d.with_sl(rate)
    if variants.parse_spec(spec)[1] == "ot_cpp" and ds is not d:
        raise SystemExit("ot_cpp はダンプの率の出力しかありません（--rate を省くか、ot / ot_full を使ってください）")
    full = variants.run(ds, spec)
    f = d.freqs()
    sel = f <= args.fmax
    t = np.asarray(d.meta["temporal_positions"])

    fig, (ax, axs) = plt.subplots(2, 1, figsize=(10, 7.5))
    (l_b,) = ax.plot([], [], color=BASE_COLOR, lw=0.9, alpha=0.6, label="base（揃えた後）")
    (l_t,) = ax.plot([], [], color=TARGET_COLOR, lw=0.9, alpha=0.6, label="target（揃えた後）")
    (l_avg,) = ax.plot([], [], color="black", lw=1.2, ls="--", label="平均（dB の線形補間）")
    (l_var,) = ax.plot([], [], color=VARIANT_COLOR, lw=1.8, label=spec)
    top = max(db(d.ref[:, sel]).max(), db(d.tgt[:, sel]).max())
    ax.set_xlim(0, f[sel][-1])
    ax.set_ylim(top - 80, top + 5)
    ax.set_xlabel("周波数 [Hz]")
    ax.set_ylabel("パワー [dB]")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(alpha=0.3)

    vmax = db(full[:, sel]).max()
    axs.pcolormesh(t, f[sel], db(full[:, sel]).T, vmin=vmax - 70, vmax=vmax, cmap="viridis", shading="auto")
    cursor = axs.axvline(0, color="white", lw=1.2)
    axs.set_xlabel("時刻 [s]（モーフ後）")
    axs.set_ylabel("周波数 [Hz]")
    axs.set_title(f"{spec} のスペクトログラム（率 {rate:g}）", fontsize=10)
    title = fig.suptitle("")

    def update(j):
        l_b.set_data(f[sel], db(d.ref[j])[sel])
        l_t.set_data(f[sel], db(d.tgt[j])[sel])
        l_avg.set_data(f[sel], db(ds.avg[j])[sel])
        l_var.set_data(f[sel], db(full[j])[sel])
        cursor.set_xdata([t[j], t[j]])
        state = "無音" if d.state[j] == dmp.SILENT else ("有声" if d.voiced()[j] else "無声")
        title.set_text(f"{d.name}  フレーム {j}（{t[j]:.3f} s、{state}）  率 {rate:g}")
        return [l_b, l_t, l_avg, l_var, cursor]

    fig.tight_layout(rect=(0, 0, 1, 0.96))    # 上にタイトルの余白
    return animation.FuncAnimation(fig, update, frames=range(len(t)), blit=False)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir")
    ap.add_argument("--variant", default="ot_full:gamma=0.3")
    ap.add_argument("--sweep", choices=["rate", "time"], default="rate")
    ap.add_argument("--frame", type=int)
    ap.add_argument("--time", type=float, help="フレームをモーフ後の時刻 [s] で選ぶ")
    ap.add_argument("--rate", type=float, help="--sweep time のときの率（既定: ダンプの率）")
    ap.add_argument("--steps", type=int, default=41, help="率を 0 から 1 まで動かす刻みの数")
    ap.add_argument("--fps", type=int, default=12)
    ap.add_argument("--fmax", type=float, default=8000.0, help="描く周波数の上限 [Hz]")
    ap.add_argument("--quantiles", type=int, default=24, help="軌跡を描く分位点の数（帯ごと）")
    ap.add_argument("--out")
    args = ap.parse_args()

    setup_japanese_font()
    d = dmp.load(args.dir)
    spec = args.variant
    tag = re.sub(r"[^0-9A-Za-z_.=-]+", "_", spec)
    if args.sweep == "rate":
        if args.time is not None:
            j = int(np.argmin(np.abs(np.asarray(d.meta["temporal_positions"]) - args.time)))
        else:
            j = pick_frame(d) if args.frame is None else args.frame
        anim = animate_rate(d, spec, j, args)
        default = d.dir / "anim" / f"{tag}_frame{j:04d}.gif"
    else:
        rate = d.sl if args.rate is None else args.rate
        anim = animate_time(d, spec, rate, args)
        default = d.dir / "anim" / f"{tag}_time_r{round(rate * 100):03d}.gif"

    out = Path(args.out) if args.out else default
    out.parent.mkdir(parents=True, exist_ok=True)
    writer = animation.FFMpegWriter(fps=args.fps) if out.suffix.lower() == ".mp4" else animation.PillowWriter(fps=args.fps)
    anim.save(out, writer=writer, dpi=90)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
