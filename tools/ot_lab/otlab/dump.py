"""``bin/ot_lab dump`` の書き出したフォルダを読み、``bin/ot_lab synth`` で合成する。

包絡の配列はどれも (n_frames, n_bins) の線形パワー（行がフレーム）。帯は bin の単位の実数で、
bin b の周波数は b * hz_per_bin [Hz]（tcmorph の中間の軸。WORLD の b * fs / fft_size とはわずかに違う）。
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

# リポジトリのルート（tools/ot_lab/otlab/ から3つ上）。
REPO_ROOT = Path(__file__).resolve().parents[3]
OT_LAB_BIN = REPO_ROOT / "bin" / "ot_lab"

# frame_state.npy の値（C++ の FrameBandsState と同じ並び）。
SILENT, SKIPPED, NO_BAND, BANDS = 0, 1, 2, 3


@dataclass
class Band:
    """1フレームで運ぶ1つの帯。base 側 [a_ref, b_ref] と target 側 [a_tgt, b_tgt] が対応する。"""

    a_ref: float
    b_ref: float
    a_tgt: float
    b_tgt: float


@dataclass
class Dump:
    dir: Path
    meta: dict
    ref: np.ndarray    # 揃えた base の包絡（sl = 0）
    tgt: np.ndarray    # 揃えた target の包絡（sl = 1）
    avg: np.ndarray    # tcmorph の平均
    ot: np.ndarray     # 現行の OT（C++）の出力。照合の正解
    f0: np.ndarray
    ap: np.ndarray
    state: np.ndarray                                 # (n_frames,) の整数。SILENT など
    bands: list[list[Band]] = field(default_factory=list)    # フレームごとの帯
    # base / target の有声（True）・無声。(n_frames, 2)。モーフ後の vuv は tcmorph が全フレーム有声にするので、
    # 元の解析の vuv を、各フレームが当たる base / target の時刻で引いたもの。古いダンプには無い（None）。
    vuv: np.ndarray | None = None

    @property
    def sl(self) -> float:
        return float(self.meta["rates"]["sl"])

    @property
    def gamma(self) -> float:
        return float(self.meta["transport_gamma"])

    @property
    def hz_per_bin(self) -> float:
        return float(self.meta["hz_per_bin"])

    @property
    def range_hz(self) -> tuple[float, float]:
        lo, hi = self.meta["transport_range_hz"]
        return float(lo), float(hi)

    @property
    def name(self) -> str:
        return self.dir.name

    def voiced(self) -> np.ndarray:
        """base と target の両方で有声のフレーム（vuv が無いダンプでは全フレーム）。"""
        if self.vuv is None:
            return np.ones(len(self.state), dtype=bool)
        return self.vuv.all(axis=1)

    def transcript(self) -> str | None:
        """ダンプの元のセッションの書き起こし（無ければ None）。"""
        try:
            s = json.loads(Path(self.meta["session"]).read_text(encoding="utf-8"))
        except (OSError, KeyError, ValueError):
            return None
        t = s.get("transcript")
        return t.strip() if isinstance(t, str) and t.strip() else None

    def with_sl(self, s: float) -> "Dump":
        """スペクトルの率 sl だけを s に変えたダンプ（写し）。

        揃えた base / target（ref / tgt）と帯の位置は tx / fx だけで決まり sl によらないので、そのまま使える。
        平均（avg）は tcmorph と同じく dB での線形補間で作り直す（tcmorph の出力と 1e-13 dB 以内で一致する）。
        ot（C++ の出力）は元の sl のものなので、写しでは使わないこと。
        """
        meta = json.loads(json.dumps(self.meta))
        meta["rates"]["sl"] = float(s)
        avg = np.exp((1.0 - s) * np.log(np.maximum(self.ref, 1e-300)) + s * np.log(np.maximum(self.tgt, 1e-300)))
        return replace(self, meta=meta, avg=avg)

    def frames(self, idx) -> "Dump":
        """一部のフレームだけを取り出したダンプ（写し。1フレームだけ計算したいとき用）。"""
        idx = np.atleast_1d(np.asarray(idx))
        pick = lambda a: None if a is None else a[idx]    # noqa: E731
        meta = dict(self.meta)
        meta["temporal_positions"] = [self.meta["temporal_positions"][i] for i in idx]
        return replace(self, meta=meta, ref=self.ref[idx], tgt=self.tgt[idx], avg=self.avg[idx], ot=self.ot[idx],
                       f0=self.f0[idx], ap=self.ap[idx], state=self.state[idx],
                       bands=[self.bands[i] for i in idx], vuv=pick(self.vuv))

    def freqs(self) -> np.ndarray:
        """各 bin の周波数 [Hz]（帯と同じ目盛り）。"""
        return np.arange(self.ref.shape[1]) * self.hz_per_bin

    def synth(self, sp: np.ndarray, wav_path: str | Path) -> Path:
        """sp（(n_frames, n_bins) の線形パワー）を、このフォルダの f0 / ap と合わせて WAV にする。"""
        sp = np.ascontiguousarray(sp, dtype="<f8")
        if sp.shape != self.ref.shape:
            raise ValueError(f"sp の形 {sp.shape} が dump の形 {self.ref.shape} と違います")
        wav_path = Path(wav_path)
        wav_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as td:
            npy = Path(td) / "sp.npy"
            np.save(npy, sp)
            subprocess.run([str(OT_LAB_BIN), "synth", str(self.dir), str(npy), str(wav_path)], check=True)
        return wav_path


def load(dir_: str | Path) -> Dump:
    d = Path(dir_)
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    state = np.load(d / "frame_state.npy").astype(int)
    raw = np.load(d / "bands.npy").reshape(-1, 5)
    bands: list[list[Band]] = [[] for _ in range(len(state))]
    for j, a_ref, b_ref, a_tgt, b_tgt in raw:
        bands[int(j)].append(Band(a_ref, b_ref, a_tgt, b_tgt))
    return Dump(
        dir=d,
        meta=meta,
        ref=np.load(d / "ref.npy"),
        tgt=np.load(d / "tgt.npy"),
        avg=np.load(d / "avg.npy"),
        ot=np.load(d / "ot.npy"),
        f0=np.load(d / "f0.npy"),
        ap=np.load(d / "ap.npy"),
        state=state,
        bands=bands,
        vuv=np.load(d / "vuv.npy").astype(bool) if (d / "vuv.npy").exists() else None,
    )
