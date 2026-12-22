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
| `--anchors all\|time` | `time` なら周波数アンカーを外す（時間アンカーだけで揃え、周波数軸はワープしない）。既定 `all` |

書き出すファイルは次のとおりです。包絡はどれも (フレーム数, ビン数) の線形パワーです。

| ファイル | 中身 |
|---|---|
| `ref.npy` / `tgt.npy` | 揃えた base / target の包絡（sl = 0 / 1 で合成したもの）。OT の運ぶ元と先 |
| `avg.npy` | tcmorph の平均。「平均」のときに合成に渡す包絡 |
| `ot.npy` | 現行の OT の出力（照合の正解） |
| `transport_full.npy` | 最適輸送（全帯域）の C++ の出力（`ot_detilt_smooth` の既定と突き合わせる） |
| `f0.npy` / `ap.npy` | 合成に渡す F0 と非周期性（sl によらない） |
| `bands.npy` | 運ぶ帯。各行は [フレーム, a_ref, b_ref, a_tgt, b_tgt]（bin の単位の実数） |
| `frame_state.npy` | フレームごとの帯の決まり方。0 = 無音、1 = 帯を決められない、2 = 狭すぎて運ぶ帯が無い、3 = 帯を運ぶ |
| `vuv.npy` | 各フレームでの base / target の有声（1）・無声（0）。(フレーム数, 2) |
| `src_time.npy` | 各フレームが当たる base / target の時刻 [s]。(フレーム数, 2) |
| `ref.wav` ほか | `ref` / `tgt` / `avg` / `ot` / `transport_full` を合成した音 |
| `meta.json` | 合成に要る値（fs・fft_size・波形の長さ）と、率・γ・範囲・帯の周波数の目盛り（`hz_per_bin`） |

モーフ後の vuv は、tcmorph が MATLAB 版にならって全フレームを有声にするので使えません。`vuv.npy` は元の解析の
vuv を、各フレームが当たる base / target の時刻で引いたものです（時刻は時間アンカーから tcmorph と同じ計算で
求めます）。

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
- `--range` で包絡の形の指標を測る範囲を変えられます（既定はダンプの OT の範囲）。
- `--ref <ダンプ>` を付けると、指標の基準（base / target、有声の判定、無音のフレーム）をそのダンプから取ります。
  周波数アンカーのあり・なしを比べるときは、`--anchors time` で書き出したダンプ（ワープしていない base / target）
  を基準にします。
- `--mfa` を付けると WAV を作り、MFA の対数尤度も測ります。書き起こしは `--transcript` で渡します（省くと
  セッションのもの）。
- 案 `ref` / `tgt` は揃えた base / target そのものです。指標の目安に使います。

包絡の形の指標は次の4つです（`otlab/metrics.py`）。どれも、無音でないフレームと範囲の中だけで測ります。

| 指標 | 意味 |
|---|---|
| `contrast` | 凹凸の強さの、揃えた base / target の値を率で補間した値に対する比。1 に近いほど良く、平均は 1 より小さくなる |
| `centroid_dev_hz` | パワーで重み付けした周波数の平均（重心）の、補間した値からのずれ [Hz] |
| `frame_diff_db` | 隣り合うフレームの dB 包絡の差の RMS の平均。`frame_diff_ref_db` がその補間した値（基準） |
| `change_db` | 平均からの dB の差の RMS。その案がどれだけ形を変えたかの目安 |

`contrast` は `src/morphing.cpp` の `envelope_contrast` と同じ作りです。DEVLOG の「凹凸 A」とは定義が違うので、
値はそのまま比べられません。

言語情報が崩れていないかを見る指標は次のとおりです。`--range` によらず、決まった帯域で測ります。

| 指標 | 意味 |
|---|---|
| `between` | メルケプストラム距離 d（50〜8000 Hz、24 次。平滑化した dB の差の RMS）で、(d(m, base) + d(m, target)) / d(base, target) の平均。1 が最小で、大きいほど、どちらにも無い形に外れている |
| `out_of_lens` | max(d(m, base), d(m, target)) > d(base, target) となるフレームの割合（両端どうしより、片方から遠いフレーム） |
| `f1_err_bark` / `f2_err_bark` | 包絡から LPC で求めた F1 / F2 の、base と target の値を率で幾何補間した値からのずれの中央値 [Bark]。base と target の両方で有声のフレームだけで測る |
| `f2_jump_ratio` | 隣り合う有声フレームの F2 の変化の平均の、補間した値の軌跡のそれに対する比。1 より大きいほど F2 がフレームごとに飛ぶ |
| `mfa_ll` | MFA で書き起こしに強制整列したときの、1フレームあたりの対数尤度（WAV 全体）。大きいほど書き起こしらしい |
| `mfa_rel` | `mfa_ll` と、同じ f0 / ap で合成した base / target の値を率で補間した値との差。負に大きいほど、両端より書き起こしらしさが落ちている |

使うときは、次の点に注意してください。

- dB での平均はメルケプストラムの空間でちょうど base と target を結ぶ線分の上にあるので、`between` は定義から 1 に
  なります。変位補間は線分の上を通らないので 1 を超えるのがふつうです。平均との順位づけには使わず、外れを見張る
  しきい値として使います。
- フォルマントは包絡のパワーを 0〜5500 Hz の等間隔に再標本化してプリエンファシスを掛け、LPC（10 次）の根から求めます。
  帯域幅が 1200 Hz を超える根は除きます。harigane の base / target では、Praat（Burg 法）の値との差の中央値が
  0.2 Bark 以下でした（F1 / F2）。
- MFA の尤度は言語情報だけでなく声質やなめらかさにも左右され、平均が元の base / target より高く出ることがあります。
  絶対値より `mfa_rel` を見ます。同じ WAV でも実行ごとに 0.3 程度ぶれるので、それより小さな差は比べられません。
  MFA の起動に 20〜30 秒かかります。

ノイズ感を見る指標は次のとおりです。平滑化なしの `ot_detilt` がノイジーに聞こえたので足しました。どれも `--range` に
よらず、決まった帯域で測ります。

| 指標 | 意味 |
|---|---|
| `frame_diff_ratio` | `frame_diff_db` の、基準（`frame_diff_ref_db`）に対する比。大きいとちらつき、小さいとならしすぎ |
| `hi_noise_rel_db` | 4 kHz 以上の非周期成分のパワー（包絡 × ap²。WORLD の合成で雑音になる分）の、フレーム全体のパワーに対する割合 [dB] の、base / target の値を率で補間した値からの増分。有声のフレームの平均 |
| `hi_flicker_ratio` | 4〜8 kHz の dB 包絡のフレーム間の差の、補間した値に対する比 |
| `jag_ratio` | 包絡の細かい凹凸（50〜8000 Hz の dB 包絡をメル周波数の等間隔 256 点に再標本化した DCT の、25 次以上の RMS）の、補間した値に対する比 |
| `cpps_rel` | WAV の CPPS（声の雑音っぽさの標準的な指標。低いほど雑音っぽい）の、base / target の値を率で補間した値との差 [dB]。parselmouth で測る |

`cpps_rel` は WAV を作ったとき（`--synth` か `--mfa`）だけ測ります。CPPS も MFA の尤度と同じく、なめらかな包絡ほど
高く出ます。

表の見出しには指標の良い向きの印を付けます。↑ は高いほど良い、↓ は低いほど良い、→1 は 1 に近いほど良い指標です
（`otlab/metrics.py` の `DIRECTIONS`）。`run.py` と `otlab/experiment.py` は言語情報の表と、包絡の形とノイズ感の表の
2つを出します。

`ot_full` は周波数アンカーの帯を使わず、指定した範囲（既定は 50 Hz〜ナイキスト周波数）を1つの帯として運ぶ案です。
`--anchors time` で書き出したダンプに当てると、周波数アンカーを使わないモーフィングになります。

`ot_detilt` は、包絡の大まかな形（傾き）を base / target で別々に引いてから、残りを `ot_full` と同じく1つの帯として
運ぶ案です。傾きは dB で線形に補間して戻します。傾きは dB の包絡を `lo_hz`〜`hi_hz` のメル周波数の軸の上の
余弦級数で 0〜`order` 次（既定 2）まで近似したものです。係数は全 bin を使った積分（台形則）で求めます。引数は `gamma`・`order`・`lo_hz`・`hi_hz` です。
`ot_detilt` の `lo_hz` の既定は 40 Hz です（`variants.LO_HZ`。アプリの Harvest の F0 の探索範囲の下限に合わせたもの）。

`ot_detilt_smooth` は `ot_detilt` に、時間方向の平滑化と質量の下限を足した案です。

- `sigma`（既定 1）: base / target の分位関数を、時間方向にガウス窓（標準偏差 `sigma` フレーム）で平均してから
  補間します。無音のフレームと、有声かどうかが変わる所はまたぎません。0 なら平滑化しません。
- `taper`（既定 1）: 平滑化の効きを率 s に合わせて w(s) = 4s(1−s) で弱めます。率 0 と 1 では平滑化が効かず、
  base / target に戻ります。率 0.5 では `taper=0` と同じ結果です。`taper=0` にすると、どの率でも平滑化したものを
  使います（最初の版。率 0 と 1 でも base / target からずれます）。
- `eps`（既定 0）: 質量に、フレームの平均の密度の `eps` 倍の下限を足してから運びます。
- `nu`（既定 32768）: 分位関数を引く u の格子の点の数です。全フレームで共通の格子が要るため、`ot_detilt` のように
  折れ点で正確に引けません。点が少ないと密度がならされます。

`ot_detilt_smooth` の既定の引数はアプリの「最適輸送（全帯域）」と同じです。C++ の出力はダンプの `transport_full.npy` にあり、
Python の出力との差は 1e-9 dB 未満です（2026-12-22 に harigane、hai、fhi–mis で確かめました）。

`ot_detilt_binsmooth` は、`ot_detilt` の出力の dB 包絡を、各ビンで時間方向に平滑化する案です（`ot_detilt_smooth` と
比べるためのもの）。引数は `ot_detilt` の引数と、`sigma`・`taper` です。窓、区切り、`taper` の意味は
`ot_detilt_smooth` と同じです。各フレームのパワーの和は平滑化する前にそろえます。

1回ごとの実験のスクリプトは `experiments/` に置きます（例: `experiments/fullband_ot.py`）。周波数アンカーのあり・なしの
ダンプで案を比べて表と図を出す部分は `otlab/experiment.py` にまとめてあり、`experiments/detilt_ot.py` と
`experiments/smooth_ot.py` は、比べる案の一覧を渡すだけです。`experiment.run` の `rate` を変えると、その率で書き出した
ダンプ（`<名前>_r025` と `<名前>_r025_timeonly` など）で比べます（例: `experiments/taper_ot.py`、`experiments/binsmooth_ot.py`）。

## 4. フレームを図で見る

```sh
.env/bin/python tools/ot_lab/plot_frame.py .eval/ot_lab/harigane_r050_low --variants ot,ot:gamma=1
```

揃えた base / target、平均、各案の包絡を重ね、補間後の帯の端を灰色の縦線で示します。`--frame` を省くと、
平均の重心のずれがいちばん大きいフレームを選びます。出力は `<ダンプ>/plots/frame_<番号>.png` です。

## 5. 変位補間をアニメーションで見る

```sh
.env/bin/python tools/ot_lab/animate_transport.py .eval/ot_lab/harigane_r050_timeonly --variant ot_full:gamma=0.3
.env/bin/python tools/ot_lab/animate_transport.py .eval/ot_lab/harigane_r050_timeonly --sweep time
.env/bin/python tools/ot_lab/animate_transport.py .eval/ot_lab/harigane_r050_timeonly --sweep spectrogram \
    --variant ot_detilt:gamma=0.3,order=2 --compare ot_detilt_smooth:gamma=0.3,order=2,sigma=1
```

`--sweep rate`（既定）は1つのフレームで率を 0 → 1 → 0 と動かし、3段の図を描きます。

- 上段: dB の包絡（揃えた base / target、平均、案）
- 中段: OT が運ぶ質量の密度（パワーの γ 乗を、帯の中で面積 1 にそろえたもの）
- 下段: 分位点の軌跡。各分位点は base 側の位置（率 0）から target 側の位置（率 1）へ直線で動きます。
  点が今の率での位置です

分位点の軌跡を描くのは、案が `ot_full` か `ot` のときだけです。`--frame` か `--time` を省くと、base と target の
包絡がいちばん違う有声のフレームを選びます。

`--sweep time` は、率を固定してフレームを頭から順に送ります。上段に dB の包絡、下段に案のスペクトログラムと
今の時刻を描きます。時間方向のちらつきを見るのに使います。

`--sweep spectrogram` は、発話全体のスペクトログラムで率を 0 → 1 → 0 と動かします。`--compare` で案を足すと
縦に並べて比べられます。

- 左の列: 平均（dB の線形補間）と、各案のスペクトログラム
- 右の列: 各案 − 平均 [dB]。案が平均よりパワーを足した所が赤、減らした所が青です。色の範囲は `--diff-range`
  （既定 ±10 dB）で変えられます
- 案が2つのときは、右上に「案2 − 案1」も描きます

動くのはスペクトルの率だけで、時間の率と時間の軸（揃えた格子）はダンプのままです。率ごとに
発話全体を計算するので、`ot_detilt_smooth` を含めると1本に1分ほどかかります。

出力は既定で `<ダンプ>/anim/` に GIF で書きます。`--out` の拡張子を `.mp4` にすると MP4 になります（ffmpeg が要ります）。
