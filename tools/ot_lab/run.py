"""案を dump ごとに走らせ、指標を表と CSV に出す。--synth なら WAV も作って CPPS も測り、--mfa なら MFA の尤度も測る。

使い方:
  .env/bin/python tools/ot_lab/run.py <dump のフォルダ> [...] [--variants avg,ot,ot:gamma=0.5]
                                    [--range 下限-上限] [--ref <基準の dump>] [--synth] [--mfa]
                                    [--transcript 書き起こし] [--csv 出力.csv]

案の名前と引数は otlab/variants.py、指標は otlab/metrics.py。WAV は <dump>/variants/<案>.wav に書く。
--ref を付けると、指標の基準（base / target・有声の判定・無音のフレーム）をその dump から取る。周波数アンカーの
あり・なしを比べるときは、--anchors time で書き出した dump を基準にする（ワープしていない base / target）。
--mfa は WAV を作り（--synth を含む）、MFA で書き起こしに整列した対数尤度（mfa_ll）を測る。書き起こしは
--transcript、無ければ dump の元のセッションのもの。尤度は声質やなめらかさにも左右される（平均が元の base / target
より高く出ることがある）ので、同じ f0 / ap で合成した base / target（案 ref / tgt）の尤度を率で補間した値との差
mfa_rel も出す。負に大きいほど、両端より書き起こしらしさが落ちている。ref / tgt は案に無くても測る。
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

# 表の列。見出しには良い向きの印（↑ / ↓ / →1。metrics.DIRECTIONS）を付ける。cpps_rel は WAV を作ったとき、
# mfa_rel は --mfa のときだけ値が入る。
LING = ["between", "out_of_lens", "f1_err_bark", "f2_err_bark", "f2_jump_ratio", "mfa_rel"]
FORM_NOISE = ["centroid_dev_hz", "contrast", "frame_diff_ratio", "hi_noise_rel_db", "hi_flicker_ratio", "jag_ratio",
              "cpps_rel"]


def print_table(title: str, results: list[tuple[str, dict]], cols: list[str]) -> None:
    print(f"  {title}")
    print(f"  {'案':<26}" + "".join(f"{metrics.header(c):>17}" for c in cols))
    for spec, m in results:
        print(f"  {spec:<26}" + "".join(f"{m.get(c, float("nan")):>17.3f}" for c in cols))


def safe_name(spec: str) -> str:
    return re.sub(r"[^0-9A-Za-z_.=-]+", "_", spec)


def split_specs(s: str) -> list[str]:
    # "ot:gamma=0.3,..." のように案の中にもコンマがあるので、"名前:" か "名前," の前で区切る。
    return re.split(r",(?=[A-Za-z_][A-Za-z0-9_]*(?::|,|$))", s)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--variants", default="avg,ot", help="コンマで区切った案（例: avg,ot,ot:gamma=0.5）")
    ap.add_argument("--range", help="包絡の形の指標を測る範囲 [Hz]（既定: dump の OT の範囲）")
    ap.add_argument("--ref", help="指標の基準にする dump（既定: それぞれの dump 自身）")
    ap.add_argument("--synth", action="store_true", help="案ごとに WAV を作る")
    ap.add_argument("--mfa", action="store_true", help="MFA の対数尤度も測る（WAV を作る）")
    ap.add_argument("--transcript", help="MFA に渡す書き起こし（既定: セッションのもの）")
    ap.add_argument("--csv", help="指標を書く CSV")
    args = ap.parse_args()

    specs = split_specs(args.variants)
    lo = hi = None
    if args.range:
        lo, hi = (float(v) for v in args.range.split("-"))
    base_ref = dmp.load(args.ref) if args.ref else None

    rows = []
    for p in args.dirs:
        d = dmp.load(p)
        ref = base_ref or d
        if ref.ref.shape != d.ref.shape:
            raise SystemExit(f"基準の dump と形が違います: {ref.name} {ref.ref.shape} / {d.name} {d.ref.shape}")
        print(f"\n{d.name}（sl = {d.sl}, γ = {d.gamma}, OT の範囲 {d.range_hz[0]:g}〜{d.range_hz[1]:g} Hz、"
              f"基準 {ref.name}）")
        results, wavs = [], {}
        for spec in specs:
            sp = variants.run(d, spec)
            m = metrics.evaluate(ref, sp, lo, hi, ap=d.ap)
            results.append((spec, m))
            if args.synth or args.mfa:
                wavs[spec] = d.synth(sp, d.dir / "variants" / f"{safe_name(spec)}.wav")
        if wavs:
            # CPPS は base / target（案 ref / tgt）の値を率で補間した値との差で見る。
            from otlab import voice
            for anchor in ("ref", "tgt"):
                if anchor not in wavs:
                    wavs[anchor] = d.synth(variants.run(d, anchor), d.dir / "variants" / f"{anchor}.wav")
            cp = {k: voice.cpps(w) for k, w in wavs.items()}
            want_cpps = (1 - d.sl) * cp["ref"] + d.sl * cp["tgt"]
            for spec, m in results:
                m["cpps"] = cp[spec]
                m["cpps_rel"] = cp[spec] - want_cpps
        if args.mfa:
            text = args.transcript or d.transcript()
            if not text:
                raise SystemExit(f"{d.name}: 書き起こしがありません（--transcript で渡してください）")
            print(f"  MFA で整列中（書き起こし「{text}」）...", flush=True)
            from otlab import mfa
            scores = mfa.score(wavs, text)
            want = (1 - d.sl) * scores["ref"]["mfa_ll"] + d.sl * scores["tgt"]["mfa_ll"]
            for spec, m in results:
                m.update(scores[spec])
                m["mfa_rel"] = m["mfa_ll"] - want

        print_table("言語情報", results, LING)
        rng = f"{lo:g}〜{hi:g} Hz" if args.range else "dump の OT の範囲"
        print_table(f"包絡の形（{rng}）とノイズ感", results, FORM_NOISE)
        for spec, m in results:
            rows.append({"dump": d.name, "ref": ref.name, "variant": spec, **m})
        if wavs:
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
