"""MFA（Montreal Forced Aligner）の整列の対数尤度で、モーフした音が書き起こしどおりの音素に聞こえるかを測る。

書き起こしを与えて WAV を強制整列し、MFA が書く alignment_analysis.csv の値をファイルごとに返す。
  overall_log_likelihood … 整列全体の1フレームあたりの対数尤度（大きいほど、音響モデルにとって書き起こし
                           らしい）。値は音響モデルと書き起こしに依存するので、同じ書き起こしの中で比べる
  speech_log_likelihood  … 音声区間の音素の goodness の平均
話者適応（fMLLR）は切る（ファイルごとの値がほかのファイルに引きずられないように）。起動に 20〜30 秒かかるので、
比べる WAV はまとめて1回で渡す。音響モデルと辞書は python/speech_tools.py と同じ japanese_mfa。

作業フォルダは .eval/ot_lab/_mfa_work/ の下に作り、終わったら消す。
"""

from __future__ import annotations

import csv
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .dump import REPO_ROOT

WORK_ROOT = REPO_ROOT / ".eval" / "ot_lab" / "_mfa_work"

# アプリの python/speech_tools.py の部品（conda 環境の PATH、モデルの解決、辞書の絞り込み）を使う。
sys.path.insert(0, str(REPO_ROOT / "python"))
import speech_tools as st    # noqa: E402

CONFIG = "output_analysis: true\nuses_speaker_adaptation: false\n"


def _safe(label: str) -> str:
    return re.sub(r"[^0-9A-Za-z_.-]+", "_", label)


def score(wavs: dict[str, Path], transcript: str, keep: bool = False, verbose: bool = False) -> dict[str, dict]:
    """{名前: WAV} を整列し、{名前: {"mfa_ll": ..., "mfa_speech_ll": ...}} を返す（整列できなければ値が NaN）。"""
    transcript = transcript.strip()
    if not transcript:
        raise ValueError("書き起こしが空です")
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="mfa_", dir=WORK_ROOT))
    try:
        corpus = work / "corpus"
        names: dict[str, str] = {}
        for i, (label, wav) in enumerate(wavs.items()):
            name = f"{i:03d}_{_safe(label)}"
            names[name] = label
            spk = corpus / name    # 1ファイル1話者（適応は切るが、ジョブの分け方をそろえるため）
            spk.mkdir(parents=True)
            shutil.copyfile(wav, spk / f"{name}.wav")
            (spk / f"{name}.lab").write_text(transcript, encoding="utf-8")
        env = st.conda_env()
        env["MFA_ROOT_DIR"] = str(work / "root")    # モデルの展開が、ほかの MFA とぶつからないように
        # 辞書はアプリと同じ作り方（絞り込みと、辞書に無い語の補い）。補いと警告は標準出力に出る。
        dictionary = work / "dictionary.dict"
        st.build_dictionary(st.resolve_dictionary("japanese_mfa"), transcript, dictionary, env, work)
        acoustic = st.resolve_acoustic_model("japanese_mfa")
        cfg = work / "config.yaml"
        cfg.write_text(CONFIG, encoding="utf-8")

        out = work / "out"
        cmd = [st.find_mfa(env), "align", str(corpus), str(dictionary), str(acoustic), str(out),
               "--temporary_directory", str(work / "root"), "--clean", "--config_path", str(cfg)]
        proc = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8",
                              errors="replace")
        if verbose or proc.returncode != 0:
            print(proc.stdout)
        if proc.returncode != 0:
            raise RuntimeError(f"mfa align が失敗しました（終了コード {proc.returncode}）")

        result = {label: {"mfa_ll": float("nan"), "mfa_speech_ll": float("nan")} for label in wavs}
        analysis = out / "alignment_analysis.csv"
        if analysis.exists():
            with open(analysis, encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    label = names.get(row["file"])
                    if label is None:
                        continue
                    for key, col in (("mfa_ll", "overall_log_likelihood"), ("mfa_speech_ll", "speech_log_likelihood")):
                        try:
                            result[label][key] = float(row[col])
                        except (TypeError, ValueError):
                            pass
        return result
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)
