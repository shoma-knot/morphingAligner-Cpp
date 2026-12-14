"""``bin/ot_lab dump`` の書き出したフォルダを読み、``bin/ot_lab synth`` で合成する。

包絡の配列はどれも (n_frames, n_bins) の線形パワー（行がフレーム）。帯は bin の単位の実数で、
bin b の周波数は b * hz_per_bin [Hz]（tcmorph の中間の軸。WORLD の b * fs / fft_size とはわずかに違う）。
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from dataclasses import dataclass, field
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
    )
