"""混ぜた包絡の評価の指標。

どの指標も、周波数の範囲（既定は dump の OT の範囲）と、無音でないフレーム（frame_state が SILENT 以外）
だけで測る。「補間した値」は、揃えた base / target（ref / tgt）で同じ量を測り、率 s で線形に補間したもの。
平均（tcmorph のまま）は山が低く広くなり、時間方向にもならされる。それがどれだけ戻るかを見る。

- contrast: 凹凸の強さの、補間した値に対する比（1 に近いほど良い。平均は 1 より小さくなる）。
  凹凸の強さは、範囲の dB 包絡から両端を結ぶ直線を引き、周期 300 Hz 以上の構造を DST-I で表したときの
  係数（k = 1 を除く）の大きさ。src/morphing.cpp の envelope_contrast と同じ作り（範囲だけ変えられる）。
  DEVLOG の「凹凸 A」（DCT のエネルギーの比）とは定義が違うので、値はそのまま比べられない。
- centroid_dev_hz: パワーで重み付けした周波数の平均（重心）の、補間した値からのずれの絶対値 [Hz]。
- frame_diff_db: 隣り合うフレームの dB 包絡の差の RMS の平均 [dB]。frame_diff_ref_db がその補間した値
  （時間方向のなめらかさの基準。平均は小さめ、強すぎる運び方は大きめに出る）。
- change_db: 平均（avg）からの dB の差の RMS [dB]。その方法がどれだけ形を変えたかの目安。

言語情報が崩れていないかを見る指標（2026-12-14 に追加。範囲の指定によらず、下の決まった帯域で測る）:
- between / out_of_lens（中間性）: メル周波数の対数包絡を 24 次で平滑化したもの（メルケプストラム。c0 は除く）の
  距離 d [dB]（平滑化した dB の差の RMS）で、モーフ m が base（b）と target（t）の「間」にあるかを見る。
  between は (d(m,b) + d(m,t)) / d(b,t) の平均（1 が最小。大きいほど、どちらにも無い形に外れている）。
  out_of_lens は max(d(m,b), d(m,t)) > d(b,t) のフレームの割合（両端どうしより片方から遠い＝外れたフレーム）。
  注意: dB での平均（avg）は、この空間でちょうど両端を結ぶ線分の上にあるので、between は定義から 1 になる。
  変位補間は線分の上を通らないので 1 より大きくなるのが当たり前で、平均との順位づけには使えない。外れの
  見張り（しきい値）として使う。
- f1_err_bark / f2_err_bark（フォルマントの軌跡）: 包絡から LPC で求めた F1 / F2 の、base と target の値を率で
  幾何補間した値（tcmorph の周波数軸の補間と同じ形）からのずれの中央値 [Bark]。base と target の両方で有声の
  フレームだけで測る（ダンプの vuv）。母音の音色が中間にあるかを見る。
- f2_jump_ratio: 隣り合う有声フレームの F2 の変化 [Bark] の平均の、補間した値の軌跡のそれに対する比。
  1 より大きいほど、F2 がフレームごとに飛んでいる（ちらつき）。

ノイズ感を見る指標（2026-12-14 に追加。平滑化なしの ot_detilt がノイジーに聞こえたため。範囲の指定によらない）:
- frame_diff_ratio: frame_diff_db の、frame_diff_ref_db に対する比（→1。大きいとちらつき、小さいとならしすぎ）。
- hi_noise_rel_db: 4 kHz 以上の非周期成分のパワー（包絡 × ap²。WORLD の合成で雑音になる分）の、フレーム全体の
  パワーに対する割合 [dB] の、補間した値からの増分（有声のフレームの平均）。OT が ap の大きい高域へエネルギーを
  運ぶと増える。ap は、その包絡を合成するときに使うもの（evaluate の ap。既定は基準のダンプのもの）。
- hi_flicker_ratio: 4〜8 kHz の dB 包絡のフレーム間の差の、補間した値に対する比（→1）。高域でフレームごとに形が
  揺れると、ざらついた雑音に聞こえやすい。
- jag_ratio: 包絡の細かい凹凸の、補間した値に対する比（↓）。50〜8000 Hz の dB 包絡をメル周波数の等間隔 256 点に
  再標本化して DCT（正規直交）し、25 次以上の係数の RMS を有声のフレームで平均したもの。OT が作る細く深い谷や
  鋭い縁を捉える。
- cpps_rel（WAV から。voice.py）: CPPS（平滑化したケプストラムのピークの高さ。声の雑音っぽさの標準的な指標）の、
  補間した値からの差 [dB]（↑）。なめらかな包絡ほど高く出る（平均は両端より高い）ので、両端との差で見る。

各指標の良い向きは DIRECTIONS（"↑" 高いほど良い、"↓" 低いほど良い、"→1" 1 に近いほど良い）。表の見出しは
header() で作る。
"""

from __future__ import annotations

import math

import numpy as np
from scipy.fft import dct
from scipy.linalg import solve_toeplitz

from .dump import SILENT, Dump

MIN_PERIOD_HZ = 300.0

# 指標の良い向き（表の見出しに付ける）。"↑" 高いほど良い、"↓" 低いほど良い、"→1" 1 に近いほど良い。
DIRECTIONS = {
    "contrast": "→1", "centroid_dev_hz": "↓", "frame_diff_ratio": "→1",
    "between": "↓", "out_of_lens": "↓", "f1_err_bark": "↓", "f2_err_bark": "↓", "f2_jump_ratio": "→1",
    "mfa_ll": "↑", "mfa_rel": "↑",
    "hi_noise_rel_db": "↓", "hi_flicker_ratio": "→1", "jag_ratio": "↓", "cpps_rel": "↑",
}
# 表の見出しの短い名前（列の幅に収める）。
SHORT = {"centroid_dev_hz": "centroid_hz", "frame_diff_db": "frame_diff", "frame_diff_ratio": "fdiff_ratio",
         "hi_noise_rel_db": "hi_noise", "hi_flicker_ratio": "hi_flicker"}


def header(col: str) -> str:
    """表の見出し（短い名前＋良い向きの印）。"""
    return SHORT.get(col, col) + DIRECTIONS.get(col, "")

HI_NOISE_HZ = 4000.0                     # これより上の非周期成分を「高域の雑音」とする
HI_FLICKER_HZ = (4000.0, 8000.0)         # 高域のちらつきを測る帯域
JAG_HZ, JAG_POINTS, JAG_FROM = (50.0, 8000.0), 256, 25    # 細かい凹凸: 帯域、メル周波数の点の数、何次から


def _db(x: np.ndarray) -> np.ndarray:
    return 10.0 * np.log10(np.maximum(x, 1e-300))


def _range_bins(d: Dump, lo_hz: float, hi_hz: float) -> tuple[int, int]:
    f = d.freqs()
    first = int(np.searchsorted(f, lo_hz, side="left"))
    last = int(np.searchsorted(f, hi_hz, side="right")) - 1
    return first, min(last, len(f) - 1)


def _dst_basis(count: int, df: float) -> np.ndarray | None:
    """両端を含む count 点の範囲の、内側の点に対する DST-I（正規直交）の基底 k = 2..K（行が基底）。"""
    n = count - 2
    K = min(n, math.floor(2.0 * (count - 1) * df / MIN_PERIOD_HZ))
    if n < 4 or K < 2:
        return None
    i = np.arange(1, n + 1)
    k = np.arange(2, K + 1)[:, None]
    return math.sqrt(2.0 / (n + 1)) * np.sin(np.pi * k * i / (n + 1))


def _contrast(sp: np.ndarray, first: int, last: int, basis: np.ndarray) -> np.ndarray:
    """フレームごとの凹凸の強さ。sp は (n_frames, n_bins)。"""
    y = _db(sp[:, first:last + 1])
    m = y.shape[1] - 1
    line = y[:, :1] + (y[:, -1:] - y[:, :1]) * (np.arange(m + 1) / m)
    inner = (y - line)[:, 1:-1]
    return np.linalg.norm(inner @ basis.T, axis=1)


def _centroid(sp: np.ndarray, f: np.ndarray) -> np.ndarray:
    w = sp.sum(axis=1)
    return (sp * f).sum(axis=1) / np.where(w > 0, w, 1.0)


def _frame_diff(sp_db: np.ndarray, frames: np.ndarray) -> float:
    """隣り合うフレーム（どちらも frames に入るもの）の dB の差の RMS の平均。"""
    keep = np.zeros(len(sp_db), dtype=bool)
    keep[frames] = True
    pair = keep[:-1] & keep[1:]
    if not pair.any():
        return float("nan")
    d = np.diff(sp_db, axis=0)[pair]
    return float(np.sqrt((d ** 2).mean(axis=1)).mean())


# ── 中間性（メルケプストラム距離） ──
MCEP_LO_HZ, MCEP_HI_HZ = 50.0, 8000.0    # 言語情報の多くが入る帯域
MCEP_POINTS, MCEP_ORDER = 128, 24
MIN_BT_DB = 1.0    # base と target がこれより近いフレームは中間性を測らない（比が不安定になるため）


def _mel(f):
    return 1127.0 * np.log1p(np.asarray(f) / 700.0)


def _imel(m):
    return 700.0 * np.expm1(np.asarray(m) / 1127.0)


def mel_cepstrum(d: Dump, sp: np.ndarray) -> np.ndarray:
    """(n_frames, MCEP_ORDER) のメルケプストラム（dB の包絡をメル周波数の等間隔に再標本化し、DCT-II（正規直交）の
    係数 1〜24。c0（全体の大きさ）は除く）。係数の差の2乗和の平方根を点の数の平方根で割ると、平滑化した dB の
    差の RMS になる。"""
    hi = min(MCEP_HI_HZ, d.freqs()[-1])
    grid = _imel(np.linspace(_mel(MCEP_LO_HZ), _mel(hi), MCEP_POINTS))
    y = _db(sp)
    f = d.freqs()
    lifted = np.stack([np.interp(grid, f, row) for row in y])
    return dct(lifted, type=2, norm="ortho", axis=1)[:, 1:MCEP_ORDER + 1]


def mel_dist(c1: np.ndarray, c2: np.ndarray) -> np.ndarray:
    """フレームごとのメルケプストラム距離 [dB]（平滑化した dB の差の RMS）。"""
    return np.sqrt(((c1 - c2) ** 2).sum(axis=1) / MCEP_POINTS)


def betweenness(d: Dump, sp: np.ndarray, frames: np.ndarray) -> dict[str, float]:
    cm, cb, ct = (mel_cepstrum(d, x[frames]) for x in (sp, d.ref, d.tgt))
    mb, mt, bt = mel_dist(cm, cb), mel_dist(cm, ct), mel_dist(cb, ct)
    ok = bt > MIN_BT_DB
    if not ok.any():
        return {}
    return {"between": float(((mb + mt)[ok] / bt[ok]).mean()),
            "out_of_lens": float((np.maximum(mb, mt)[ok] > bt[ok]).mean())}


# ── フォルマントの軌跡（包絡からの LPC） ──
LPC_FMAX_HZ = 5500.0     # この周波数までの包絡で LPC を求める（Praat の既定の「最大フォルマント」と同じ）
LPC_ORDER = 10           # 5 個のフォルマントぶん（Praat と同じく 2 × 個数）
LPC_POINTS = 512
PREEMPH_HZ = 50.0        # Praat と同じく 50 Hz から +6 dB/oct のプリエンファシス
MAX_BW_HZ = 1200.0       # これより帯域幅の広い根はフォルマントとみなさない（500 Hz だと平滑な包絡の F1 を取りこぼし、
                         # 番号がずれた。Praat の Burg 法の値との一致で決めた。DEVLOG 2026-12-14）


def bark(f):
    """Traunmüller の Bark。"""
    f = np.asarray(f, dtype=float)
    return 26.81 * f / (1960.0 + f) - 0.53


def formants(d: Dump, sp: np.ndarray, n: int = 3) -> np.ndarray:
    """(n_frames, n) の F1〜Fn [Hz]（見つからなければ NaN）。包絡のパワーを 0〜LPC_FMAX_HZ の等間隔に再標本化し、
    プリエンファシスを掛けて、逆フーリエ変換した自己相関から LPC を解き、根の角度をフォルマントにする。"""
    f = d.freqs()
    fu = np.linspace(0.0, LPC_FMAX_HZ, LPC_POINTS + 1)
    w = np.pi * fu / LPC_FMAX_HZ
    alpha = np.exp(-2.0 * np.pi * PREEMPH_HZ / (2.0 * LPC_FMAX_HZ))
    pre = np.abs(1.0 - alpha * np.exp(-1j * w)) ** 2
    out = np.full((len(sp), n), np.nan)
    for j, row in enumerate(sp):
        p = np.interp(fu, f, row) * pre
        r = np.fft.irfft(p)[:LPC_ORDER + 1]
        if not r[0] > 0:
            continue
        try:
            a = solve_toeplitz(r[:LPC_ORDER], r[1:LPC_ORDER + 1])
        except np.linalg.LinAlgError:
            continue
        z = np.roots(np.concatenate(([1.0], -a)))
        z = z[z.imag > 0]
        fr = np.angle(z) / np.pi * LPC_FMAX_HZ
        bw = -np.log(np.abs(z)) / np.pi * 2.0 * LPC_FMAX_HZ
        fr = np.sort(fr[(fr > 90.0) & (fr < LPC_FMAX_HZ - 50.0) & (bw < MAX_BW_HZ)])[:n]
        out[j, :len(fr)] = fr
    return out


def formant_trajectory(d: Dump, sp: np.ndarray, frames: np.ndarray) -> dict[str, float]:
    s = d.sl
    fm, fb, ft = formants(d, sp[frames]), formants(d, d.ref[frames]), formants(d, d.tgt[frames])
    want = np.exp((1 - s) * np.log(fb) + s * np.log(ft))
    err = np.abs(bark(fm) - bark(want))
    out: dict[str, float] = {}
    for k, name in ((0, "f1_err_bark"), (1, "f2_err_bark")):
        e = err[:, k]
        e = e[np.isfinite(e)]
        if len(e):
            out[name] = float(np.median(e))
    # F2 のフレーム間の変化（連続した有声フレームの組だけ）。
    cont = np.diff(frames) == 1
    jm = np.abs(np.diff(bark(fm[:, 1])))[cont]
    jw = np.abs(np.diff(bark(want[:, 1])))[cont]
    ok = np.isfinite(jm) & np.isfinite(jw)
    if ok.any() and jw[ok].mean() > 0:
        out["f2_jump_ratio"] = float(jm[ok].mean() / jw[ok].mean())
    return out


# ── ノイズ感 ──
def ap_on_envelope_grid(d: Dump, ap: np.ndarray) -> np.ndarray:
    """ap（WORLD の格子。bin b が b * fs / fft_size Hz）を、包絡の格子（d.freqs()）に再標本化する。"""
    f_world = np.arange(ap.shape[1]) * d.meta["fs"] / d.meta["fft_size"]
    return np.stack([np.interp(d.freqs(), f_world, row) for row in ap])


def hi_noise_db(d: Dump, sp: np.ndarray, ap: np.ndarray, frames: np.ndarray) -> np.ndarray:
    """フレームごとの、HI_NOISE_HZ 以上の非周期成分のパワー（sp × ap²）の、全体のパワーに対する割合 [dB]。"""
    a2 = ap_on_envelope_grid(d, ap[frames]) ** 2
    hi = d.freqs() >= HI_NOISE_HZ
    x = sp[frames]
    return _db((x * a2)[:, hi].sum(axis=1)) - _db(x.sum(axis=1))


def jaggedness(d: Dump, sp: np.ndarray, frames: np.ndarray) -> np.ndarray:
    """フレームごとの、包絡の細かい凹凸 [dB]（メル周波数の dB 包絡の DCT の JAG_FROM 次以上の RMS）。"""
    lo, hi = JAG_HZ[0], min(JAG_HZ[1], d.freqs()[-1])
    grid = _imel(np.linspace(_mel(lo), _mel(hi), JAG_POINTS))
    y = np.stack([np.interp(grid, d.freqs(), row) for row in _db(sp[frames])])
    c = dct(y, type=2, norm="ortho", axis=1)
    return np.sqrt((c[:, JAG_FROM:] ** 2).sum(axis=1) / JAG_POINTS)


def noise_metrics(d: Dump, sp: np.ndarray, ap: np.ndarray | None, voiced: np.ndarray,
                  frames: np.ndarray) -> dict[str, float]:
    s = d.sl
    out: dict[str, float] = {}
    if len(voiced):
        ap_m = d.ap if ap is None else ap
        want = (1 - s) * hi_noise_db(d, d.ref, d.ap, voiced) + s * hi_noise_db(d, d.tgt, d.ap, voiced)
        out["hi_noise_rel_db"] = float((hi_noise_db(d, sp, ap_m, voiced) - want).mean())
        j_ref = (1 - s) * jaggedness(d, d.ref, voiced).mean() + s * jaggedness(d, d.tgt, voiced).mean()
        out["jag_ratio"] = float(jaggedness(d, sp, voiced).mean() / j_ref)
    first, last = _range_bins(d, *HI_FLICKER_HZ)
    band = slice(first, last + 1)
    fd = _frame_diff(_db(sp[:, band]), frames)
    fd_ref = (1 - s) * _frame_diff(_db(d.ref[:, band]), frames) + s * _frame_diff(_db(d.tgt[:, band]), frames)
    out["hi_flicker_ratio"] = fd / fd_ref
    return out


def evaluate(d: Dump, sp: np.ndarray, lo_hz: float | None = None, hi_hz: float | None = None,
             ap: np.ndarray | None = None) -> dict[str, float]:
    """d は基準のダンプ（base / target・有声の判定・無音のフレームをここから取る）、sp は測る包絡。ap は sp を合成する
    ときに使う非周期性（既定は d.ap。周波数アンカーのあるダンプの案を、外したダンプを基準に測るときに渡す）。"""
    lo, hi = d.range_hz
    lo = lo if lo_hz is None else lo_hz
    hi = hi if hi_hz is None else hi_hz
    first, last = _range_bins(d, lo, hi)
    frames = np.flatnonzero(d.state != SILENT)
    s = d.sl
    f = d.freqs()[first:last + 1]
    cut = lambda x: x[frames, first:last + 1]    # noqa: E731

    out: dict[str, float] = {"frames": float(len(frames)), "lo_hz": lo, "hi_hz": hi}

    basis = _dst_basis(last - first + 1, d.hz_per_bin)
    if basis is not None:
        c = _contrast(sp[frames], first, last, basis)
        c_ref = (1 - s) * _contrast(d.ref[frames], first, last, basis) + s * _contrast(d.tgt[frames], first, last, basis)
        valid = c_ref > 0
        out["contrast"] = float((c[valid] / c_ref[valid]).mean())

    cen = _centroid(cut(sp), f)
    cen_ref = (1 - s) * _centroid(cut(d.ref), f) + s * _centroid(cut(d.tgt), f)
    out["centroid_dev_hz"] = float(np.abs(cen - cen_ref).mean())

    band = slice(first, last + 1)
    out["frame_diff_db"] = _frame_diff(_db(sp[:, band]), frames)
    out["frame_diff_ref_db"] = (1 - s) * _frame_diff(_db(d.ref[:, band]), frames) + s * _frame_diff(
        _db(d.tgt[:, band]), frames)
    out["frame_diff_ratio"] = out["frame_diff_db"] / out["frame_diff_ref_db"]

    diff = _db(cut(sp)) - _db(cut(d.avg))
    out["change_db"] = float(np.sqrt((diff ** 2).mean()))

    out.update(betweenness(d, sp, frames))
    voiced = np.flatnonzero((d.state != SILENT) & d.voiced())
    if len(voiced) >= 2:
        out.update(formant_trajectory(d, sp, voiced))
    out.update(noise_metrics(d, sp, ap, voiced, frames))
    return out
