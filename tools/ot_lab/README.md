# ot_lab: 包絡の OT の改良を試す環境

アプリの「OT で補間」（`src/envelope_transport.cpp`）の改良案を、アプリ本体を触らずに Python で試すための環境です。
開発用で、配布物には含めません。

C++ のコマンド `bin/ot_lab` が受け持つのは、OT にかける前の入力の書き出し（`dump`）と、Python で作った包絡を
WAV にすること（`synth`）だけです。改良案は Python だけで書きます。

## 流れ

1. `bin/ot_lab dump` で、セッションと率から OT の入力を書き出します（ダンプ）。
2. `check_repro.py` で、現行の OT の Python 版が C++ の出力を再現することを確かめます。
3. `otlab/variants.py` に改良案を書き、`run.py` で指標を比べて WAV を作ります。
4. `plot_frame.py` で、気になるフレームの包絡を図にして見ます。
5. 有望な案だけを C++（`morphaligner_core`）に移し、Python の出力を正解として単体テストで照合します。

ダンプと結果は `.eval/ot_lab/` に置きます（`.eval/` は git で追跡しません）。Python はリポジトリの `.env` のもの
（numpy・scipy・matplotlib が入っています）を使います。

## 1. ダンプを作る

```sh
./bin/ot_lab dump .test/harigane_batch_session.json --out .eval/ot_lab/harigane_r050 --rate 0.5
./bin/ot_lab dump .test/harigane_batch_session.json --out .eval/ot_lab/harigane_r050_low --rate 0.5 --range 300-5500
```

| オプション | 意味 |
|---|---|
| `--rate r` | 5軸の率をすべて r にする（既定 0.5） |
| `--rates tx=..,fx=..,fo=..,sl=..,ap=..` | 軸ごとの率（書かない軸は 0.5） |
| `--gamma γ` | 現行の OT の γ（既定 0.3） |
| `--range 下限-上限` | OT で運ぶ範囲 [Hz]（既定 5000-12000） |

書き出すファイルは次のとおりです。包絡はどれも (フレーム数, ビン数) の線形パワーです。

| ファイル | 中身 |
|---|---|
| `ref.npy` / `tgt.npy` | 揃えた base / target の包絡（sl = 0 / 1 で合成したもの）。OT の運ぶ元と先 |
| `avg.npy` | tcmorph の平均。「平均」のときに合成に渡す包絡 |
| `ot.npy` | 現行の OT の出力（照合の正解） |
| `f0.npy` / `ap.npy` | 合成に渡す F0 と非周期性（sl によらない） |
| `bands.npy` | 運ぶ帯。各行は [フレーム, a_ref, b_ref, a_tgt, b_tgt]（bin の単位の実数） |
| `frame_state.npy` | フレームごとの帯の決まり方。0 = 無音、1 = 帯を決められない、2 = 狭すぎて運ぶ帯が無い、3 = 帯を運ぶ |
| `ref.wav` ほか | `ref` / `tgt` / `avg` / `ot` を合成した音 |
| `meta.json` | 合成に要る値（fs・fft_size・波形の長さ）と、率・γ・範囲・帯の周波数の目盛り（`hz_per_bin`） |

帯の周波数は `bin × hz_per_bin` [Hz] です。これは tcmorph の中間の軸の目盛りで、WORLD の `bin × fs / fft_size`
とはわずかに違います。帯は C++ の `plan_transport_bands` の結果そのものなので、Python で tcmorph のワープを
計算し直す必要はありません。

`ot.wav` は、同じセッションと率で `morphingAlignerCpp export --envelope-mix ot` が書き出す WAV とバイト単位で一致します。

## 2. 現行の OT の再現を確かめる

```sh
.env/bin/python tools/ot_lab/check_repro.py .eval/ot_lab/*/
```

`otlab/transport.py`（現行の OT の Python 版）の出力を `ot.npy` と比べ、dB の差の最大を出します。許容
（既定 1e-6 dB）を超えたら終了コード 1 で終わります。改良案の比較は、この再現が通っていることが前提です。

## 3. 改良案を書いて比べる

改良案は `otlab/variants.py` に関数を書き、`VARIANTS` に1行足します。関数はダンプ（`Dump`）と引数を受け取り、
(フレーム数, ビン数) の包絡を返します。`otlab/transport.py` は現行の再現なので書き換えません。その中の
関数（`band_cdf`・`quantiles` など）を呼び出すか、`variants.py` に写してから書き換えます。

```sh
.env/bin/python tools/ot_lab/run.py .eval/ot_lab/*/ --variants avg,ot,ot:gamma=1 --synth --csv .eval/ot_lab/result.csv
```

- 案の引数は `名前:キー=値,キー=値` の形で渡します（値は数）。
- `--synth` を付けると、`<ダンプ>/variants/<案>.wav` に合成した音を書きます。合成はアプリと同じ WORLD の
  `Synthesis` で、f0 と ap はダンプのものを使います。
- `--range` で指標を測る範囲を変えられます（既定はダンプの OT の範囲）。

指標は次の4つです（`otlab/metrics.py`）。どれも、無音でないフレームと範囲の中だけで測ります。

| 指標 | 意味 |
|---|---|
| `contrast` | 凹凸の強さの、揃えた base / target の値を率で補間した値に対する比。1 に近いほど良く、平均は 1 より小さくなる |
| `centroid_dev_hz` | パワーで重み付けした周波数の平均（重心）の、補間した値からのずれ [Hz] |
| `frame_diff_db` | 隣り合うフレームの dB 包絡の差の RMS の平均。`frame_diff_ref_db` がその補間した値（基準） |
| `change_db` | 平均からの dB の差の RMS。その案がどれだけ形を変えたかの目安 |

`contrast` は `src/morphing.cpp` の `envelope_contrast` と同じ作りです。DEVLOG の「凹凸 A」とは定義が違うので、
値はそのまま比べられません。

## 4. フレームを図で見る

```sh
.env/bin/python tools/ot_lab/plot_frame.py .eval/ot_lab/harigane_r050_low --variants ot,ot:gamma=1
```

揃えた base / target、平均、各案の包絡を重ね、補間後の帯の端を灰色の縦線で示します。`--frame` を省くと、
平均の重心のずれがいちばん大きいフレームを選びます。出力は `<ダンプ>/plots/frame_<番号>.png` です。
