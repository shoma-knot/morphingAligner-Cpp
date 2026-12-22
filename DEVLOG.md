# morphingAligner 開発ログ

最終更新: 2026-12-22（現行版 v26.12.22）

## 最終目標

2つの音声（**base** / **target**）を読み込み、両者の**時間軸的・周波数軸的な対応をとるためのアンカー**を打てるようにする。
アンカーによる対応づけをもとに音声モーフィングを行う（モーフィング本体は tcmorph で実装済み）。

## 現状の要約（2026-09-24 時点）

- タブ構成: **アライメント**（アンカー編集）／**モーフィング**（5軸スライダー＋3×3 プロット＋再生/WAV 保存/連続書き出し）／**ライセンス表示**。下部に全タブ共通のログ。
- モーフィングエンジンは同梱の **tcmorph**（Kawahara の `wordTV2WmorphingEngineRev.m` の C++ 移植）の
  `aligner::WordTV2WMorphing`。自前実装（下の「モーフィング（旧・自前実装）」「MATLAB版との差分」）は廃止済み。
- セッションは独自 JSON に加え、tcmorph の `anchors.json`（アンカーのみ）も読める。`batch` なら同じフォルダの
  `manifest.json` から音声を決めて、セッションに変換できる（2026-11-17）。
- **Python 連携**（2026-09-24）: `./.env` の Python を子プロセスで呼び、フォルマント（parselmouth）を
  スペクトログラムに重ね、音素セグメンテーション（MFA）を時間軸を共有した独立プロットに出す。
- 配布: `v*` タグの push で GitHub Actions が Ubuntu / Windows 版をビルドしリリースに添付する。
  音声解析の Python 環境は同梱せず、利用者が配布物の `install-win.bat` / `install.sh` で作る（README）。
- ウィンドウは SDL3（2026-12-22 に GLFW から移行）。Linux では Wayland を優先し、日本語入力に対応した。
- CI: push ごとにビルド確認とコアの単体テスト、各 OS での環境構築＋C++ → Python の結合テスト（`ci.yml`）。
- リファクタリング（issue #1）: GUI に依存しない処理を静的ライブラリ `morphaligner_core` に分けた（第1段階）。
  base/target の分岐を `Side` に、GL テクスチャを RAII の `GlTexture` にした（第2段階）。
  `App` を部分構造体に分け、ジョブを `JobQueue` に統一し、`ui.cpp` を画面ごと・役割ごとに分けた（第3段階）。
  音声の WORLD 解析を読み込み時の1回にまとめ、表示とモーフィングで共有した（第4段階）。
  残りの小さな項目（重複・定数・エラーの返し方・ログ・セッションの版・CMake）も片付けた。
- 以下の「実装済み機能」は時系列で追記しているため、前半の節には後で置き換わった記述がある
  （置き換わった箇所には注記を入れてある）。

## アーキテクチャ / 技術スタック

| レイヤ | 使用ライブラリ | 取得方法 |
|---|---|---|
| ウィンドウ/描画 | SDL3 + OpenGL3 | vcpkg（`sdl3`, `imgui[sdl3-binding,opengl3-binding]`） |
| GUI / プロット | Dear ImGui 1.92 / ImPlot | vcpkg（`imgui`, `implot`） |
| ファイルダイアログ | tinyfiledialogs（ネイティブ、Linuxはzenity/kdialog） | vcpkg（`tinyfiledialogs`） |
| 音声デコード/再生 | miniaudio（C++ラッパ `ma::`） | 同梱 `third-party/miniaudio_cpp/`（pimplラッパ） |
| 音声分析/合成 | WORLD（Harvest, CheapTrick, D4C, Synthesis） | git submodule `third-party/world/`（mmorise/World） |
| モーフィング | tcmorph（ヘッダオンリー、Eigen 依存） | 同梱 `tcmorph/`（Apache 2.0） |
| 行列演算 | Eigen | vcpkg（`eigen3`。版は `vcpkg-configuration.json` の baseline で固定） |
| セッション JSON | nlohmann-json | vcpkg（`nlohmann-json`） |
| 日本語フォント | Gen Interface JP Regular（OFL v1.1） | 同梱 `font/Gen Interface JP/` |
| フォルマント | parselmouth（Praat） | `./.env` の Python（micromamba、git 管理外） |
| 音素セグメンテーション | Montreal Forced Aligner 3.4（japanese_mfa） | 同上（手順は「ビルド / 実行」） |

- C++17、CMake 4.0 以上。ビルドは vcpkg マニフェストモード＋CMakePresets（Ninja）。
- WORLD の example ビルドは `WORLD_BUILD_EXAMPLES=OFF` で無効化（ビルド時間短縮）。
- 版は `CMakeLists.txt` の `project(... VERSION 26.11.10)` と `APP_VERSION_SUFFIX`（同日の出し直し用の
  接尾辞。英小文字1字で例 `"a"`、無ければ空。2026-09-25 までは `".a"` のようにピリオド付きだった）。合わせたものを `APP_VERSION` としてコンパイル定義で渡し、タイトルバーに
  `morphingAligner v<版>` と出す（CMake は先頭ゼロを正規化しないので `26.09.25` のように書いたまま。VERSION には数字しか
  書けないので接尾辞は別の変数にしている）。

## ファイル構成（自作分）

- `src/analysis.hpp` / `src/analysis.cpp` — 音声ファイルの WORLD 解析（`analyze_channel` → `MorphChannel`）と
  表示用の要約（`Spectrogram`）。読み込み時に1回だけ行い、表示とモーフィングで共有する（GL非依存）
- `src/anchor.hpp` — アンカーの型（`Anchor`/`FreqAnchor`）と `Side`（base/target の別）。GUI 非依存
- `src/app_window.hpp` / `.cpp` — ウィンドウと OpenGL / ImGui / ImPlot のコンテキストの所有者 `AppWindow`、変換中の文字の描画
- `src/fonts.hpp` / `.cpp` — フォントの読み込み
- `src/morph_job.hpp` / `.cpp` — モーフィングを別スレッドで1つずつ走らせ、続けて来た要求を1回にまとめる `MorphJob`（コア側）
- `src/batch_controller.hpp` / `.cpp`、`src/ui_batch.hpp` / `.cpp` — 連続書き出しの処理（既定値、開始）と設定ダイアログ
- `src/heatmap.hpp` / `.cpp` — スペクトログラムなどの画素の計算（コア側）
- `src/gl_texture.hpp` / `src/gl_texture.cpp` — GL テクスチャの所有者 `GlTexture`（RAII、ムーブのみ）
- `src/app.hpp` / `src/app.cpp` — 状態モデル（`Track`、`App` = `SpeechState` / `MorphState` / `ViewState` /
  `Jobs`）、`apply_track`、テクスチャ生成（ERB 等間隔）、共有 `kColormap`
- `src/jobs.hpp` / `src/jobs.cpp` — ワーカーで実行し完了時にメインスレッドで反映する `JobQueue`
- 画面（描画だけ。状態の操作は下のコントローラを呼ぶ）:
  - `src/ui.hpp` / `src/ui.cpp` — 画面全体（`draw_root`）。ジョブの回収、タブ、ログ
  - `src/ui_align.cpp` — アライメントタブ（左パネル、スペクトログラム、ミニマップ、周波数軸の入力）
  - `src/ui_morph.cpp` — モーフィングタブ（スライダー、3×3 プロット、出力）
  - `src/ui_license.cpp` — ライセンス表示タブ
  - `src/ui_tabs.hpp`（各タブの宣言）、`src/ui_common.hpp` / `.cpp`（ERB の目盛り、`help_marker` など）
- 状態を操作するコード（コントローラ）:
  - `src/speech_controller.hpp` / `.cpp` — 環境チェック、フォルマント推定・音素アライメントのジョブ、
    移動平均の更新、アンカー自動生成の実行
  - `src/morph_controller.hpp` / `.cpp` — モーフィング用の解析、非同期のモーフィング、再生
  - `src/file_jobs.hpp` / `.cpp` — ファイルダイアログを伴う操作（音声・セッションの読み込み/保存、WAV 保存）
- `src/anchors.hpp` / `src/anchors.cpp` — 時間/周波数アンカーの描画・操作、パネル間の対応線
- `src/morphing.hpp` / `src/morphing.cpp` — tcmorph によるモーフィング
  （`morphing_channels`）、アンカーの整形（`build_anchor_matrices`）、WAV 書き出し
- `src/batch_export.hpp` / `src/batch_export.cpp` — 率を等間隔に変えた WAV の連続書き出し（GUI 非依存）
- `src/world_dump.hpp` / `src/world_dump.cpp` — 隠しモード（extra-dump）。合成に使った f0 / sp / ap を WAV の隣に npy で書く（GUI 非依存）
- `src/ot_anchors.hpp` / `src/ot_anchors.cpp` — 1次元の最適輸送（分位点の対応）による周波数アンカーの生成（試作、GUI 非依存）。
  （2026-12-22 に削除。「OT 由来の周波数アンカーを削除」を参照）
- `src/envelope_transport.hpp` / `.cpp` — 揃えた base/target の包絡を1次元の最適輸送で補間する（包絡の混ぜ方「最適輸送（高域のみ）」（2026-12-22 までの名前は「OT で補間」）と「最適輸送（全帯域）」。試作、GUI 非依存）。
  各フレームで運ぶ帯を決める部分は `plan_transport_bands`（ot_lab が帯を書き出すのにも使う）
- `src/session_io.hpp` / `src/session_io.cpp` — セッション JSON と文字列の相互変換（tcmorph のアンカー形式も読む。GUI 非依存）
- `src/session.hpp` / `src/session.cpp` — セッションのファイル保存/読み込み（音声の解析を含む）と App への適用
- `src/log.hpp` / `src/log.cpp` — スレッドセーフな動作ログ `applog`（新しい方から 5,000 行まで保持）
- `src/freqscale.hpp` — Hz ↔ ERB レート変換
- `src/result.hpp` — 失敗しうる処理の戻り値 `Result<T>` / `Status`（コアの関数の失敗の返し方の約束も書いてある）
- `src/resource_path.hpp` / `.cpp` — 同梱の資材（font/・licenses/・python/・.env/）を `x` → `../x` の順に探す
- `src/launch_options.hpp` / `.cpp` — コマンドライン引数の解釈（サブコマンド `gui` / `batch` と各オプション）と UTF-8 での取り出し（コア）
- `src/cli_commands.hpp`・`src/cli_common.hpp` / `.cpp`・`src/cli_auto_anchors.cpp`・`src/cli_convert.cpp`・`src/cli_export.cpp`
  — ウィンドウを開かないサブコマンド `auto-anchors`・`convert`・`export`（コア。2026-11-17 に `batch_cli` を分けた）
- `src/auto_anchor_pipeline.hpp` / `.cpp` — 音声と書き起こしからアンカー自動生成までを一続きで行う（`auto-anchors`。コア）
- `src/tcmorph_manifest.hpp` / `.cpp` — tcmorph の `manifest.json` から音声のパスと標本化周波数を読む（`convert`。コア）
- `src/speech_tools.hpp` / `src/speech_tools.cpp` — Python ツールの呼び出し（子プロセス起動・JSON の
  要求/応答・終了時の停止）と結果の型（`Formants` / `Segmentation`）
- `src/speech_view.hpp` / `src/speech_view.cpp` — フォルマントの重ね描き、音素セグメンテーションのプロット
- `src/formant_smoothing.hpp` / `src/formant_smoothing.cpp` — フォルマントの移動平均（GUI 非依存）
- `src/auto_anchors.hpp` / `src/auto_anchors.cpp` — 音素アライメントとフォルマントからのアンカー自動生成（GUI 非依存）
- `python/speech_tools.py` — フォルマント推定（parselmouth）と音素セグメンテーション（MFA）の本体
- `src/app_icon.*` / `src/app_icon_data.inc` / `src/app_icon.rc.in` — ウィンドウアイコン（埋め込み RGBA）と
  Windows 用リソース（.ico を実行ファイルに埋め込む）
- `tcmorph/` — モーフィングエンジン（ドキュメントは `tcmorph/README.md`, `tcmorph/docs/`）
- `tools/ot_lab/` — 包絡の OT の改良を Python で試す環境（開発用、配布物に含めない）。`ot_lab.cpp`（コマンド `bin/ot_lab`。
  入力の書き出しと合成）、`otlab/`（Python。現行の OT の再現・指標・案の一覧）、`check_repro.py`・`run.py`・`plot_frame.py`、
  `animate_transport.py`（変位補間のアニメーション）、`otlab/experiment.py`（実験の比較と表）、`experiments/`（1回ごとの実験のスクリプト）、`README.md`（使い方）
- `tools/gen_icon.py` — アイコン（`icon/*.png`, `icon/morphingaligner.ico`, `src/app_icon_data.inc`）の生成
- `tools/install-desktop-entry.sh` / `uninstall-desktop-entry.sh` — Linux のデスクトップエントリ登録/解除
- `python/environment.yml` — 音声解析の Python 環境の定義（conda-forge のみ、版を固定）
- `install-win.bat` + `python/install-env.ps1` / `install.sh` — 音声解析の Python 環境（`./.env`）を作る
- `tests/core_test.cpp` — コアの単体テスト（`-DMORPHALIGNER_BUILD_TESTS=ON` で作る。build.yml が実行）
- `tests/speech_tools_test.cpp` — C++ → Python の結合テスト（同上。ci.yml が実行）
- `README.md` — 利用者向けの説明（インストール・音声解析のセットアップ・ライセンス）
- `.github/workflows/build.yml` — ビルド・配布物の作成と検査（再利用ワークフロー）
- `.github/workflows/release.yml` — タグ push で build.yml を呼び、リリースを作る
- `.github/workflows/ci.yml` — push ごとのビルド確認と、音声解析の環境構築＋結合テスト（週1回も）
- `CMakeLists.txt` / `vcpkg.json` / `CMakePresets.json` / `vcpkg-configuration.json` — ビルド構成
  - ソースは明示的に列挙する（2026-09-25 から。以前は `src/*.cpp` の glob）。GUI に依存しないものは
    静的ライブラリ `morphaligner_core`、GUI（ImGui / ImPlot / GL / App）に触れるものは本体に入れる。
    ファイルを足したら `CMakeLists.txt` のどちらかに追記すること。

## 実装済み機能

### 解析パイプライン（`analysis.cpp`）
※ 初期実装の記録。2026-09-25 から解析は `analyze_channel`（F0・スペクトル包絡・非周期性）の1回にまとめ、
`Spectrogram` は `values` を持たない要約になった（下の「リファクタリング第4段階」）。
1. `ma::decoder` でファイルをデコード（interleaved float）
2. モノラル double へダウンミックス（WORLDの入力形式）
3. WORLD `Harvest` で F0 推定（`frame_period = 5.0 ms`）
4. WORLD `CheapTrick` でスペクトル包絡を推定 → `spectrogram[frame][fft_size/2+1]`（パワースペクトル）
5. `10*log10` で dB 化し、**行優先・row 0 = 最高周波数**のレイアウトで `Spectrogram` に格納
   - `Spectrogram`: `num_frames`, `num_bins`, `fs`, `duration`, `db_min`, `db_max`, `values`（float, dB）

### GUI（`main.cpp`）
※ 初期実装の記録。現在の描画は `ui.cpp`（`draw_root`）、アンカーは `anchors.cpp` に分離済み。
- 画面を**縦に 1:4 分割**（左=操作パネル、右=表示パネル）。フルビューポートの単一ウィンドウ。
- `Track` 構造体（1音声分の状態: `name` / `path` / `status` / `spec` / `tex`）を base・target の2つ保持。
  GLテクスチャを所有するため**非コピー**。
- **左パネル**: base/target それぞれに「読み込む」「再生」ボタン＋情報（Hz, 長さ）。
  - 読み込み: `tinyfd_openFileDialog`（wav/flac/mp3/ogg）→ `analyze_file` → テクスチャ生成
  - 再生: `ma::engine::play_oneshot`（共有エンジン、頭から再生のfire-and-forget）
  - 同一ラベルのボタン衝突は `ImGui::PushID(&tr)` で回避
- **右パネル**: スペクトル包絡を**縦2段（上=base、下=target）**表示。各段に dB カラースケール凡例（`ColormapScale`）。未読み込みの段は案内テキストのみ。

### 描画の最適化（重要）
- 当初 `ImPlot::PlotHeatmap` を使用 → **毎フレーム bins×frames セルをCPUで再生成**し重かった
  （fs=44100で bins≈1025、数秒でframes数百 → 約60万セル/フレーム）。
- **テクスチャ化で解決**: 読み込み時に dB値を Viridis の256段LUTでRGBA化し、`glTexImage2D` で
  GPUテクスチャに一度だけ焼く（`make_spectrogram_texture`）。表示は `ImPlot::PlotImage` で**1クアッド**。
  → 描画コストがセル数に非依存（O(1)）。ユーザー確認済みで体感軽くなった。
- テクスチャの向き: row 0（最高周波数）が上に来るよう配置。`PlotImage` の bounds は
  `(0,0)`〜`(duration, fs/2)`、uv はデフォルト。
- カラーマップは `kColormap = ImPlotColormap_Viridis` に統一（テクスチャの色と凡例が一致）。
- 補間は `GL_LINEAR`（拡大時に滑らか。くっきり見せたい場合は `GL_NEAREST`）。

### 時間軸アンカー（`main.cpp`）
- `Anchor { double base_t; double target_t; }` を対応ペアとして `App::anchors` に保持。
- スペクトログラムを**左クリック**すると、その時間に新規アンカーを追加。
  base/target 両方に**同じ時間**で1本ずつ縦線が立つ（クリックしていない側にも打つ）。
- 縦線は **`ImPlot::DragLineX`**（ドラッグツール）で描画。静的な描画ではなく、掴んで動かせる。
  `out_hovered/out_held` で線ドラッグ中は新規追加を抑止（時間ラベルは表示しない）。
- 左クリックを追加に使うため、**パンを中ボタンに変更**（`GetInputMap().Pan = Middle`）。
  精密配置のため軸レンジは `Always`→`Once`（初期フィット後はズーム/パン可）。
  さらに `SetupAxisLimitsConstraints` で両軸を `[0,duration]×[0,fs/2]` に制約し、
  データ範囲外へのズームアウト/パンを禁止。
- 左パネルにアンカー数表示と「全消去」ボタン。
- 注: base/target は時間が同じ値で初期化されるだけで、以後は各線を独立にドラッグして
  対応（アライメント）を編集する想定。

### ペア可視化: パネル間の対応線（`main.cpp`）
- 上下のスペクトログラムにまたがって、対応する base↔target アンカーを直線で結ぶ。
- 端点の縦位置は `GetPlotPos()`/`GetPlotSize()` から得た**プロット矩形のピクセル端に固定**
  （base=下端、target=上端）。横位置のみ `PlotToPixels(x,0).x` で時間軸に追従。
  → 周波数軸をズームしても縦位置が動かない（data値0/fs/2をピクセル変換すると崩れるため固定にした）。
- `EdgePoint{pos, visible}` に格納し、`draw_right_panel` が両端点を受け取って
  `ImGui::GetForegroundDrawList()->AddLine` でスクリーン空間に結線。
  ズームで時間が表示範囲外（`GetPlotLimits` の X 範囲外）の端点はスキップ。

### 周波数軸アンカー（`ui.cpp`）
- 時間アンカー線の上に打つ周波数対応。`FreqAnchor{base_f,target_f}` を `Anchor::freqs` に保持。
- 各パネルの線上に **`ImPlot::DragPoint`** で表示。X は親の時間アンカー時刻に毎フレーム固定し、
  Y（周波数）だけ動かす。`ImPlotDragToolFlags_Delayed` でドラッグ中も X が線上に留まる。
- 操作モードを Ctrl で切替（同じ x 上の線と点でドラッグ対象が競合するため）:
  - Ctrl なし … 時間線ドラッグ可 / 周波数点ロック（`NoInputs`）
  - Ctrl あり … 時間線ロック（`NoInputs`）/ 周波数点ドラッグ可
  - Ctrl+左クリック（点以外の線上, ピクセル距離で最寄り線を判定）で追加、
    Ctrl+左ドラッグで移動、Ctrl+右クリックで削除。
- `main.cpp` で `GetInputMap().OverrideMod = ImGuiMod_None`（既定の Ctrl=DnD/入力無視を解除）。
- 番号は時間アンカー内の並び順（`j+1`）。base/target が同番号＝対応。
  表示範囲（`GetPlotLimits`）外の点はラベルを出さない。
  ※ 2026-09-16 に自前描画＋カーソル近傍の1本のみ表示へ変更（下の「アンカーの視認性の改善」）。

### アンカーの保存/読み込み（`session.cpp`）
- `nlohmann-json` で JSON 保存/読み込み。スキーマ:
  ```json
  { "version":1,
    "waves": {"base":"...","target":"..."},
    "anchors":[ {"time":{"base":..,"target":..},
                 "freqs":[{"base":..,"target":..}]} ] }
  ```
- freqs は base/target のペア配列（内部モデルと一致、長さ食い違いが起きない）。
- 読み込みは JSON パース → waves 取得 → 音声の存在確認 → アンカー検証 → 音声復元 →
  アンカー適用の順。音声が見つからない/開けない場合はエラー表示して中止（状態を壊さない）。
- `load_track` からパス指定版 `load_track_from_path` を抽出し共用。
- 左パネルに保存/読み込みボタン。既定パスはカレントディレクトリ
  （実行ファイルのパス取得は OS 固有になるため移植性優先）。

### モーフィング（旧・自前実装、`morphing.cpp`）
※ **2026-09-16 に tcmorph へ差し替えて廃止**（下の「モーフィングエンジンを tcmorph に差し替え」）。
UI も後にモーフィングタブへ移動している。以下は当時の記録。

Kawahara の generalizedTCmorphing.m を参考に、2ソース(base/target)＋軸ごとの率
(tx=時間 / fx=周波数 / fo=F0 / sl=スペクトル / ap=非周期性)で実装。UI は一律スライダ
（`MorphRates::uniform(r)` で全軸同値を渡す）。
- 解析: `ma::decoder`→mono→WORLD Harvest(F0)+CheapTrick(sp)+D4C(ap)。base/target は
  同一 fs 前提（fft_size も一致）。
- 時間軸: 時間アンカーを base_t 昇順に整列＋両端に境界(0,0)/(dur,dur)を追加。
  セグメント長を log 補間して morphed timeline を作り、逆写像で各元の時刻を得る。
- F0: log 補間、voicing は重み閾値。無声側が優勢なら 0。
- 周波数軸: 各時間アンカーごとに「モーフ周波数→base/target 周波数」の全ビン写像を前計算し
  （`build_freq_warp`）、区間内で左右アンカーをビンごとに `s` 補間（時間方向に連続、MATLAB の
  `(1-lambda)*last + lambda*next` 相当）。周波数アンカーの本数が時間アンカー間で違っても可。
  sp は log 補間、ap は線形補間。
- 合成: WORLD Synthesis。WAV 出力は miniaudio のエンコーダ（`ma::write_wav`, 32bit float）。
- API: `MorphResult morphing(base_path, target_path, anchors, const MorphRates&)`。
  各軸は該当箇所で対応する率を使用（tx=timeline, fo=morph_f0, fx=周波数折れ線,
  sl=sp のlog補間, ap=ap の線形補間）。
- UI: 左パネルに率スライダ＋「生成して再生」（結果を `ma::engine::play_pcm` でメモリから
  直接再生。ファイルは書かない）＋「結果を WAV 保存」（ダイアログで明示保存のときだけ書く）。
  再生用に miniaudio_cpp へ `play_pcm`(ma_audio_buffer 使用)を追加。
- ヘッドレス検証済み（JVS 2話者、r=0→base長, r=1→target長, 全ケース有限出力）。
- 既知の制約: (1)同期実行で数秒 UI が固まる。(2)fs 不一致は未対応。(3)F0 は最近傍
  フレームサンプル。MATLAB との差分は下の「### 版を 26.11.10 に更新（2026-11-10）
- 連続書き出し（上の2節）を入れた版を `v26.11.10` としてリリース。新しい日付の版なので接尾辞は空に戻した。
- 包絡の平らさへの対策の試作（OT 由来の周波数アンカー、包絡の凹凸を戻す、包絡を OT で補間する）は
  ブランチ `experiment/morph-quality` に置いたままで、この版には含めていない（聴感での効果を確かめきれていないため）。
  （→ 2026-11-17 に main へマージした。下の「試作のブランチ `experiment/morph-quality` を main にマージ」）

### F0 の表示（2026-11-10）
アライメントタブのスペクトログラムに F0 の線を重ねられるようにした。左パネルの表示設定の「F0 を表示」
（ミニマップの下、既定 OFF）で切り替える。
- **F0 は読み込み時の WORLD（Harvest）のもの**（`MorphChannel::f0`）。モーフィングに使う F0 と同じなので、
  Python の環境が無くても出る。`make_f0_curve`（`analysis.cpp`）で時刻と ERB レート（Y 軸の座標）の列に
  直して `Track::f0` に持ち、`apply_track` で音声を読み込むたびに作り直す（毎フレーム変換しない）。
- 無声のフレーム（f0 = 0）は NaN にして、線を切る（フォルマントの移動平均と同じ扱い）。
- 色は暗い縁取りの赤い線。背景の viridis（低域は明るい黄緑になりやすい）、アンカー（橙）、フォルマント
  （白・水色・桃・灰）と見分けるため。フォルマントより下（先）に描く。
- 単体テストに 4 項目を追加（計 79 項目）: フレームごとの時刻、有声は F0 の ERB レート・無声は NaN、
  150 Hz の合成音で約 150 Hz、空のチャンネル。

### 版を 26.11.10a に更新（2026-11-10）
- F0 の表示（上の節）を入れた版を `v26.11.10a` としてリリース（同日の出し直しなので接尾辞 `"a"`）。

### コマンドライン: サブコマンド gui / batch（2026-11-16、`launch_options.cpp`・`batch_cli.cpp`）
※ 2026-11-17、`batch` は `auto-anchors`・`convert`・`export` に分けてなくした（下の「コマンドライン: batch を auto-anchors / convert / export に分ける」）。
GUI への読み込みと、ウィンドウを開かない処理を、最初の引数のサブコマンドで分けた（使い方は README）。
- **形式**: `morphingAlignerCpp gui [--base ...]` は従来の起動時の読み込み、`morphingAlignerCpp batch ...` は
  連続書き出しをして終わる。サブコマンドは大文字でもよい（`GUI`）。
- **サブコマンドの省略は誤り**（ユーザーの指示。終了コード 2）。ただし、引数が1つも無い起動は `gui` とみなす
  （デスクトップのアイコン・ダブルクリックでの起動、`morphingaligner.desktop` の `Exec` が引数なしのため）。
  サブコマンドなしの `--help` / `--version` も通す（全体の説明・版。CI が `--version` を使う）。
- **オプションの表**（`kOptions`）に、値を取るか・使えるサブコマンドを持たせた。別のサブコマンドのオプションは
  「--align は batch では使えません」のように知らせる。値を取らないオプションに `=` は付けられない。
  空の値は `--transcript` 以外は誤り（従来の「の値（パス）が空です」は「の値が空です」に変えた）。
- **batch の範囲は連続書き出しだけ**（ユーザーと相談して決めた最初の版）。
  ※ 同日、`--auto-anchors` でアンカー自動生成から走らせられるようにした（下の「batch --auto-anchors」）。アンカーを打つ作業（手動・自動生成・
  `--align`）はせず、GUI で保存したセッションを渡す前提。処理は GUI と同じ `analyze_channel` → `run_batch_export`
  なので、ファイル名と JSON も GUI の連続書き出しと同じ。
  - 入力は「音声のパスを含むセッション」か「`--base` と `--target`（＋ tcmorph のアンカー JSON の `--session`）」。
    音声のパスを含むセッションと `--base` / `--target` の同時指定は、GUI の起動時の読み込みと同じく誤り
    （セッションの中身は読むまで分からないので、実行時に確かめる）。アンカーが無ければ注意を出して続ける。
  - `--count`（2〜101）と `--out` は必須。`--prefix` の既定は GUI と同じく base と target のファイル名をつないだもの。
    `--sweep` は軸の名前のコンマ区切りか `all`（既定）。`--fixed` は「軸=率」のコンマ区切りで、変化させる軸を
    固定しようとしたら誤り（GUI は無視するが、コマンドでは指定の食い違いなので知らせる）。指定しない軸は 0。
  - 出力先は無ければ作る。**同じ名前のファイルがあれば中止**し、`--overwrite` で上書きする（GUI は既存の数を
    見せたうえで上書きするが、コマンドは確認できないので既定を安全側にした）。
  - 書き出しは別スレッドで走らせ、1本ごとに `[3/7] <ファイル名>` を標準エラーに出す。書き出したファイル
    （と JSON）の絶対パスは標準出力に1行ずつ出す（スクリプトから使えるように）。終了コードは 0 / 1（処理の失敗）。
- `main.cpp`: 引数の誤りには、誤りのあったサブコマンドの使い方を添える（`launch_command_of`）。`batch` は
  GLFW を初期化する前に `run_batch_command` を呼んで終わるので、画面の無い環境でも動く。
- 検証: `.test/test_session.json`（hai1 / hai2）で `batch --count 5 --sweep fo,sl --fixed tx=0.5` が 0.3 秒で
  5 本と JSON を書き、2回目は上書きを拒んで終了コード 1。サブコマンドなしの `--base a.wav` は終了コード 2。
- 単体テスト: 引数の解釈を書き直して 20 項目ほど足し、`batch` を実際に走らせるテスト（合成音2本とセッション
  から書き出す、ファイル名と一覧、上書きの拒否と `--overwrite`、軸の選択と `--no-manifest`、同時指定の誤り）を
  足した（計 109 項目）。

### batch --auto-anchors（2026-11-16、`auto_anchor_pipeline.cpp`）
※ 2026-11-17、`batch` は `auto-anchors`・`convert`・`export` に分けてなくした（下の「コマンドライン: batch を auto-anchors / convert / export に分ける」）。
`batch` で、音素アライメントとアンカー自動生成から書き出しまでを一続きで走らせられるようにした（使い方は README）。
- **一続きの処理**（`build_auto_anchors`、コア）: GUI がジョブで走らせている ①環境の確認（`run_check`）
  ②フォルマント推定 ③移動平均 ④音素アライメント ⑤`generate_auto_anchors` を順に呼ぶ。②と④は base / target を
  `std::async` で並行に走らせる（GUI も同時に走らせている）。計算の関数は GUI と同じなので、同じ設定なら同じ
  アンカーになる。音声の長さは GUI と同じ `MorphChannel::duration`。GUI 側のジョブは変えていない。
  Python のツールは `AutoAnchorTools`（`std::function` の組）で受け、テストでは偽物に差し替える。
- **オプション**: `--auto-anchors`、`--transcript`（batch でも使えるようにした。セッションより優先）、
  `--divisions`・`--formant-window`・`--max-formant`（既定と範囲は GUI と同じ。範囲は `AutoAnchorSettings` に移し、
  `SpeechState` の定数はそれを参照する）、`--acoustic-model`・`--dictionary`（MFA のモデル名）、`--save-session`。
  自動生成の設定・`--save-session`・batch の `--transcript` は `--auto-anchors` なしでは誤り
  （→ 2026-11-17 から `--save-session` は `--auto-anchors` なしでも使える。下の「batch: tcmorph の anchors.json と
  manifest.json からセッションを作る」）。
  最大フォルマントは**ひとまず base / target 共通**（ユーザーの指示。GUI と同じ）。
- **アンカーだけを作って止めるモード**（ユーザーの指示）: `--save-session` を付けて `--count` / `--out` を省くと、
  アンカーを作ってセッションに保存したところで終わる（自動のアンカーを GUI で確かめてから書き出せるように）。
  `--count` と `--out` は「両方あれば書き出す」に変えた（どちらか片方だけは誤り）。
- **入力の組み合わせ**: tcmorph のアンカー JSON と `--auto-anchors` は同時に使えない（アンカーの指定が2通りに
  なるため）。アンカーの入ったセッションなら「使わず作り直します」と出して続ける（GUI の自動生成も置き換える）。
  書き起こしが無ければ、引数だけで分かるときは終了コード 2、セッションを読んで分かったときは 1。
- **確かめる順番**: 書き出し先の既存ファイルと `--save-session` の保存先（あれば `--overwrite` が要る）を、
  時間のかかる MFA の前に確かめる。
- **記録**: 保存するセッションと書き出しの JSON の最上位に `auto_anchors`（分割数・窓幅・最大フォルマント・モデル名・
  base / target の音素列・アンカーの個数）を足す。書き出しの JSON へは `BatchExportRequest::manifest_extra`
  （最上位に足す JSON のオブジェクトの文字列）で渡す。
- **Ctrl+C**: Linux では Python / MFA の子を別のプロセスグループで起動しているので、端末の Ctrl+C が子に届かず、
  本体だけが終わると MFA が残る。`batch` の実行中だけ SIGINT を受け取って atomic を立て、MFA の待ちの間なら
  `terminate_speech_tools` で子を止め、書き出し中なら次の1本の前で止める（`BatchExportProgress::cancel`）。
  終了コードは 130。実際に MFA の途中で SIGINT を送り、子が残らないことを確かめた。
- 検証（実データ）: hai1 / hai2 ＋「はい」で、音素 `h a i` が両側で揃い、時間アンカー 7 個・周波数アンカー 28 個を
  作って 5 本を書き出した（MFA の並行実行は 19 秒）。harigane（「はりがね」）は 8 音素で時間アンカー 15 個・
  周波数アンカー 60 個（全体で 7 秒）。初回だけ環境の確認に約 90 秒かかった（MFA の初回起動。2回目以降は数秒）。
  GUI の自動生成の結果との突き合わせはしていない（手元の GUI のセッションは手で直したあとのものだったため）。
- 単体テスト（計 134 項目）: 偽物のツールでの一続きの処理（生成・分割数・音素の数の食い違い・環境なし・
  書き起こしなし・中止で子を止めること・記録）、引数の解釈（既定・誤り）、`batch` の `--auto-anchors` の実行
  （保存だけ・保存先の既存・書き起こしなし・書き出しと JSON の記録）。MFA を使う結合テストは、CI に実際の音声が
  無いので入れていない。

## MATLAB版との差分」を参照。

### スペクトログラムの周波数軸を ERB 尺度に（`freqscale.hpp` ほか）
- 表示の周波数軸を **ERB レート**尺度に（低域が広がり聴覚的に自然）。`freqscale::hz_to_erb`/
  `erb_to_hz`（Glasberg & Moore 1990）に変換を集約。
- テクスチャ(`app.cpp`)は各行を ERB 等間隔で再サンプル。Y軸座標は ERB レート、目盛りは
  `SetupAxisFormat` で Hz 表示。目盛り位置は **1-2-5 系列**（100,200,500,1000,…）で高域の密集を回避。
- `tr.y_min/y_max` と周波数アンカーの表示/入力（`DragPoint`）も ERB 基準に（アンカー値自体は Hz 保持
  なのでセッション互換。モーフィング処理は Hz のままで無関係）。

### ミニマップ（`ui.cpp`）
- スペクトログラムに VSCode 風ミニマップ（全体表示＋現在表示範囲の白半透明ボックス）。
  `draw_minimap` は `CanvasOnly | NoInputs`、軸装飾なしで全体を PlotImage。枠は前フレームの
  メイン表示範囲 `Track.view_*`（X=秒, Y=ERB）を `GetPlotDrawList` で矩形描画。
- 配置は `enum Minimap{None,Above,Below}`。base=上/target=下。本体はミニマップ分だけ縮め、
  base/target の本体高さは一致。左パネルの「ミニマップを表示」チェックボックス（既定 OFF）で切替。

### タブ化とモーフィングタブ（`ui.cpp` / `morphing.*` / `app.*`）
- 画面上部を `TabBar` で **「アライメント」/「モーフィング」** に分割（ログは全タブ共通の下部）。
- **モーフィングタブ（縦 4:4:1）**:
  - 上=**5軸スライダー**（tx/fx/fo/sl/ap、「全軸を一括操作」チェックで1本化）。
    スライダーを**離したタイミングで再合成**（`IsItemDeactivatedAfterEdit`）。
  - 中=**3×3 プロット**（列: Base/Morphed/Target × 行: F0 ライン / sp / ap ヒートマップ）。
    `BeginSubplots(LinkAllX|LinkRows)` で軸共有・隙間最小。目盛りラベルは左端列と最下行のみ、
    タイトルは最上行のみ。X=base/target の長い方、F0=共通最大×1.1、sp/ap=ERB 全域。
    sp は 3枚共通の dB レンジ、ap は [0,1] 固定で色スケールも共通。
  - 下=出力設定（「生成して再生」「再生」「WAV 保存」）。生成時間を %.2f ms でログ。
- `morphing_full()` を追加し base/target/morphed の f0/sp/ap（`MorphChannel`/`MorphOutput`）を公開。
  既存 `morphing()` は wave のみ返すラッパに（共通実装 morph_impl の want_data フラグ）。
- sp/ap の6枚のテクスチャは `rebuild_morph_textures`（app.cpp、ERB 等間隔の汎用
  `make_heatmap_texture`）で生成、`~App` で解放。
- 左パネルのモーフィング操作は撤去しタブへ集約（`App::morph_rate/morph_wave/morph_fs` →
  `morph_rates/morph_link/morph_out` に整理）。

### モーフィングタブの改善（2026-07-23）
- **base/target と morphed の分離**: `analyze_channel(path)`（1音源の解析）と
  `morphing_channels(base_ch, target_ch, anchors, rates)`（解析済みチャンネルから morphed のみ
  合成）に API を再構成（旧 `morphing`/`morphing_full` は廃止、MorphOutput は morphed+wave のみ）。
  - base/target はタブ表示時に `ensure_morph_channels` が解析（パス変更時のみ再解析、失敗パスは
    記録して再試行を防ぐ）。**音声を読み込めば生成前でも base/target のプロットが出る**。
    ※ 2026-09-25 から解析は読み込み時の1回だけで、`ensure_morph_channels` は `Track::channel` を取り込むだけ。
  - 再合成は morphed のみ（`rebuild_morphed_texture`）。**解析が走らなくなり大幅に高速化**。
  - sp 共通 dB レンジは base/target から算出（morphed は log 補間なので必ずレンジ内）。
  - ヘッドレスでリファクタ前後の出力一致を確認（r=0/0.5/1 の長さ・maxabs 同一）。
- **再合成トリガ**: スライダーの値が変わった各フレームで再合成。「リアルタイム更新」
  チェックボックス（既定 ON）で OFF=離した時のみ、に切替可能（低スペック環境向け）。
- **UI 調整**: ログ領域を従来の 2/3 に縮小し `CollapsingHeader` で折りたたみ可能に
  （`App::log_open`、高さは前フレームの開閉状態で決定）。グリッドの時間軸ラベルを非表示。
  出力設定とスライダー部をコンテンツ高さに（スライダーは一括切替でサイズが変わらないよう
  常に5本分を確保）。「全軸を一括操作」をヘッダ行へ移動。スライダーは最長ラベル基準の
  共通オフセットで中央揃え（バー位置が行間で揃う）。

### モーフィングの別スレッド化（2026-07-23）
- `request_morph`（std::async でワーカー起動）＋`poll_morph_job`（draw_root で毎フレーム完了回収）。
  GL テクスチャ更新・ログ・再生はメインスレッド側で実施。
- 実行中の再要求は pending に畳み、完了後に**最新条件で1回だけ**再実行（コアレス）。
- base/target チャンネルは `shared_ptr<const MorphChannel>` で共有（解析し直しで差し替わっても
  実行中ジョブは自分の参照を保持）。アンカー/率はジョブ起動時にコピー。
- 世代カウンタ `morph_epoch` で、base/target 差し替え後に完了した古い結果を破棄。
- 出力行に「生成中...」表示。スライダー操作・生成で UI がブロックしなくなった。
- main に Threads::Threads を明示リンク。非同期実行の出力一致をヘッドレスで検証済み。

### ファイル読み込み・ダイアログの別スレッド化（2026-07-23）
- 汎用 UI ジョブ: `launch_ui_job`（ワーカーでダイアログ＋重い処理を実行し「メインスレッドで
  適用する処理」を返す）＋`poll_ui_job`（draw_root で毎フレーム回収）。同時1本、実行中は
  関連ボタンとタブ切替を無効化（選択中タブの中身は操作可能なまま）。
- 非同期化: 音声「読み込む」（ダイアログ＋analyze_file→apply_track）、セッション保存
  （ダイアログのみワーカー）、セッション読み込み（ダイアログ＋JSON＋両音声解析→
  apply_session_data）、WAV 保存（ダイアログ＋書き出し）、モーフ用 base/target 解析。
- 下回り: applog をスレッドセーフ化（mutex、lines() はスナップショット返し）。
  `load_track/load_track_from_path` → `analyze_file`(worker)＋`apply_track`(main) に分離。
  `load_session` → `load_session_data`(worker-safe)＋`apply_session_data`(main) に分割。
- GL（テクスチャ）と App の状態変更は必ず適用クロージャ＝メインスレッドで実行する規約。
- tinyfd はダイアログを閉じるまでブロックするため、ワーカー実行で「応答なし」を解消
  （Linux では zenity/kdialog のサブプロセスなので非メインスレッドで安全）。

### フォント同梱とライセンス表示タブ（2026-07-23）
- **フォント同梱**: Windows ビルドでシステムフォントが見つからず文字化けするため、
  Gen Interface JP Regular（OFL v1.1、Inter ベースの日本語フォント）を `font/` に同梱。
  `main.cpp` の候補パスはカレント起動と bin/ 起動の2つ（システムフォントのフォールバックは削除）。
  OFL はソフトウェアへの同梱・再配布を明示的に許可（OFL.txt の同梱が条件、フォント単体販売のみ禁止）。
- **ライセンス表示タブ** (`draw_license_tab`): 左=同梱物リスト(1) / 右=条文表示(4)。
  条文はファイルから遅延読み込みしてキャッシュ。タブは機能タブと区別するためグレー系
  （`ImGuiCol_Tab*` 5色を PushStyleColor）。※右端寄せ（Trailing や自前タブ風ボタン）は
  試したが見た目/挙動が安定せず断念。
- **同梱条文の選定**: バイナリ配布時に条文明記が必要なもののみ `licenses/` に同梱
  （Dear ImGui/ImPlot/nlohmann JSON=MIT、WORLD=修正BSD、＋フォントの OFL.txt）。
  zlib 系（GLFW, tinyfiledialogs）と public domain/MIT-0（miniaudio）は義務がないため省略。
  ※ 2026-12-22 に GLFW を SDL3 に替え、`licenses/sdl3.txt` を足した（SDL3 に含まれる yuv2rgb が修正BSD のため）。
- **条文の等幅表示**: 条文は等幅前提の整形なので、ImGui 埋め込みの ProggyClean を第2フォント
  として追加（`load_fonts()` → `App::mono_font`）し、条文本文だけ `PushFont` で切り替え。
  追加ファイル・追加ライセンス不要（imgui 同梱・MIT）。vcpkg の imgui ポートは
  `misc/fonts/` の TTF（Roboto, Cousine 等）をインストールしない点に注意。

### モーフィングエンジンを tcmorph に差し替え（2026-09-16）
- 自前のワープ/補間実装を廃し、`tcmorph::aligner::WordTV2WMorphing`（`wordTV2WmorphingEngineRev.m`
  の移植）を使う。本アプリは morphingAligner 相当（2素材）なので N 素材の `GeneralizedTCMorphing`
  ではなく aligner 側。オプションは既定（MATLAB の挙動を再現する側、声道長比 1.0）。
- `MorphChannel` は `tcmorph::WorldParameter` を直接保持。sp/ap は Eigen の `MatrixXd(nbin, n_frames)`
  列優先で、CheapTrick/D4C へ各列の先頭ポインタをそのまま渡す（コピー不要）。
- アンカーの整形（`build_anchors`）: tcmorph は時間アンカーの**狭義単調増加**を要求する。崩れると
  モーフ後タイムラインが後戻りし広帯域ノイズになるため、範囲外・重複を落としたうえで target 側が
  単調になる最大部分列を **DP** で選ぶ（貪欲だと1本の交差で以降が全滅する）。周波数アンカーは
  base_f 昇順に並べ替え、`(本数, 時間アンカー数)` の 0 詰め行列にする。範囲は最終フレーム時刻基準。
- 読み飛ばしたアンカー数とエンジンの警告は `MorphOutput::warnings` → ログ（内容が変わったときだけ）。
- 合成長は最終フレーム時刻ちょうど（MATLAB の Synthesis と同じ長さ）。
- 検証: rate 0/0.25/0.5/0.75/1 で NaN・フレーム欠落なし。rate 0/1 と元音声の短時間パワー包絡の
  相関 0.994 / 0.996。アンカー0本・交差・範囲外・0Hz でも例外なし。

### tcmorph 形式のアンカー JSON の読み込み（2026-09-16）
- 「セッション読み込み」はトップレベルに `objects` があれば tcmorph 形式（`anchor_io.hpp`）と判定。
  音声パスを持たないので、**現在の base/target にアンカーだけを乗せる**（未読み込みなら中止）。
- `objects[0]`=base、`objects[1]`=target。形式検証は `tcmorph::io::ParseAnchorSet` に任せる。
  周波数アンカーの 0 詰めは落とす。
- 本アプリは周波数アンカーを base 側周波数順に並べ替えるため、逆転したアンカーを含むファイルは
  tcmorph 単体と結果が変わる（読み込み時にログで補足）。

### パス表示と「離したら再生」（2026-09-16）
- 左パネルの Base/Target はファイル名のみ表示（フルパスはツールチップ）。
- モーフィングタブに「離したら再生」（既定 OFF）。再生予約を `morph_play_request`（次に開始する
  ジョブ）と `morph_job_play`（実行中ジョブ、開始時に確定）に分け、pending に畳まれた古い率の
  結果が再生を横取りしないようにした。リアルタイム更新 ON でも離したフレームで再合成を要求する。

### アンカーの視認性の改善（2026-09-16、`anchors.cpp`）
- 番号ラベルは**カーソル近傍の時間アンカー1本ぶんだけ**表示。対象は「ドラッグ中の線 → ホバー中の
  周波数点 → 最も近い線（15px 以内）」の順。base/target で共有するため、今フレームのホバーを
  `App::hover_anchor` に集めて次フレームの `active_anchor` にする（1フレーム遅延）。
- 同じ線上のラベルは画面 Y でソートして最小すき間だけ押し広げ、引き出し線を必ず引く
  （`ImPlot::Annotation` は位置を厳密に決められないので同じ見た目を自前描画）。
- 対応線は常に全部を α0.35 で描き、active の1本だけ不透明。時間線は 1.0px、active のみ 2.0px。
  点は 3.5px。※「1本強調＋残り減光」は一斉に明滅してうるさかったので不採用。

### Ctrl+ホイールで周波数軸ズーム（2026-09-16）
- プロット領域上で Ctrl+ホイール → Y（周波数）ズーム（従来は軸ラベル上のみ）。「Ctrl=周波数方向」で
  アンカー操作と揃う。Ctrl 中は X 軸も Lock して時間軸ズームの同時発火を防ぐ（副作用: Ctrl 中は X の
  中ドラッグパンも止まる。許容）。

### アプリアイコン（2026-09-17）
- 意匠は `tools/gen_icon.py` が持ち、`icon/*.png`・`icon/morphingaligner.ico`・`src/app_icon_data.inc`
  を生成。ウィンドウアイコン（16/32/48/64px RGBA）は実行ファイルに埋め込み `glfwSetWindowIcon` へ。
- Windows: `.ico` を `app_icon.rc.in`（configure_file で絶対パス展開）で実行ファイルに埋め込む。
  ※ 2026-09-25 からリソース名は `GLFW_ICON`（ウィンドウクラスのアイコンにも使われる。下の節）。
  2026-12-22 に SDL3 へ替えたので `APP_ICON` にした（SDL は名前によらず最初のアイコンを使う）。
  rc.exe には `/c65001` を渡す（UTF-8 コメントが化けるため）。.ico は 128px 未満 BMP / 以上 PNG。
- Linux(GNOME): タスクバーは WM_CLASS で .desktop に紐づけるため、`tools/install-desktop-entry.sh`
  で登録（外に出るのはシンボリックリンク1個、`Path=` で作業ディレクトリを固定、`NoDisplay=true`）。
- WM_CLASS / Wayland app_id は `main.cpp` で `morphingAligner` に固定（タイトルに版を入れても
  `StartupWMClass` と一致させるため）。

### 配布・リリース（2026-09-17）
- 実行ファイル名を `morphingAlignerCpp`（Windows は `.exe`）に変更。
- `.github/workflows/release.yml`: `v*` タグ push で linux-x64 / windows-x64（`x64-windows-static`、
  静的 CRT）をビルドし、tar.gz / zip を GitHub リリースに添付。両環境 Ninja（Windows は
  `ilammy/msvc-dev-cmd`）、CMake は `lukka/get-cmake`、vcpkg バイナリキャッシュあり。
- 配布物は実行ファイルを直下に置き、`font/` `licenses/`（Linux は `icon/` `tools/` も）を同梱。
  中身の検査（必要ファイル・ldd の未解決）もワークフロー内で行う。
- タグと `project()` の VERSION が食い違うとビルドを止める（`-rc1` などの接尾辞は可）。
- MSVC では `CMAKE_CXX_FLAGS` を上書きしない（`/EHsc` が消えて例外処理が壊れるため）。
- Eigen は `find_package(Eigen3 CONFIG REQUIRED)`（版指定なし）。vcpkg の eigen3 は 5.0.1 を名乗り
  3.4 指定を満たさないため。3.4.0 と 5.0.1 で WAV がバイト一致することを確認済み。
- 版を 26.09.17 に設定。

### フォルマントと音素セグメンテーション（Python 連携、2026-09-24）
C++ から `./.env` の Python を子プロセスで呼び、parselmouth（Praat）でフォルマント、
Montreal Forced Aligner（MFA）で単語/音素の区間を求めて画面に重ねる。
- **呼び出し方式**（`speech_tools.cpp` ↔ `python/speech_tools.py`）: 呼び出しごとに一時
  ディレクトリを作り、要求/応答を UTF-8 の JSON ファイルでやりとりする（コマンドライン経由の
  日本語が Windows の ANSI コードページで化けるのを避ける）。子の標準出力/エラーは同じ
  ディレクトリのログに回し、応答が無いときだけ末尾をエラーに添える。想定内の失敗は
  スクリプトが `ToolError` の文言を `error` に詰めて返す。
  - Windows は `CreateProcessW`（`CREATE_NO_WINDOW`）。ログのハンドルは起動の瞬間だけ継承可にする
    （同時に起動した別の子へ漏れて一時ディレクトリが消せなくなるのを防ぐ）。Linux は `posix_spawn`。
  - Python は環境変数 `MORPHALIGNER_PYTHON` → `.env/python.exe`（Linux は `.env/bin/python`）→
    `../.env/...` の順に探す。スクリプトは `python/` と `../python/`。
  - 終了時: 子は Job Object（Linux はプロセスグループ）に入れ、`main.cpp` がループ後に
    `terminate_speech_tools()` で孫の MFA ごと止める（止めないと future が子を待ち、閉じた後も
    数十秒固まる）。スクリプトの作業ファイルも C++ 側の一時ディレクトリ内に作らせるので残らない。
- **ジョブ**（`ui.cpp`。※ 2026-09-25 から `speech_controller.cpp` の `App::jobs.tools`）: `App::tool_jobs`（複数同時可、ui_job とは別枠）。完了時の適用処理で
  `Track::path` が変わっていたら結果を捨てる。実行中は `Track::formant_busy / align_busy`。
- **フォルマント**: Burg 法（time_step 5ms, 5 本推定, 最大フォルマント既定 5500Hz, 表示 F1–F4）。
  未定義フレームを除いて ERB に変換して保持し、スペクトログラムに `PlotScatter`（半径 1.5px,
  `NoFit`）で重ねる。色は F1 白 / F2 水色 / F3 桃 / F4 灰（viridis とアンカーの橙の両方から離す）。
- **音素セグメンテーション**: `mfa align_one`。japanese_mfa の辞書は 54 万行あり毎回全部読む
  ため 1 発話 3〜8 分かかっていた → **書き起こしの部分文字列になる語だけに絞った辞書**を渡して
  約 20 秒に短縮（sudachi の分割結果は書き起こしの部分文字列なので結果は同じ）。
  MFA は実行のたびにモデルを `<MFA_ROOT_DIR>/extracted_models` に展開し直し、同時実行で
  展開が衝突して壊れた状態が残るため、子の `MFA_ROOT_DIR` を呼び出しごとの一時ディレクトリに
  向け、音響モデルは zip のフルパスで渡す（base/target の同時実行・別の MFA と並行しても安全）。
- **表示**（`speech_view.cpp`）: 単語/音素の2段の独立プロット（※ 後に音素の1段のみに変更。下の
  「音素のみの表示とフォルマントの移動平均」）。base は上、target は下（ミニマップと
  同じく外側に置き、パネル間の対応線をまたがない）。時間軸は `SetupAxisLinks` で
  `Track::view_x0/x1` を共有してスペクトログラムと連動し、`BeginAlignedPlots` でプロット領域の
  左右端を揃える。無音（`<eps>`/`sil`）は塗らず、`spn`（辞書にない語）は橙。区間に収まらない
  ラベルは出さずホバーのツールチップで読む。結果が片方だけでも両方に枠を出して本体の高さを揃える。
- **UI**: 左パネルの「音声解析（Python）」。当初はトラックごとに書き起こしと「フォルマント」
  「音素アライン」ボタンを置いたが、同日の整理（下の「左パネルの整理」）で共通化・自動化した。
  設定（最大フォルマント、MFA のモデル名、Python の検出状況）は折りたたみの「設定」内。
- **IPA の字形**: MFA の日本語音素は ɕ ʑ と無声化の ̥（U+0325）を含み、Gen Interface JP に無い。
  OS のフォント（Windows: Segoe UI、Linux: DejaVu Sans）が見つかれば MergeMode で合成して補う
  （同梱はしない）。ImGui は結合文字を合成しないので ̥ は直後に小さく出る。
- 配布物に `python/` を追加（環境は同梱しない）。`.env` を `.gitignore` に追加。
- 検証: 検証用プログラム（スクラッチ）で、フォルマント（F1–F4 各 81 フレーム）、日本語を含む
  パス、base/target 同時アライン、空の書き起こしのエラー、終了処理（0.2 秒で戻り python/mfa が
  残らない）、一時ディレクトリが残らないことを確認。GUI はフォルマントの重ね描きを目視確認し、
  音素セグメンテーションのプロットはユーザーが動作確認済み。Linux 側のプロセス起動
  （posix_spawn）はビルド・動作とも未確認。

### 左パネルの整理（2026-09-24）
- Base/Target の「読み込む」「再生」を1行に。
- 「アンカー: n」の右に「(?)」（ホバーで操作説明の全文）と右寄せの「全消去」を置き、
  3 行あった操作説明をツールチップへ移した（`help_marker` / `right_aligned_button`）。
- **フォルマントは読み込み時に自動で推定**: `ensure_formants`（draw_root で毎フレーム）が
  `Track::formant_path != Track::path` を見て起動する。音声の読み込み・セッション読み込みの
  どちらの経路でも走り、起動時に formant_path を記録するので失敗しても再試行ループしない。
  最大フォルマントを変更・確定すると `invalidate_formants` で推定し直す。UI は表示の切替のみで、
  **表示は既定でオフ**（`App::show_formants = false`）。
- **書き起こしと音素アライメントを base/target で共通化**: `App::transcript` を1つだけ持ち、
  「音素アライメント」ボタンで読み込み済みの両方に MFA を走らせる（同時実行、約 20 秒）。
  セッション JSON は `transcript`（文字列、任意項目）で保存/復元する。

### 音素のみの表示とフォルマントの移動平均（2026-09-24）
- **音素セグメンテーションは音素ティアのみ表示**（1段）。MFA は単語ティア（`words`）も返すが
  使わない（`phone_tier` が `phones`、無ければ最後のティアを選ぶ）。Y 目盛りは「音素」。
- **フォルマントの移動平均**: 左パネルの「フォルマント」の下に「移動平均」チェックと窓幅 [ms] の
  スピンボックス（`InputInt`、5 刻み・既定 50 ms・5〜500 ms。フォルマント表示オフ時は無効）。
  - `smooth_formants`（`speech_view.cpp`）: 各時刻を中心とする ±窓幅/2 の点を Hz で平均し、表示用に
    ERB へ変換（尺取りで O(n)）。最小フレーム間隔の 2.5 倍より空いた所（推定できなかったフレーム）
    で区間を分け、区間をまたいで平均しない。区間の境目に NaN を1点挟み、`PlotLine`（SkipNaN なし）で
    線を途切れさせる。区間の端では窓が欠けた分だけ点数が減る（端の値は内側寄りになる）。
  - 結果は `Track::formants_ma` に保持し、推定結果の受け取り時と窓幅の変更時だけ作り直す。
  - 移動平均がオンのときは元の点を薄く（α0.35）し、移動平均を同じ色の 1.5px の線で重ねる。
  - 検証: 検証用プログラムで手計算と一致（窓 10 ms で端 150・内側 200 など）、欠落をまたがず
    NaN の切れ目が入ることを確認。

### アンカー自動生成（2026-09-24、`auto_anchors.cpp`）
左パネルの「音声解析」の「分割数」スピンボックス（1〜10、既定 2）と「アンカー自動生成」ボタン。
ボタンは base/target の両方で音素アライメントとフォルマント推定が終わり、どちらも実行中でない
ときだけ押せる。既存のアンカーがあれば確認のモーダルを出してから**置き換える**。
- **音素の対応**: 無音（`is_silence_label`: 空・`<eps>`・`sil`・`sp`）を除いた音素を base/target で
  先頭から順に対応させる。数が違えば両方の音素列をログに出して中止。ラベルが違う箇所があれば
  警告だけ出して順番どおりに対応させる。
- **時間アンカー**: 各音素の始まり、最後の音素の終わり、途中のポーズ直前の音素の終わり（両側とも
  ポーズがあるときだけ。片側だけだとポーズの無い側で次の音素の始まりと重なるため）。加えて各音素の
  区間を分割数で等分する位置（両側で同じ割合）。直前のアンカーより両側とも先（1e-4 s 超）のときだけ
  追加し、音声の両端は打たない（時間アンカーの狭義単調性を保つ）。
- **周波数アンカー**: 各時間アンカーの時刻で `Track::formants_ma`（UI の窓幅の移動平均。移動平均の
  表示がオフでも使う）の F1〜F4 を線形補間で読み、base/target の両方で値が取れた F_k だけを対にする
  （推定できなかった区間の切れ目の NaN にかかる時刻は打たない）。
- 無音判定と音素ティアの選択は `speech_tools.hpp` の `is_silence_label` / `Segmentation::phones()` に
  まとめ、表示（`speech_view.cpp`）と共用。
- 検証: 検証用プログラムで hai1/hai2（「はい」）の実データから、n=1 で音素境界 h|a|i＋終端の 4 本、
  n=2 で中点を加えた 7 本の時間アンカーと各 F1–F4 の周波数アンカーが生成されることを確認。合成
  データで、両側ポーズでの終端アンカー、ラベル違いの警告、音素数不一致での中止を確認。

### 描画が欠ける不具合の修正: OpenGL 3.3 core を要求（2026-09-24）
- **症状**: base/target を 0.8 秒ほどの音声（`.test/fhi_4j34.wav` / `mis_4j34.wav`）にしてフォルマントと
  移動平均を表示すると、target 側の移動平均の線と dB カラースケールが消えた（hai1/hai2 では起きない）。
- **原因**: `main.cpp` が OpenGL 3.0 を要求しており、Intel の Windows ドライバでは 3.0.0 のコンテキストが
  返る。ImGui の OpenGL3 バックエンドは GL 3.2 以上でないと頂点オフセット（`RendererHasVtxOffset`）を
  有効にしないため、1つのウィンドウの描画リストが 16bit インデックスの上限（65536 頂点）を超えると、
  以降の描画が崩れる。base/target のスペクトログラムは同じ子ウィンドウ（=同じ描画リスト）で、
  フォルマントの点（輪郭つき円は1点約 50 頂点）が両トラック分積み上がって上限を超えていた。
- **対処**: OpenGL **3.3 core**（forward compat つき、GLSL `#version 330`）を要求し、作れなければ従来の
  3.0 に戻す。自前の GL 呼び出し（テクスチャ生成・更新・削除、glViewport/glClear）は core でも
  有効なものだけ。あわせてフォルマントの点を塗りのみ（約 10 頂点）にして頂点数を減らした。
  起動時に OpenGL の版と頂点オフセットの有無をログに出す（無効なら注意書きつき）。
  この環境では「OpenGL: 3.3.0 - Build 32.0.101.7085（頂点オフセット: 有効）」になることを確認。
- ついでに、**同じファイルを読み込み直すとフォルマントが消えたまま再推定されない**不具合を修正
  （`apply_track` で `Track::formant_path` も消す）。

### 版を 26.09.25 に更新（2026-09-25）
- Python 連携（フォルマント・音素セグメンテーション）、アンカー自動生成、OpenGL 3.3 化までを含めて
  `v26.09.25` としてタグを打ち、リリースした。

### 音声解析の導入動線: インストールスクリプト・環境チェック・CI（2026-09-25）
リリース物だけで全機能を使えるようにするための整備。方針（ユーザーと合意）: 日本語のみ、macOS は対象外、
環境は配布物の中（`./.env`）、conda 系ツールはユーザーが入れる（同梱・自動ダウンロードはしない）。
- **環境定義** `python/environment.yml`: チャンネルは `conda-forge` + `nodefaults`（Anaconda の defaults は
  商用利用に条件付きの利用規約があるため、利用者の conda 設定に関係なく使わない）。python 3.13、MFA 3.4.2、
  pip で parselmouth 0.4.7・sudachipy 0.6.11・sudachidict-core 20260428（版の相性はファイル内のコメント）。
- **インストールスクリプト**: Windows は `install-win.bat`（ダブルクリック用。実体は `python/install-env.ps1`、
  BOM 付き UTF-8。PowerShell 5.1 は BOM 無し UTF-8 を Shift_JIS として読むため）、Linux は `install.sh`。
  手順: micromamba → mamba → conda の順に PATH と `MAMBA_EXE`/`CONDA_EXE` から探す（無ければ公式の入れ方を
  案内して終了）→ `env create -p ./.env -f python/environment.yml` → MFA の日本語モデル取得 → 構築に使った
  定義のハッシュを `.env/morphaligner-env.json` に記録 → 環境チェック。2回目以降は定義が同じなら作り直さず、
  違えば確認のうえ作り直す。`-Yes`（Linux は `-y`）で非対話。`MORPHALIGNER_NO_PAUSE` で .bat の pause を省く。
  必要容量は約 5 GB（環境 2.6 GB + パッケージのキャッシュ 1.4 GB + モデル 0.1 GB。この Windows 機で実測）。
  `.gitattributes` で .bat/.ps1 は CRLF、.sh は LF に固定。
- **speech_tools.py の追加コマンド**: `check`（JSON。parselmouth で合成音のフォルマント推定、`mfa version`、
  MFA の設定での sudachi 辞書の読み込み、モデルの有無、定義のハッシュの照合、ASCII 以外を含むパスの警告）。
  CLI の `--check` / `--check-marker` / `--write-marker` / `--download-models` はスクリプトと CI 用。
  mfa の起動はどれも環境の PATH（`conda_env`）で行うので、どの conda 系ツールで作った環境でも同じに動く。
- **アプリ側**: 起動時に `ensure_speech_env` が `run_check` をバックグラウンドで実行（温まった状態で約 5 秒）。
  結果が出るまでフォルマントの自動推定は走らせない。使えなければ「音声解析」欄に「未セットアップ」
  （ホバーで理由）、実行すべきスクリプト名、「再確認」ボタンを出し、音素アライメントのボタンを無効にする。
  警告（パスの文字・古い環境）はログに出すだけ。
- **README.md**（新規）とライセンス: tcmorph（Apache-2.0、NOTICE + LICENSE）と Eigen（MPL-2.0、ソースの入手先つき）
  の条文を `licenses/` に追加し、ライセンス表示タブと配布物の検査に加えた（従来は漏れていた）。
  parselmouth（GPL-3.0）などは配布物に含めないので README での案内にとどめる。
- **CI**: `build.yml`（再利用。ビルド・配布物の作成と検査。`with_tests` で結合テストも作ってアーティファクトに）
  を `release.yml`（タグ push）と `ci.yml`（push・PR・週1回・手動）から呼ぶ。`ci.yml` の `speech-tools` ジョブは
  各 OS で micromamba をバイナリで取得（公式の手動インストール。自動インストールスクリプトは対話式のため）→
  インストールスクリプトで環境構築 → 結合テスト（C++ から子プロセスで環境チェックとフォルマント推定。
  ASCII 以外を含むファイル名で UTF-8 のパスが届くことも見る）。Linux の `posix_spawn` 経路はこれで初めて
  実際に走る。MFA のモデルは actions/cache でキャッシュ。リリースはこの結果を待たない。
- 検証（この Windows 機）: 配布物と同じレイアウトの一時フォルダでインストールスクリプトを非対話で実行し、
  環境作成・モデル確認・チェックまで成功、2回目は作り直さない、conda 系ツールが無いと案内して終了コード 1、
  作った環境で実際の音素アライメント（hai1.wav「はい」）が成功することを確認。アプリは環境あり/なしで起動し、
  「使えます」のログ/「未セットアップ」の表示を確認。結合テストはこの機で成功（F1 = 767 Hz、合成音の
  700 Hz 付近）。
- CI の初回（run 36074379562）: build（linux 3分31秒 / windows 8分18秒）と speech-tools（linux 1分42秒 /
  windows 2分3秒）がすべて成功。ログで、micromamba による環境構築（linux 282 / windows 205 パッケージ）、
  MFA のモデル取得、環境チェック「使えます」、結合テスト（F1 = 767 Hz）まで通ったことを確認。Linux の
  `posix_spawn` 経路もこれで動作確認できた。

### アクションの版上げと v26.09.25.a（2026-09-25）
- Node.js 20 の廃止予告の警告に対応し、`actions/checkout@v7`・`actions/cache@v6`・`actions/upload-artifact@v7`・
  `actions/download-artifact@v8` に上げた（各メジャー版の互換性のない変更は、ID 指定のダウンロードの展開先と
  ハッシュ不一致の扱いなどで、名前指定・GitHub ホストのランナーの本プロジェクトには影響しない）。
  `ilammy/msvc-dev-cmd` は最新（v1.13.0）でも Node 20 のままなので、その警告は残る。
- 音声解析の導入動線を入れた版を `v26.09.25.a` としてリリース。CMake の `project(VERSION)` に文字を書けない
  ため `APP_VERSION_SUFFIX` を追加し、build.yml のタグ判定も「VERSION + 接尾辞」と比べるようにした。
- `ubuntu-latest` は 2026-10-19 から Ubuntu 26 に切り替わる（CI の注記）。apt のパッケージ名が変われば Linux の
  ビルドが落ちるので、切り替わり後の CI を見ること。

### リファクタリング第1段階: コアのライブラリ化と単体テスト（2026-09-25、issue #1）
設計上の問題点を洗い出して issue #1 にまとめ、ブランチ `refactor/structure` で段階的に直す。第1段階は
「依存の向きの整理」で、振る舞いは変えていない。
- `Anchor` / `FreqAnchor` を `app.hpp` から `anchor.hpp` に移した。モーフィング・セッション・自動生成が
  アンカーの型のためだけに `app.hpp`（ImPlot・miniaudio を含む）を読み込んでいたのを解消。
- `smooth_formants` を描画コードの `speech_view.cpp` から `formant_smoothing.cpp` に移した。
- `generate_auto_anchors` は `Track` ではなく `AutoAnchorInput`（音素アライメント・移動平均・長さ）を受ける。
- `morphing.cpp` の `build_anchors` を `build_anchor_matrices` として `morphing.hpp` に公開（テスト用）。
- セッションの JSON 変換を `session_io.cpp`（`SessionFile` ⇔ 文字列）に分け、`session.cpp` はファイル操作・
  音声の解析・App への適用だけにした。tcmorph 形式の警告などは `SessionFile::notes` で返し、呼び出し側が
  ログに出す。読み込み失敗のログは「セッション読み込み失敗: <項目> が不正: ...」の形に揃えた
  （tcmorph 形式の失敗も「tcmorph 形式のアンカーが不正: ...」としてこの形に入る）。保存はバイナリモードで
  書くので、Windows でも改行が LF になる。
- CMake: 上記の GUI 非依存の処理を静的ライブラリ `morphaligner_core` にまとめ、本体と両テストがリンクする。
  ソースは glob をやめて明示的に列挙。
- `tests/core_test.cpp`（22 項目）: 周波数尺度、移動平均（窓・途切れ）、アンカー整形（範囲外・交差・周波数の
  並べ替え）、自動生成（境界・分割・音素数の不一致・ラベル違い）、セッション JSON（往復・旧形式・不正・
  tcmorph 形式）。build.yml が `with_tests` のときビルド直後に実行する。

### リファクタリング第2段階: `Side` の導入と GL テクスチャの RAII 化（2026-09-25、issue #1）
- `enum class Side { Base, Target }`・`kSides`・`side_index` を `anchor.hpp` に追加。`Anchor::time(Side)` /
  `FreqAnchor::freq(Side)` / `App::track(Side)` / `App::morph_channel(Side)` で参照し、`ui.cpp` と
  `anchors.cpp` の `bool is_base` と `is_base ? A : B` の分岐（18 か所）をなくした。`base_t` などの
  名前付きのメンバはそのまま（セッション・モーフィングはこちらで読む方が読みやすいため）。
- モーフィング用の解析チャンネルは `morph_base` / `morph_target`（と `_path`）から、`side_index` で引く
  配列 `morph_ch[2]` / `morph_ch_path[2]` にした。
- `GlTexture`（ムーブのみ、破棄・差し替えで `glDeleteTextures`）を追加し、`Track::tex` と
  `App::morph_tex_sp/ap` をこれにした。`Track::~Track`・`App::~App`・`delete_tex` と `apply_track` の
  手動解放はなくなった。`App` は main.cpp でウィンドウを閉じる前に破棄されるので、GL コンテキストが
  あるうちに解放される（起動→終了で終了コード 0 を確認）。
- 単体テストに `Side` による参照の2項目を追加（計 24 項目）。

### リファクタリング第3段階: App の分割・ジョブの統一・ui.cpp の分割（2026-09-25、issue #1）
振る舞いは変えない（例外時の後始末だけ新たに入れた）。
- **`App` の分割**（`app.hpp`）: 30 以上のメンバが同じ階層に並んでいたのを、`SpeechState`（環境・設定・
  書き起こし・表示の切替）、`MorphState`（率・解析チャンネル・結果・ジョブ・テクスチャ）、`ViewState`
  （ミニマップ・アンカーの強調・ログの開閉・フォント・対応線の端点・ライセンス表示の選択）、`Jobs` に分けた。
  メンバ名は `morph_rates` → `morph.rates` のように接頭辞を外した。`SpeechEnv` は `App` の外の enum に。
  `rebuild_morph_bt_textures` / `rebuild_morphed_texture` は `MorphState&` だけを受ける。
  `Jobs` は `App` の最後に置く（破棄は逆順なので、実行中のジョブの終了を待ってから他を破棄する）。
- **関数内の `static` の廃止**: 対応線の端点（`draw_right_panel`）→ `ViewState::edges[2]`、モーフィングの
  前回の警告（`poll_morph_job`）→ `MorphState::last_warnings`、ライセンス表示の選択と本文 →
  `ViewState::license_*`。既定のセッションパスは値の変わらないキャッシュなので `file_jobs.cpp` の関数に残した。
- **ジョブの統一**（`jobs.hpp`）: `ui_job`（1本）と `tool_jobs`（複数）の別々の実装を `JobQueue` にまとめた
  （`App::jobs.ui` は `try_launch` で1本に限り、`App::jobs.tools` は `launch`）。
  - ワーカーが投げた例外は「内部エラー（ワーカー）: ...」としてログに出し、`launch` に渡した `on_error` を
    メインスレッドで呼ぶ。フォルマント推定・音素アライメントは `on_error` で `formant_busy` / `align_busy` を
    下ろし、環境チェックは Unavailable にする（以前は例外が `main` まで上がってアプリが終了していた）。
  - 反映処理の例外も捕まえてログに出す。`poll` は完了したものを先に取り出してから反映する（反映処理が
    新しいジョブを `launch` しても、走査中のイテレータを壊さない）。
  - モーフィングは「実行中の再要求を畳む・世代で古い結果を捨てる」があるので `MorphState::job` のまま。
    `poll_morph_job` で `get()` の例外を捕まえて失敗として扱うようにした。
- **`ui.cpp` の分割**: 1,194 行を、画面（`ui.cpp` / `ui_align.cpp` / `ui_morph.cpp` / `ui_license.cpp` /
  `ui_common.cpp`）と、状態を操作するコード（`speech_controller.cpp` / `morph_controller.cpp` /
  `file_jobs.cpp`）に分けた。関数の本体は行範囲で機械的に移し、呼び出しだけを差し替えている。
  セッション保存/読み込みと WAV 保存のダイアログ処理は、ボタンの中から `file_jobs.cpp` の関数に移した。
- 経過秒数の `seconds_since` は `applog::seconds_since`（`log.hpp`）に移した。

### リファクタリング第4段階: 解析の一本化（2026-09-25、issue #1）
これまでは同じ音声を2回解析していた（アライメントタブの表示用に `analyze_file` が Harvest＋CheapTrick、
モーフィングタブを開いたときに `analyze_channel` が Harvest＋CheapTrick＋D4C）。読み込み時の1回にまとめた。
- `MorphChannel` と `analyze_channel`（と `to_mono`）を `morphing.*` から `analysis.*` に移した。フレーム周期は
  `kFramePeriodMs`（5 ms）として `analysis.hpp` に1つだけ置く。移した関数の本体は定数名以外変えていない
  （移動前後を突き合わせて確認）ので、モーフィングの結果は以前と同じ。
- `analyze_file` は `AnalyzedAudio`（`shared_ptr<const MorphChannel>` ＋ 要約の `Spectrogram`）を返す。
  `Spectrogram` は dB 値の配列（`values`）を持たない要約（fs・長さ・フレーム数・ビン数・dB の範囲）になった。
  dB の範囲は `sp` の最小/最大の係数から求める（以前と同じ値）。
- `Track::channel` に解析結果を持ち、表示用テクスチャもモーフィングタブと同じ `make_heatmap_texture`
  （sp から dB を計算して ERB 等間隔に並べ直す）で作る。`make_spectrogram_texture` は廃止。以前は float に
  丸めた dB から作っていたので、色の段階が境目でまれに1段ずれることがあるが、見た目は変わらない。
- モーフィングタブの `ensure_morph_channels` は再解析をやめ、`Track::channel` を取り込んでテクスチャを
  作り直すだけにした（`MorphState::ch_path` と「モーフィング用に解析中...」のログは無くなった）。
  タブを開いたときに待たされなくなった代わりに、音声の読み込みに D4C の分の時間が加わる。
- 単体テストに解析の6項目を追加（計 30 項目）: 合成音の WAV を一時ディレクトリに書いて `analyze_file` し、
  f0/sp/ap のフレーム数、要約との一致、dB の範囲、そのままモーフィングに使えること、開けないファイルの例外。

### リファクタリングの残り（2026-09-25、issue #1）
- **資材の探索**: `x` と `../x` の候補がフォント（`main.cpp`）・ライセンス（`ui_license.cpp`）・Python と
  スクリプト（`speech_tools.cpp`）で別々に書かれていたのを、`find_resource`（`resource_path.cpp`、コア）に
  まとめた。ライセンス表示のファイルも UTF-8 のパスとして開く（`u8path`）。
- **音素列の重複**: 無音を除いた音素の取り出し（`spoken_phones`）とログ用の連結（`join_labels`）を
  `speech_tools` に1つだけ置き、アンカー自動生成と音素アライメントのログの両方で使う。ログの音素列は
  `is_silence_label` で除くので、以前は残っていた `sp` や `<eps>` も出なくなる。
- **閾値**: 「同じ時刻」とみなす差は、自動生成（`auto_anchors.cpp`、1e-4 s）とモーフィング（`morphing.cpp`、
  1e-6 s）で役割が違うので値は変えず、互いの関係（自動生成の方が広いので、打ったアンカーがモーフィングで
  読み飛ばされない）をコメントに書いた。
- **入力範囲の定数化**: 移動平均の窓幅（5〜500 ms）・分割数（1〜10）・最大フォルマント（2000〜10000 Hz）を
  `SpeechState::kMaMsMin` などにした（ツールチップの文言もこの定数から作る）。
- **エラーの返し方**: コアの公開関数は `Result<T>`（値＋理由）か `Status` で失敗を返し、引数の `err` と
  例外はやめた（`result.hpp` に約束を書いた）。対象は `analyze_channel` / `analyze_file` /
  `run_formants` / `run_alignment` / `write_wav` / `parse_session_json`。警告なども返す
  `MorphOutput` / `AutoAnchorResult` / `SpeechEnvStatus` は、同じく `error` が空なら成功の独自の構造体のまま。
  GUI 側の `save_session`（bool）と `SessionLoadData::ok` は、自分でログに出すのでそのまま。
- **ログ**: 保持を新しい方から 5,000 行までにし（`std::deque`）、表示は `ImGuiListClipper` で見えている
  行だけを取り出す（以前は毎フレーム全行をコピーしていた）。時刻の変換は `localtime_s` / `localtime_r`
  （スレッド安全。MSVC の C4996 警告も消えた）。
- **セッションの版**: 読み込み時に `version` を見る。無ければ 1、整数でなければ失敗、このアプリより新しい
  版なら「新しい版のアプリで保存されたセッションです」として読まない（一部だけ読んで保存し直すと情報が
  消えるため）。tcmorph 形式は対象外（`ParseAnchorSet` が見る）。
- **CMake**: `CMAKE_CXX_FLAGS` の丸ごと上書き・`add_definitions(/utf-8)`・`LIBRARY_OUTPUT_PATH` /
  `EXECUTABLE_OUTPUT_PATH` をやめ、`CMAKE_POSITION_INDEPENDENT_CODE`・`add_compile_options`（C/C++ に限る。
  rc.exe には渡さない）・`CMAKE_*_OUTPUT_DIRECTORY` にした。出力先（`bin/`・`lib/`、VS は `Release/` 付き）は
  変わらない。ビルド種別を指定しない構成（CMakePresets の vcpkg プリセット）では従来どおり `-O2` を付ける。
- 英語のまま残っていたコメント（`app.cpp`・`main.cpp`）を日本語にした。
- 単体テストを4項目追加（計 34 項目）: セッションの版の検査3項目、解析の失敗が理由つきで返ること。

### Windows のタスクバーのアイコンと v26.09.25b（2026-09-25）
- 症状: タイトルバー（ウィンドウの左端）にはアイコンが出るのに、タスクバーは Windows の既定のアイコンだった。
- 原因: GLFW はウィンドウクラスを登録するとき、実行ファイルから **`GLFW_ICON` という名前**のアイコン
  リソースを探し、無ければ `IDI_APPLICATION`（既定のアイコン）をクラスのアイコンにする
  （glfw の `win32_window.c`）。本アプリのリソースは番号 `101` だったので既定のアイコンになっていた。
  タイトルバーは `glfwSetWindowIcon`（`WM_SETICON`）でウィンドウごとに設定したものが出るが、
  タスクバーはクラスのアイコンを見る。
- 修正: `app_icon.rc.in` のリソース名を `GLFW_ICON` にした（番号付きの方は消した。名前付きのリソースは
  番号付きより前に並ぶので、エクスプローラーの代表アイコンもこれになる）。
- 確認: 起動したウィンドウのクラスのアイコン（`GetClassLongPtr(GCLP_HICON)`）が、修正前は
  `LoadIcon(NULL, IDI_APPLICATION)` と同じハンドル、修正後は別のもの（埋め込みのアイコン）になった。
  実行ファイルの代表アイコン（`ExtractAssociatedIcon`）も本アプリの意匠のまま。タスクバーの見た目は
  ユーザーが確認。
- 版を `v26.09.25b` とした（`APP_VERSION_SUFFIX "b"`）。リファクタリング（PR #2）とこの修正、下の2節を含む。
- 版の書式を `v{yy.mm.dd}.{a-z}`（例 `v26.09.25.a`）から `v{yy.mm.dd}{a-z}`（例 `v26.09.25b`）に変えた
  （接尾辞のピリオドをなくした）。build.yml のタグ判定は「VERSION + 接尾辞」の連結なので変更不要。

### Windows で日本語を含むパスの音声・セッションが開けない不具合の修正（2026-09-25）
- 原因: アプリはパスを UTF-8 で持つ（tinyfd のダイアログは Windows でも UTF-8 を返す。`tinyfd_winUtf8 = 1`）。
  ところが miniaudio は Windows で `char*` のパスを `fopen_s`（ANSI のコードページ。日本語の Windows なら
  Shift_JIS）で開くため、ASCII 以外を含むパスは別の名前として扱われていた。読み込みは失敗し、WAV の
  書き出しは化けた名前（例 `繝・せ繝...wav`）のファイルを作っていた。セッションの `std::ifstream` /
  `std::ofstream` も `std::string` のパスで開いていたので同じ。
- 修正:
  - `third-party/miniaudio_cpp/src/audio.cpp`（自前のラッパー）: Windows では UTF-8 を
    `std::filesystem::u8path(...).wstring()` で UTF-16 にし、`ma_decoder_init_file_w` /
    `ma_encoder_init_file_w` / `ma_sound_init_from_file_w` で開く。`play_oneshot` が使っていた
    `ma_engine_play_sound` にはワイド文字版が無いので、`ma_sound` を自前で持って鳴らし、鳴り終わった
    ものは次の `play_oneshot` で解放する（エンジンの破棄時にも解放）。
  - `session.cpp`: ファイルを `std::filesystem::u8path(path)` で開く。
- 単体テスト: 日本語を含む名前で WAV を書き出したときにその名前のファイルができること、その名前で
  置いたファイルを読めることを別々に確かめる（同じ関数で書いて読むだけだと、化けた名前どうしで往復が
  通ってしまい、不具合を見逃す。最初はそれで通ってしまった）。
- Python ツールへ渡すパスは以前から JSON（UTF-8）経由なので影響はなかった。

### コマンドライン引数（2026-09-25）
開発を楽にするため、起動時に音声・セッションを読み込めるようにした（使い方は README の「コマンドライン引数」）。
※ 2026-11-16 にサブコマンド形式へ変えた（下の「コマンドライン: サブコマンド gui / batch」）。この節のオプションは
今は `gui` サブコマンドのもので、サブコマンドを省いた `morphingAlignerCpp --base ...` は誤りになる。
- オプション: `--base <音声>` `--target <音声>` `--session <JSON>` `--transcript <文>` `--align`
  `--version` `-h` / `--help`。値は `--base a.wav` と `--base=a.wav` の両方。オプション名の無い引数
  （ファイルを exe にドラッグしたとき）は受け付けない（ユーザーの判断で見送り）。
- `launch_options.cpp`（コア）: `parse_launch_options` が `Result<LaunchOptions>` を返す。知らない引数・
  値の無いオプション・空のパス・重複・音声の無い `--align`・書き起こしの無い `--align`（`--session` が
  あれば中の書き起こしを使うので通す）は誤り。`--help` / `--version` はほかの誤りより優先。
  `make_paths_absolute` で相対パスを起動時のカレントディレクトリ基準の絶対パスにする（セッションに
  保存するパスのため）。Windows の `argv` は ANSI なので、`utf8_arguments` が `GetCommandLineW` ＋
  `CommandLineToArgvW` から UTF-8 で取り直す。
- `main.cpp`: 引数の誤りと `--help` / `--version` は、GLFW を初期化する前に表示して終わる（誤りは
  終了コード 2）。Windows ではコンソールを UTF-8 にしてから出す（`SetConsoleOutputCP`）。
- `file_jobs.cpp` の `apply_launch_options`: 読み込みを `App::jobs.ui` のジョブ1本で行う（セッション →
  音声の順に解析し、反映は音声 → セッションの順。tcmorph 形式のアンカーは読み込んだ音声に乗せるため）。
  音声のパスを含むセッションと `--base` / `--target` を同時に指定したら、どちらを使うか決められないので
  何も読み込まずにログに出す。`--transcript` はセッションの書き起こしの後に上書きする。
- `--align`: `SpeechState::align_on_ready` で予約し、`ensure_pending_alignment`（毎フレーム）が起動時の
  読み込み（`jobs.ui`）と音声解析の環境の確認が済むのを待って `launch_alignment` を呼ぶ。環境が使えない・
  音声が無い・書き起こしが無いときは理由をログに出して予約を消す。
- CI（build.yml）: 配布物の実行ファイルを `--version` で起動し、`morphingAligner v...` が出ること、タグから
  起動されたときは表示される版がタグと一致することを見る（画面の無いランナーでも動く。起動に要る
  ライブラリの取りこぼしも分かる）。
- 実機で確認: 相対パス＋日本語の書き起こし＋`--align` で、両音声の読み込み → 環境の確認 → フォルマント
  推定 → 音素アライメント（h a ɾʲ i g a n e）まで自動で進む。セッション＋`--transcript` で書き起こしが
  上書きされる。セッション（音声のパス入り）＋`--base` は中止のログが出る。
- 単体テストに 16 項目を追加（計 50 項目）: 引数の解釈 14 項目、日本語のパスの読み書き 2 項目。

### 連続書き出し（2026-09-27、`batch_export.cpp`）
モーフィング率を等間隔に変えながら WAV を並べて書き出す（実験用の刺激の連続体を作るため）。
モーフィングタブの出力行の「連続書き出し...」でモーダルのダイアログを開く。
- **掃引は全軸連動のみ**。率を 0（Base）→ 1（Target）に等分し、5 軸すべて同じ値で合成する。
  軸ごとに別々に掃引する案（1軸ずつ・直積）は設計の段階で見送った（直積は 10% 刻み 5 軸で
  11⁵ = 161,051 本になり実用にならない。必要になったら「掃引する軸」の表を足して拡張できる形に
  してある）。
  ※ 同日、選んだ軸だけを連動させる形に拡張した（下の「連続書き出し: 選んだ軸の連動」）。全軸を選べば
  この節の動作と同じ。
- **刻み幅ではなく本数で指定**する。実験用の刺激は「7 点連続体」のように本数で決まることが多く、
  刻み幅だと端点（率 1）が落ちるかどうかが割り切れ方で変わるため。率は毎回 `i / (count-1)` で
  求めるので、両端はちょうど 0 と 1 になる。
- **本数の上限は 101**。ファイル名に百分率を3桁（`_r050.wav`）で入れており、これを超えると刻みが
  1% を割って同じ名前のファイルが2本できてしまう。ゼロ詰めにするのは、ファイル一覧で `r010` が
  `r100` より先に並ぶようにするため。
- **設定の JSON**（`<接頭辞>_batch.json`、既定で ON）: 各ファイルの率に加えて base/target のパス・
  書き起こし・アンカーを残す。中身はセッション形式に `batch` の項目を足しただけなので、
  そのまま「セッション読み込み」で開ける（`session_to_json` の結果を parse して足している）。
- **ジョブは `App::jobs.ui`** で走らせる。これだけでタブの切り替えとファイル操作が止まるので、
  書き出し中に音声が差し替わって `ensure_morph_channels` がチャンネルを入れ替える心配がない。
  `JobQueue` は進捗も中止も持たないため、その2つだけを `BatchExportProgress`（`atomic`）で
  ワーカーと共有する。率のスライダーと「生成して再生」「再生」は実行中だけ無効にする
  （動かすと対話的な再合成が始まり、CPU を取り合うため）。
- **1本ずつ書いて捨てる**。`MorphOutput` は wave だけでなく morphed の f0/sp/ap も抱えているので、
  全本ぶん溜めると簡単に GB 級になる。
- **失敗したら即中断**。アンカーの不備による失敗は `build_anchor_matrices` が率に依存しない以上
  全点で同じように起きるので、1本目が通れば残りも通る。警告も全本で同じ内容なので1本目のものだけ出す。
- ダイアログは本数・出力先・接頭辞・JSON の4項目と、書き出すファイル名の実例・所要時間の見積もり
  （直前の対話的な生成の実測 `MorphState::last_ms` から）・上書きになる既存ファイル数を出す。
  既存ファイル数はディスクを見るので、毎フレームではなく設定が変わったときだけ数え直す
  （`MorphState::batch_existing`、-1 = 未計算）。
- 実データで確認: hai1（0.450 s）/ hai2（0.657 s）＋アンカー3本で 11 本を 0.9 秒（約 35 ms/本）で
  書き出し、長さが r000 = base から r100 = target まで単調に変わること、残した JSON が
  `parse_session_json` で読めることを確認。GUI はユーザーが動作確認。
- 単体テストに 18 項目を追加（計 68 項目）: 率の等分、ファイル名の桁と丸め、上限の本数でも名前が
  重複しないこと、設定の検査4項目、実際の書き出しと JSON、上書きの数え上げ、中止。

### 連続書き出し: 選んだ軸の連動（2026-09-27）
連続書き出しで、掃引する軸を選べるようにした。チェックした軸はすべて同じ値で 0 → 1 に動き（連動）、
外した軸は固定値のまま。全軸をチェックすれば従来の全軸一括の掃引になる（既定）。
「1軸ずつ」「直積」は引き続き入れていない。
- **ダイアログ**: 「変化させる軸」の表（軸ごとのチェックと、外した軸の固定値のスライダー）と「すべて選択」
  ボタン（全軸が選ばれているときは無効）。見出しは当初「掃引する軸」だったが、分かりづらいとのことで
  UI の文言からは「掃引」をなくした（コード中の `sweep` などの名前はそのまま）。固定値は
  `double` のまま編集する（`SliderScalar`。JSON にそのまま残るので float の丸めを持ち込まない）。
  固定値の初期値は**初めて開いたときのスライダーの率**で、以後はダイアログで変えた値を保つ
  （`MorphState::batch_initialized`。開き直すたびにスライダーの値へ戻すと、設定した固定値が消えるため）。
  「固定値に今のスライダーの率を使う」ボタンで取り直せる。
- **ダイアログの大きさ**: メインウィンドウの 8 割を毎フレーム指定する（`ImGuiCond_Always`。ウィンドウの
  大きさを変えても追従し、ダイアログ自体は動かせない・大きさを変えられない）。中身は見出しと入力欄の2列の
  表で、入力欄（出力先・接頭辞・固定値のスライダー）は横幅いっぱいに伸びる。項目どうしの間は、高さ
  `kFormRowGap`（8 px）の空の行を挟んで空ける（セルの余白を広げると、軸の表の中の行間まで開くため）。設定欄は伸縮する子領域に入れて
  はみ出したらスクロールし、結果の見込み（3行ぶん確保）と操作の2行（実行中は進捗バーと「中止」、それ以外は
  右寄せの「実行」「閉じる」）は下端に固定する。行数を実行中かどうかで変えないのは、切り替わった瞬間に
  設定欄の高さが跳ねないようにするため。
- **ファイル名**: 全軸なら従来どおり `<接頭辞>_r050.wav`。軸を選んだときは `<接頭辞>_fo+sl_r050.wav`
  のように軸の名前を入れる（JSON も `<接頭辞>_fo+sl_batch.json`）。同じフォルダ・同じ接頭辞で別の軸を
  掃引しても上書きし合わないようにするため。
- **JSON**: `batch` に `sweep`（掃引した軸の名前）と `fixed`（掃引しなかった軸の率）を足し、各ファイルには
  掃引の値 `rate` に加えて全軸の率 `rates` を残す。
- 軸を添字で回すため、`morphing.hpp` に `kMorphAxes`（短い名前と `MorphRates` のメンバへのポインタ）を
  追加した。
- 検証（実データ、hai1 / hai2 ＋アンカー3本、ほかの軸は 0 に固定）: fo だけを掃引すると長さは base の
  0.450 s のまま F0 だけが上がり、tx だけを掃引すると長さが 0.450 → 0.655 s に伸びる。tx だけのとき、
  書き出した音を Harvest で解析し直すと平均 F0 も上がって見えたが、エンジンの出力の F0（`morphed.f0`）
  は 104〜112 Hz で base 並みのままだった（再解析での有声区間の拾い方の違いによる見かけ）。
- 単体テストに 7 項目を追加（計 75 項目）: 軸の名前入りのファイル名、掃引する軸の連動と固定値、全軸なら
  一括と同じ、軸を選ばない・固定値が範囲外なら失敗（掃引する軸の固定値は問わない）、選んだ軸だけの
  書き出しと JSON の中身。

### 版を 26.11.16 に更新（2026-11-16）
- コマンドラインのサブコマンド gui / batch と、batch --auto-anchors（上の2節）を入れた版を `v26.11.16` として
  リリース。新しい日付の版なので接尾辞は空に戻した。サブコマンドを省いた起動（`morphingAlignerCpp --base ...`）は
  誤りになったので、リリースノートで知らせる。

### 不具合修正: 書き出しの JSON に auto_anchors を足すときの解放済みメモリの読み出し（2026-11-16、`batch_export.cpp`）
v26.11.16 のコミットで CI（ci #20）の単体テストが落ちた（Linux はセグメンテーション違反、Windows は
`batch --auto-anchors` で書き出すテスト2項目が失敗）。手元の通常のビルドと Release ビルドでは再現しなかったが、
AddressSanitizer で `stack-use-after-scope` として検出できた。
- 原因: `run_batch_export` で `manifest_extra` を足す箇所が `for (auto& [k, v] : json::parse(...).items())` だった。
  範囲 for 文が延命するのは `items()` の戻り値（元の JSON への参照を持つだけ）で、`parse` の一時オブジェクトは
  ループの前に破棄される。`--auto-anchors` で書き出すときだけ通る経路なので、実際のコマンドでも起こりうる
  （ユーザーとの一致の確認は `--session` で書き出したもので、この経路を通っていなかった）。
- 修正: `parse` の結果を変数に取ってから回す。ASan と UBSan を有効にしたビルドで 134 項目が警告なしで通ることを確認。
- リリース（`release.yml`）は `build.yml` を `with_tests` なしで呼んでいたため、単体テストを実行していなかった。
  リリースのビルドが成功しても、テストが通ったことにはならなかった（下の「CI: Sanitizer とリリースでのテスト」で対処）。

### CI: Sanitizer とリリースでのテスト（2026-11-16、`ci.yml`・`release.yml`）
上の不具合の再発防止。抜けは「普通のビルドでは見つかるかが運次第だった」と「CI が落ちてもリリースが止まらなかった」の2つ。
- **`ci.yml` に `sanitize` ジョブ**: Linux で AddressSanitizer と UndefinedBehaviorSanitizer を有効にし
  （`-fno-sanitize-recover=undefined` で未定義動作もその場で失敗にする）、`core_test` だけをビルドして実行する。
  依存ライブラリは計装しないので、vcpkg のキャッシュは build.yml の linux-x64 と共有する。リーク検出も有効
  （手元で 134 項目がリークなしで通ることを確認）。MSVC は UBSan に対応しないので Linux だけ。
- **`release.yml` で単体テストを実行**: `build.yml` を `with_tests: true` で呼ぶ。テストが落ちたらリリースを作らない。
  `ci.yml` の結果（音声解析の環境構築）は従来どおり待たない。
- ThreadSanitizer は見送った（ユーザーと相談）。ASan と同時に有効にできずビルドが1本増えるうえ、スレッドの処理が
  多い GUI のジョブは `core_test` で通らないため、今は見張れる範囲が `batch` の2か所だけ。「次にやること」に入れた。
- リリースの手順も改める: `main` を push して ci（sanitize を含む）が通ったのを確かめてから、タグを push する。

### 版を 26.11.16a に更新（2026-11-16）
- 上の不具合修正と CI の変更を入れた版を `v26.11.16a` としてリリース（同日の出し直しなので接尾辞 `"a"`）。


### batch: tcmorph の anchors.json と manifest.json からセッションを作る（2026-11-17、`tcmorph_manifest.cpp`）
※ 2026-11-17、`batch` は `auto-anchors`・`convert`・`export` に分けてなくした（下の「コマンドライン: batch を auto-anchors / convert / export に分ける」）。
tcmorph の `mat2json.py` が書き出した `anchors.json` と `manifest.json` を組み合わせて、セッションの JSON にできる
ようにした（ユーザーの依頼）。使い方は `batch --session for-cpp/anchors.json --save-session out.json`。
- tcmorph のアンカー JSON を `--base` / `--target` なしで渡すと、同じフォルダの `manifest.json` から音声を決める。
  `objects[0]` を base、`objects[1]` を target として、`fileFullPath` と `fileName` をつないだパスを使う。
  相対パスは `manifest.json` のフォルダが基準。`--base` / `--target` があればそちらを使い、`manifest.json` は読まない。
- `manifest.json` が無いとき、音声が見つからないとき、音声の標本化周波数が manifest の `sampling_frequency` と
  違うときは、エラーで止める（ユーザーの指示）。音声が見つからないのは、別のマシンで作った manifest などで、
  エラーでは `--base` / `--target` での指定を案内する。標本化周波数が違えば音声を取り違えているおそれがあるので、
  `read_sample_rate` で音声をデコードして確かめる。素材名は照合しない（manifest の名前は `reference` / `target` で、
  WAV のファイル名と対応しないため）。
- `--save-session` を `--auto-anchors` なしでも使えるようにした。このときは、読んだアンカーと音声をそのまま保存する。
  保存するだけなら WORLD の解析はしない。`--count` / `--out` も付ければ、保存してから書き出す。
- 保存するセッションと書き出しの JSON の最上位には、`tcmorph` という項目を足す。中身は manifest の `objects` と
  `version` 以外の項目（`source`・`layout`・`suggested_alpha`・`vtl_ratio` など）と、`anchors.json` / `manifest.json` の
  パス、素材名。セッションを読むときは知らない項目として読み飛ばされる。manifest の WORLD パラメータ（npy）と
  モーフィング率は使わず、音声はこのアプリで解析し直す。
- ユーザーの指示で、ひとまず `batch` だけに入れ、GUI は変えていない。GUI で `anchors.json` を開くと、今までどおり
  読み込み済みの音声にアンカーだけを乗せる。
- 検証（実データ）: `.eval/handmade_anchor/07-29_harigane/fhi-mya/_data/for-cpp` から、音声 2 本と時間アンカー 24 個の
  セッションを作れた。別のマシンのパスを指す `.tmp/manifest.json` は「音声が見つかりません」で止まる。
- 単体テスト（計 143 項目）: manifest なし・変換して保存（音声のパス・アンカー・`tcmorph` の記録）・保存先の既存・
  manifest の音声で書き出し・標本化周波数の食い違い・音声なし・`--base` / `--target` の優先、引数の解釈。

### OT 由来の周波数アンカー（試作、2026-09-27、`ot_anchors.cpp`）
※ 2026-12-22 に削除した（下の「OT 由来の周波数アンカーを削除」）。この節は履歴として残している。
モーフィングに最適輸送の考え方を使えないか、という検討の最初の試作。エンジン（tcmorph）には手を
入れず、**OT から周波数アンカーを作って今の `morphing_channels` に渡す**形にした。
- **考え方**: 1次元では、最適輸送の写像は累積分布の合成 T = F_target⁻¹ ∘ F_base（単調な並べ替え）に
  なり、凸な輸送コストなら何を選んでも同じ。つまり「包絡の形から決まる単調な周波数ワープ」で、
  tcmorph の周波数アンカー（区分線形で単調なワープ）と同じ枠に収まる。結果を左右するのは質量の定義。
- **やること**: 既存の時間アンカーの時刻ごとに、base/target の包絡（前後 10 ms をパワーで平均）の
  パワーを γ 乗で圧縮して Hz 軸上の密度とし、指定範囲の累積質量（台形則）の分位点
  q_j = j/(本数+1) に当たる周波数どうしを周波数アンカーにする。時間アンカーはそのまま、既存の
  周波数アンカーは置き換える（あれば確認のモーダル）。分位点は両側とも昇順なので単調性は保たれる。
  その音声で最も大きいフレームより 40 dB 以上小さい時刻（無音に近い）には打たない。
- **UI**: 左パネルの「アンカー: n」の下の折りたたみ「OT 周波数アンカー（試作）」。本数（1〜20、既定 9）・
  圧縮 γ（0.05〜1、既定 0.3）・周波数範囲の下限/上限（既定 300〜5500 Hz）と、実行ボタン。Python は使わない
  ので、音声解析の環境が無くても使える（base/target を読み込み、時間アンカーが1本以上あれば押せる）。
- **検証**（実データ）: フォルマント由来の周波数アンカーが入った `harigane_session.json`（女性→男性、
  24 本・92 点）を基準に、既存アンカーの base 側の周波数を OT の写像（OT の点を区分線形でつないだもの）に
  通して target 側を予測し、実際の target 側とのずれ |log2| を平均した。

  | 設定 | 平均ずれ [oct] |
  |---|---|
  | 写像なし（target = base） | 0.298 |
  | γ=1.0（パワーそのまま） | 0.88 前後（下限によらず） |
  | γ=0.5、下限 100 / 300 Hz | 0.487 / 0.338 |
  | γ=0.3、下限 100 / 300 Hz | 0.313 / **0.253** |
  | γ=0.15、下限 100 / 300 Hz | 0.268 / 0.256 |

  - γ=1 では分位点が 1 kHz 未満に固まり（強い F1 付近で対応がほぼ決まる）、大きく悪化する。
  - 下限はどの γ でも 300 Hz の方が良かった。100 Hz だと F0 の帯域（この組は F0 平均 253 / 139 Hz）が
    質量に入り、低い分位点が半オクターブほど引きずられる。そこで既定の下限を 300 Hz にした。
  - **最良でも「写像なし」から 15% しか縮まない**。質量で対応を決めるので、フォルマントの強さの比が
    違うと山の対応がずれる、という事前の懸念がそのまま出た。OT 単独ではフォルマントの対応の代わりに
    ならない。組が1つ（と「はい」の1組）だけなので、傾向の確認にとどまる。
- **次に試すなら**: フォルマントのアンカーで周波数軸を帯に区切り、帯の中だけで OT をかける（山どうしの
  対応はアンカーで保証し、その間の形だけを OT で補う）。
  ※ 同日に実装した（下の「OT 由来の周波数アンカー: 帯ごと」）。この節の方式は「全帯域」として残してある。
- 単体テストに 9 項目を追加（計 84 項目）: 一定の包絡で等分点になる、圧縮で弱い帯域の重みが増す、山の
  移動が分位点の対応になる、質量 0、時間アンカーを保って周波数アンカーを昇順に作り直す、高域寄りの側で
  分位点が高くなる、無音に近い時刻は打たない、入力の誤り2項目。

### OT 由来の周波数アンカー: 帯ごと（試作、2026-09-27、ブランチ `experiment/morph-quality`）
※ 2026-12-22 に削除した（下の「OT 由来の周波数アンカーを削除」）。この節は履歴として残している。
全帯域の OT はフォルマントの対応をほとんど再現できなかったので、既存の周波数アンカーを帯の端にする
方式を足した。OT の試作一式はブランチに分けてある（当初 `feature/ot-anchors`、下の「包絡の凹凸を戻す」を足したときに `experiment/morph-quality` へ改名。`main` には入れていない）。
- **やること**（`OtMode::Bands`）: 時間アンカーごとに、範囲の内側にある既存の周波数アンカーを base_f の
  順に並べ、[下限, f1] [f1, f2] … [fn, 上限] の帯に区切る（target 側も同じアンカーの target_f で区切る）。
  対応する帯どうしで、帯の中の質量を「帯の本数」+1 等分する分位点を対応させ、周波数アンカーとして**足す**。
  既存の周波数アンカーは元の値のまま残る（山どうしの対応はそのまま）。周波数アンカーが無い時刻は範囲
  全体を1帯として扱う。既存のアンカーが交差している（base の順と target の順が食い違う）時刻は帯が
  対応しないのでかけない。幅が 50 Hz 未満の帯には足さない（端のすぐ脇に点が増えて急なワープになるため）。
- **かけ直し**: 直前の結果から変えずにもう一度かけると、**かける前のアンカーから作り直す**（`App::ot` の
  `before` / `after`）。そうしないと、帯ごとでは前回足した点が次の回の帯の端になり、点が増え続ける。
  圧縮などを変えて何度もかけ直す使い方を想定。アンカーを1つでも編集すれば、編集後のものが入力になる。
  左パネルに「前回 OT をかける前のアンカーから作り直します」と出る。
- **UI**: 「OT 周波数アンカー（試作）」に「全帯域 / 帯ごと」の切り替えと「帯の本数」（1〜10、既定 2）を
  足した。帯ごとは既存を消さないので確認のモーダルは出ない（全帯域で既存を捨てるときだけ出す）。
- **検証**（`harigane_session.json`、フォルマント由来の周波数アンカー 92 点）: 帯ごとは既存のアンカーを
  そのまま残すので、全帯域と同じ測り方では誤差が必ず 0 になる。そこで**1点抜き**にした。アンカーを1つ抜き、
  残りから作った写像（(0,0)・アンカー・(fs/2,fs/2) を区分線形でつないだもの。tcmorph の周波数ワープと
  同じ形）で、抜いた点の target 側を当てる。

  | 写像の作り方 | 平均ずれ [oct] | 線形補間より良かった点 |
  |---|---|---|
  | 写像なし（target = base） | 0.298 | — |
  | 残りのアンカーの線形補間（今の tcmorph と同じ） | 0.151 | — |
  | 帯ごと 帯の本数 1 / 2 / 3（γ=0.3） | 0.145 / 0.137 / **0.133** | 54% / 51% / 55% |
  | 帯ごと 帯の本数 2、γ=0.15 / 0.5 / 1.0 | 0.140 / 0.148 / 0.161 | 52% / 58% / 49% |
  | 全帯域 本数 9（γ=0.3） | 0.254 | 33% |

  - 帯ごとは線形補間より平均で約 1 割小さい（0.151 → 0.133）。ただし点ごとに見ると良くなるのは半分強で、
    平均の改善は一部の大きく外れる点が減った分と見られる。全帯域は線形補間よりはっきり悪い。
  - γ=1 では帯ごとでも線形補間より悪くなる。
  - 組は1つだけなので、傾向の確認にとどまる。既定値（帯の本数 2、γ=0.3、300〜5500 Hz）は変えていない。
- 実データで、帯ごとのアンカー（既存 92 個の間に 220 個）でモーフィングが率 0 / 0.5 / 1 で警告なしに通る
  ことを確認。足した点どうしの間隔が狭い所では局所的に急なワープになる（例: base 2378→2469 Hz が
  target 1817→2066 Hz、傾き約 2.7）ので、聴いて確かめること。
- 単体テストに帯ごとの 5 項目を追加（計 89 項目）: 帯の間に足して全体が昇順、帯の中は対応する帯どうしの
  分位点で既存のアンカーはそのまま、アンカーが無ければ範囲全体が1帯、交差した時刻にはかけない、
  狭すぎる帯には足さない。`spectral_quantiles` は範囲・本数・圧縮を引数で受けるようにした。

### 包絡の凹凸を戻す（試作、2026-09-27、ブランチ `experiment/morph-quality`、`morphing.cpp`）
r = 0.5 付近でスペクトル包絡が平らになる（oversmoothing）ことへの対策の試作。モーフィングタブの
「包絡の凹凸を戻す（試作）」で切り替える（既定はオフ）。
※ 同日、下の「OT で補間」を足したときに、切り替えを「包絡の混ぜ方」の3択（平均 / 平均＋凹凸を戻す /
OT で補間）に変えた。`MorphPostOptions::restore_contrast` は `EnvelopeMix::AverageRestore` になった。
※ 2026-11-17、ユーザーの指示でこの選択肢を UI から外した（処理とテストは残してある。下の「「平均＋凹凸を戻す」を UI から外す」）。
- **原因**: tcmorph は、アンカーで揃えた base/target の包絡を dB で線形に平均する（`sg_mix = (1-sl)·ref +
  sl·tgt`）。山の位置や形がわずかでも違うと、平均で山が低く広くなる。`harigane_session.json` で、
  300〜5500 Hz の dB 包絡の DCT（k=2〜40）のエネルギーを「揃えた base/target のエネルギーを率で補間した値」と
  比べると、r = 0.25 / 0.5 / 0.75 で 0.85 / 0.81 / 0.86 だった（両端に近いほど減り方が小さい）。
  減り方は、アンカーの近くでも区間の中ほどでも同じだった。周波数のワープは時間アンカーの時刻だけで
  決まって間は線形補間なので、区間の中ほどで悪いと予想したが外れた。時間アンカーを増やしても、
  この劣化はあまり減らないと見られる。
- **やること**（`restore_envelope_contrast`）: sl = 0 / 1 で合成し直すと、混ぜる前の（同じ格子に揃えた）
  base/target の包絡がそのまま出る（ワープは tx / fx だけで決まり、sl は混ぜる重みにしか使われない）。
  フレームごとに、混ぜた包絡の凹凸を定数倍し、その強さを両端の凹凸を sl で線形に補間した値にする。
  音声合成の Global Variance 補償と同じ発想。調整するパラメータは無く、sl = 0 / 1 では何もしない。
  - **凹凸の強さ**（`envelope_contrast`）: 300〜5500 Hz の dB 包絡から両端を結ぶ直線（大まかな傾き）を引き、
    周期 300 Hz 以上の構造を DST-I で表したときの係数（範囲全体のゆるい膨らみである k = 1 は除く）の大きさ。
    DST の基底は範囲の両端で 0 なので、係数を変えても範囲の両端の値は変わらず、外とつながったままになる。
  - **範囲を絞った理由**: 最初は全帯域の DCT で1つの倍率を決めていたが、フォルマントの無い高域の平らになり
    方に引っぱられ、フォルマントの帯域を戻しすぎた（上の指標で目標の 1.06〜1.16 倍）。
  - 倍率は 1〜2 倍（弱めることはしない。凹凸がほとんど無いフレームを極端に強めない）。平坦なフレーム
    （tcmorph が欠落させたフレーム）は触らない。
  - **フレームのパワーの和は変えない**（範囲の外も含めて一律に掛け直す）。強めると山が持ち上がって音量が
    上がり、聴き比べの判断が音量に引きずられるため。範囲の外は形を変えない。
- **コスト**: 合成（tcmorph）を3回行うので、生成が約 2〜3 倍かかる（harigane: 約 30 → 60〜86 ms、fs 48 kHz）。
  リアルタイム更新が少し重くなる。
  （2026-12-22: 3回の合成を同時に走らせるようにした。「最適輸送（全帯域）を速くする」を参照）
- **連続書き出し**: 設定に従う。オンのときはファイル名に `_contrast` を入れ（例 `hai1-hai2_contrast_r050.wav`）、
  オン・オフを同じフォルダに書き出して聴き比べられるようにした。JSON の `batch` に `restore_contrast` を残す。
- **検証**（A = 上の DCT のエネルギーの指標、B = `envelope_contrast` で「補間した値」との比）:

  | 組 | r | A: 戻さない → 戻す | B: 戻さない → 戻す | 平均倍率 |
  |---|---|---|---|---|
  | harigane（女性→男性） | 0.25 / 0.5 / 0.75 | 0.85→0.94 / 0.81→0.93 / 0.86→0.98 | 0.94 / 0.92 / 0.93 → 1.00 | 1.08 / 1.11 / 1.08 |
  | hai1→hai2 | 0.25 / 0.5 / 0.75 | 0.83→0.93 / 0.79→0.91 / 0.85→0.95 | 0.93 / 0.92 / 0.94 → 1.00 | 1.10 / 1.17 / 1.14 |

  B は補正の目標そのものなので 1.00 になるのは定義どおり。独立な A でも近づき、行き過ぎていない
  （A はエネルギーの補間を基準にしているので、形の違いがある限り 1 より小さく出る）。聴感はユーザーが確認する。
- **弱点**: ずれそのものは直さない。山どうしがずれていると、平均でできた2つの低い山を両方とがらせる
  （二重のフォルマントがくっきりする）。そう聞こえたら、残ったずれを OT の変位補間で埋める案（DEVLOG の
  OT の節の続き）に進む。
- 単体テストに 8 項目を追加（計 97 項目）: 同じ包絡なら何もしない、ずれた山の平均で倍率 > 1、凹凸が補間した
  値になる、パワーの和と範囲の外・両端の形が変わらない、倍率の上限、率 0.5 のモーフィングで凹凸が戻る、
  sl = 0 なら元の音のまま、連続書き出しのファイル名の印。

### 包絡を OT で補間する（試作、2026-09-27、ブランチ `experiment/morph-quality`、`envelope_transport.cpp`）
平均の代わりに、揃えた base/target の包絡の間で質量を運んで補間する（1次元の最適輸送の変位補間）。
モーフィングタブの「包絡の混ぜ方」を「OT で補間」にし、右の短いスライダーで圧縮 γ（0.05〜1、既定 0.3）を変える。
- **UI**: 「包絡の凹凸を戻す（試作）」のチェックを、スライダー部の2行目の3択（平均（tcmorph のまま）/
  平均＋凹凸を戻す / OT で補間）に置き換えた（`EnvelopeMix`）。γ のスライダーは OT のときだけ有効で、
  つまみの扱いは率のスライダーと同じ（リアルタイム更新なら動かすたび、そうでなければ離したときに
  合成し直す。「離したら再生」も効く）。スライダー部の高さを1行ぶん増やした。
- **連続書き出し**: ファイル名の印は、凹凸を戻すとき `_contrast`、OT のとき `_ot030`（γ の百分率）。
  JSON の `batch` には `envelope_mix`（`average` / `average_restore` / `transport`）と `transport_gamma`。
- **やること**（`transport_envelopes`）: 案1と同じく sl = 0 / 1 で合成し直して、揃えた base/target の包絡を
  取り出す。フレームごとに、300〜5500 Hz を周波数アンカーの構造ごとの帯に区切り、base 側の帯と target 側の
  対応する帯の間で、γ 乗で圧縮したパワーを質量として分位関数を率で線形補間する（`transport_band`）。
  - **帯の端**: 周波数アンカーの構造が揃えた包絡のどこにあるかを、tcmorph と同じ計算で求める
    （アンカーの間隔を fx の率で幾何補間して積み上げた中間の軸の位置と、その折れ線の写像）。時間アンカーの
    時刻では両側で同じ位置だが、その間のフレームでは tcmorph が両側のワープを別々に線形補間するので、
    同じ構造でも base 側と target 側で位置がずれる。そのため**帯の端は側ごとに持つ**（補間後の帯はその間）。
    両隣の列にアンカーがあって本数が同じならその位置を線形補間し、違えば近い方、片方にしか無ければその列の
    ものを使う（フレームごとに帯が飛ばないように）。
  - 帯の端は構造の位置そのものではなく、**隣り合う構造の中間**に置く。最初は構造の位置（フォルマントの山の
    頂上）を端にしていたが、山が2つの帯に分かれ、端の値が平均と同じに固定されて、平均で下がった山の高さが
    そのまま残った。ただし中間に変えても結果はほとんど変わらなかった（下の検証）。
  - 帯の中の質量の合計は両側の値の幾何補間。帯の両端の値は、端に当たる base 側と target 側の値の幾何補間に
    合わせる（dB で直線の補正）。隣の帯とは同じ端を共有し、範囲の両端は平均と一致するので段差ができない。
  - 分位関数は両側の累積質量の折れ点で引く（両方とも間で線形なので補間が正確になる）。最初は等間隔に
    引いていたが、質量の小さい所で1歩が 90 bin ほどになって密度がならされ、帯の端で 1 dB の段差が出た。
  - 無音に近いフレーム（最大より 40 dB 小さい）、50 Hz より狭い帯、周波数アンカーが逆転していて帯を決め
    られないフレームは平均のまま。フレームのパワーの和は平均と同じにする。
  - 周波数軸の目盛りは tcmorph の中間の軸（bin b が b·fs/(2·nbin) Hz）に合わせた。
- **検証**（実データ、r = 0.5。凹凸 A は案1の節と同じ指標。「フレーム間の差」は隣り合うフレームの dB 包絡の
  差の RMS を平均したもの。基準は揃えた base/target そのもののフレーム間の差を補間した値）:

  | 組 | 混ぜ方 | 凹凸 A | フレーム間の差 [dB]（基準） |
  |---|---|---|---|
  | harigane | 平均 | 0.81 | 2.42（2.98） |
  | | 平均＋凹凸を戻す | 0.93 | 2.54 |
  | | OT γ=0.1 / 0.3 / 0.6 / 1.0 | 0.79 / 0.79 / 0.81 / 0.84 | 2.45 / 2.74 / 3.16 / 3.45 |
  | hai1→hai2 | 平均 | 0.79 | 2.05（2.62） |
  | | 平均＋凹凸を戻す | 0.91 | 2.19 |
  | | OT γ=0.1 / 0.3 / 0.6 / 1.0 | 0.79 / 0.77 / 0.77 / 0.80 | 2.06 / 2.43 / 3.02 / 3.46 |

  - **周波数方向の凹凸は、OT ではほとんど戻らない**（γ=0.3 では平均よりわずかに弱い）。1フレームずつ見ると、
    base と target の山が対応しているフレームでは狙いどおり中間の位置に1つの山ができる（例: base 843 Hz と
    target 702 Hz → 平均 820 Hz −12.8 dB、OT 773 Hz −11.6 dB）。一方、揃えた後でも山の数や高さがまったく
    違うフレームが多い（例: base は全体が −53 dB 前後、target は 351 Hz に −12 dB の山）。そういうフレームでは
    OT は質量を並べ替えて山を動かすので、平均より良くならない。平らになる原因のかなりの部分は「少しずれた
    同じ形」ではなく「違う形どうしの平均」らしい。
  - **時間方向**: 平均は、揃えた base/target そのもの（基準）よりフレーム間の変化が小さく、時間方向にも
    ならしすぎている。OT γ=0.3 はそれを基準に近づける（2.42 → 2.74、基準 2.98）。γ=1 は基準を超え、元に無い
    揺らぎを足している（hai の組では base・target のどちらよりも大きい）。そこで既定は γ=0.3 とした。
  - 生成の時間は案1と同程度（合成3回。harigane で約 55 ms、平均だけなら約 27 ms）。
  - 聴感はユーザーが確認する。
- 単体テストに 9 項目を追加（計 106 項目）: ずれた山が中間の位置に同じ高さ・幅の1つの山になる、帯の外は
  そのままで端に段差ができない、率 0 で base に戻る、側ごとの帯の端から補間後の帯が決まる、中間の軸の
  アンカーが fx で動く、逆転したら帯を決めない、率 0.5 で凹凸が平均より強くパワーは同じ（合成音）、周波数
  アンカーで帯を区切る、sl = 0 なら元の音のまま。ほかに連続書き出しのファイル名の印を OT に広げた。

### OT で補間する範囲を高域（5〜12 kHz）に（試作、2026-09-27、ブランチ `experiment/morph-quality`）
ユーザーが聴いた結果: 5 kHz 以下は平均のままで概ねうまくいっており、これまでの試作（凹凸を戻す・OT で補間・
OT 由来の周波数アンカー）は従来法に対する優位性をあまり感じられなかった。そこで、OT をかける範囲を
スライダーで変えられるようにし、既定を 5000〜12000 Hz にした（低域は平均のまま）。
- **理由**: 5 kHz より上には周波数アンカーが無い（harigane の最高 4722 Hz、hai 2560 Hz）ので、tcmorph は一様に
  引き伸ばすだけで構造を揃えない。揃えた後の包絡の平均レベルを帯域ごとに見ると、harigane（女性→男性）では
  5〜8 kHz は target が 12 dB 強く、8〜12 kHz は base が 10 dB 強い。エネルギーの山が帯域をまたいでずれており、
  低域の「違う形どうし」と違って、OT の「ずれた構造を運ぶ」が効く形。
- **上限を 12 kHz で止める理由**: 12 kHz より上は −70〜−120 dB でほぼ雑音、録音ごとに高域の落ち方も違う。
  γ で圧縮するとそこも質量を持つので、範囲をナイキスト周波数まで取ると、落ち方の違いに引っぱられて
  下の構造の対応までずれる。上限はナイキスト周波数で切り詰める。
- **UI**: 「OT で補間」の γ の右に範囲の下限・上限のスライダー（対数、300〜24000 Hz、下限 < 上限 − 100 Hz）。
  300〜5500 Hz にすれば以前の OT と同じ。`MorphPostOptions::transport_lo_hz / hi_hz`。
- **連続書き出し**: ファイル名の印を `_ot030_5000-12000` に（範囲も入れる）。JSON に `transport_range_hz`。
- 範囲の外は形を変えない。フレームのパワーを戻す一律の倍率はかかるが、既定の範囲では 5 kHz 以下の変化は
  最大 0.04 dB（harigane、γ=0.3）。
- **検証**（r = 0.5、5〜12 kHz だけで測る。重心 = パワーで重み付けした周波数の平均で、「揃えた base/target の
  重心を率で補間した値」からのずれ。凹凸 A とフレーム間の差は前の節と同じ指標をこの帯域で）:

  | 組 | 混ぜ方 | 重心のずれ [Hz] | 凹凸 A | フレーム間の差 [dB]（基準） |
  |---|---|---|---|---|
  | harigane（女性→男性） | 平均 | 370 | 0.33 | 2.94（3.83） |
  | | OT γ=0.3 | **166** | **0.67** | 3.98 |
  | | OT γ=1.0 | 161 | 1.14 | 5.18 |
  | hai1→hai2 | 平均 | 123 | 0.68 | 2.23（3.04） |
  | | OT γ=0.3 | **83** | 0.66 | 3.30 |
  | | OT γ=1.0 | 120 | 0.70 | 4.91 |

  - 話者の違う組（harigane）では、平均は高域の凹凸を 3 分の 1 まで失い、エネルギーの重心も補間した位置から
    370 Hz ずれる。OT γ=0.3 は凹凸を倍に戻し、重心のずれを半分以下にし、フレーム間の変化も基準並みになる。
    これまでの試作で、数値上いちばんはっきりした差。
  - 同じ話者に近い組（hai）では、平均でもそれほど崩れておらず、OT は重心のずれを 3 割縮める程度。
  - γ=1.0 は凹凸が基準を超え（1.14）、フレーム間の変化も基準を大きく超える（元に無い揺らぎ）。既定は γ=0.3。
  - 高域はエネルギーが小さいので、聴いて分かる差かどうかは別。聴感はユーザーが確認する。
- 単体テストに1項目を追加（計 107 項目）: 既定の範囲では 5 kHz より下の形が平均のまま。仕組みを見る既存の
  項目は範囲を 300〜5500 Hz に指定し直した。

### 「平均＋凹凸を戻す」を UI から外す・包絡の混ぜ方の警告が消える不具合の修正（2026-11-17、ブランチ `experiment/morph-quality`）
- ユーザーの指示で、モーフィングタブの「包絡の混ぜ方」から「平均＋凹凸を戻す」の選択肢を外し、選べないようにした。
  処理（`restore_envelope_contrast`）と `EnvelopeMix::AverageRestore`、単体テストは残してある。
  選択肢は「平均（tcmorph のまま）」と「OT で補間」の2つになった。
- `morphing_channels` が、包絡の混ぜ方を変えられなかったときの警告（base/target の格子のフレーム数が一致しない）を
  `R.warnings` に足したあと、`R.warnings = std::move(o.warnings)` で tcmorph の警告に置き換えていたため、
  この警告がログに出なかった。tcmorph の警告を先頭に差し込む形に直した。
  フレーム数が食い違う入力を作れなかったので、この警告が出ることは単体テストでは確かめていない。

### 試作のブランチ `experiment/morph-quality` を main にマージ（2026-11-17）
ユーザーの指示で、OT と包絡の混ぜ方の試作（上の 2026-09-27 の各節と、2026-11-17 の「平均＋凹凸を戻す」を UI から
外した節）を main にマージした。聴感での効果はまだ確かめきれていない。
- 衝突したのは連続書き出し（`batch_export`）だけで、両方を残した。`BatchExportRequest` は `manifest_extra`（main）と
  `post`（ブランチ）の両方を持ち、書き出しの JSON は `manifest_extra` の項目と、`batch` の `envelope_mix` /
  `transport_gamma` / `transport_range_hz` の両方を書く。
- `batch` サブコマンドは包絡の混ぜ方を選べない（既定の平均のまま）。ファイル名と既存ファイルの検査は、
  `batch_wav_name` などの `MorphPostOptions` の引数の既定値（平均）で呼んでいる。
- 検証: ビルドとコアの単体テスト（計 175 項目）が通り、GUI が起動する。マージ前に `batch` で書き出した
  `.test/b-anch_fromBatch` と同じセッションから書き出した率 0 / 0.5 / 1 の WAV は、バイト単位で一致した。

### 不具合修正: 試作の単体テストが MSVC でコンパイルできない（2026-11-17、`tests/core_test.cpp`）
- 試作のブランチを push したときの ci #22 で、Windows のビルドが `core_test.cpp` のコンパイルで落ちていた
  （`error C3493: 'fs' cannot be implicitly captured`）。マージの前に、このブランチの ci の結果を確かめていなかった。
- 原因: `test_ot_anchors`・`test_restore_contrast`・`test_envelope_transport` のラムダが、関数のローカルの
  `constexpr int fs` / `nbin` をキャプチャせずに使っていた。GCC は通すが、MSVC はキャプチャを求める。
  この3つの変数を `static constexpr` にした（静的な変数はキャプチャしなくても使える）。
- Windows のコンパイラは手元に無いので、直ったことは ci で確かめる。Linux ではビルドとコアの単体テストが通る。

### 版を 26.11.17 に更新（2026-11-17）
- 上の「batch: tcmorph の anchors.json と manifest.json からセッションを作る」「試作のブランチ
  `experiment/morph-quality` を main にマージ」と、MSVC でのコンパイルの修正を入れた版を `v26.11.17` として
  リリース。新しい日付の版なので接尾辞は空に戻した。

### コマンドライン: batch を auto-anchors / convert / export に分ける（2026-11-17、`cli_*.cpp`）
`batch` に連続書き出し・アンカーの自動生成・セッションの保存・tcmorph の変換が集まり、オプションの組み合わせの
規則が込み入ってきたので、役割ごとのサブコマンドに分けた（ユーザーの指示。使い方は README）。`batch` はなくした
（ユーザーの指示で、別名として残さない。`batch` と打つと、代わりのサブコマンドを案内するエラーで止まる）。
- どのサブコマンドも入力が1種類、出力が1種類で、セッションの JSON を受け渡す。
  - `auto-anchors`: 音声2本（`--base` / `--target`）か、音声のパスを含む `--session` と書き起こしから、アンカーを作って
    `--out` のセッションに保存する（旧 `batch --auto-anchors --save-session`）。
  - `convert <anchors.json>`: tcmorph のアンカー JSON をセッションにして `--out` に保存する。音声は `--base` / `--target`
    か、同じフォルダの `manifest.json` から決める（旧 `batch --session anchors.json --save-session`）。
  - `export <セッション>`: `--count` と `--out` が必須で、連続書き出しをする（旧 `batch --count ... --out ...`）。
  - `convert` と `export` の入力は、オプション名の無い引数で1つだけ受け取る。
- `--count` / `--out` / `--save-session` の組み合わせ、`--auto-anchors` と一緒にだけ使える
  オプション、`--session` の中身による `--base` / `--target` の必須・禁止は、各サブコマンドの必須の引数と、
  サブコマンドごとに使えるオプションの表（`kOptions` のビット）に置き換わった。`--save-session` と `--auto-anchors` は
  なくなり、`--out` の意味はサブコマンドで決まる（`auto-anchors` / `convert` は保存するセッション、`export` は
  出力先のフォルダ）。
- 記録を引き継ぐため、`SessionFile` に `extras`（最上位の、このアプリが読まない項目）を足した。`parse_session_json` が
  集め、`session_to_json` が書き戻す。`export` は入力のセッションの `extras` を `manifest_extra` に渡すので、
  `auto_anchors` と `tcmorph` の記録が書き出しの JSON に引き継がれる。`auto-anchors` は、元のセッションの記録を
  引き継がない（作り直したアンカーには当てはまらないため）。`convert` は `--base` / `--target` のときも、元の
  `anchors.json` のパスを `tcmorph` に残す。
- `auto-anchors` は、音声の長さを WORLD の解析ではなく `read_audio_info`（デコードだけ。`read_sample_rate` を
  置き換え）で求めるようにした。`MorphChannel::duration` と同じ計算なので、作られるアンカーは変わらない。
- `batch_cli.hpp` / `.cpp` をなくし、`cli_commands.hpp`（3つのサブコマンドの関数）、`cli_common.hpp` / `.cpp`（SIGINT・
  セッションの読み書き・上書きの確認）、`cli_auto_anchors.cpp`・`cli_convert.cpp`・`cli_export.cpp` に分けた。
  `LaunchOptions` の `BatchCliOptions` は、`input`・`out`・`overwrite`・`ExportCliOptions`・`AutoAnchorSettings` になった。
- 検証（実データ）: `harigane_batch_session.json` から `auto-anchors --divisions 5` で作ったアンカー（時間 39 個・
  周波数 148 個）は、前に `batch --auto-anchors` で作ったものと一致した。それを `export --count 11` で書き出した WAV 11 本は、
  `.test/b-anch_fromBatch`（`batch` で書き出したもの）とバイト単位で一致し、書き出しの JSON に `auto_anchors` が残った。
  `convert` は `07-29_harigane/fhi-mya` の `anchors.json` から、アンカー 24 個のセッションを作れた。
- 単体テスト（計 183 項目）: 引数の解釈（3つのサブコマンドの設定・必須の引数・使えないオプション・入力の重複・
  `batch` の案内）と、3つのサブコマンドの実行（保存・保存先の既存・書き起こしなし・セッションと `--base` の同時指定・
  manifest の誤り3種・tcmorph の JSON を `export` に渡したときと、セッションを `convert` に渡したときの案内・
  `auto-anchors` / `convert` の出力から書き出して記録が残ること）。

### ツールチップの文言を直す（2026-11-17、`ui_align.cpp`・`ui_morph.cpp`）
アプリ内でユーザーが直接読む文章を yomiyasu で推敲する作業の1つ目として、固定の文言のツールチップ 24 件を見直した
（ユーザーの指示）。直したのは次のとおり。
- 何を対応させるか・何を指定するかが抜けていた文に、目的語や主語を補った（OT 周波数アンカーの「範囲全体」と
  周波数範囲、Python が見つからないときの案内など）。
- 「対応に効く」「運び方に効く」を「影響する」にした。モーフィングの「OT で補間」は、読点が続いて掛かり方が
  追いにくかった最初の文を組み立て直した。
- OT で補間する範囲のツールチップから「300 Hz〜5500 Hz にすると、以前の OT と同じ範囲になります」を消した
  （ユーザーの指示。「以前」がいつか利用者には分からないため）。
- OT の「帯」は分かりにくいので「周波数区間」にした（ユーザーの指示）。周波数のことだと前後で分かる所は「区間」だけに
  した。ラジオボタンは「全帯域 / 帯ごと」を「範囲全体 / 周波数区間ごと」に、ラベル「帯の本数」は「帯の数」と
  読めるので「区間あたりの本数」にした。ログとエラーの文言（`speech_controller.cpp`・`morph_controller.cpp`・
  `ot_anchors.cpp`）も同じ言い方にそろえた。この DEVLOG の試作の節とコードの名前（`OtMode::Bands`・`band_count`）は
  「帯」のまま残した。
- 次は README を推敲する。

### 版を 26.11.18 に更新（2026-11-18）
- 上の「コマンドライン: batch を auto-anchors / convert / export に分ける」「ツールチップの文言を直す」と、README の
  推敲を入れた版を `v26.11.18` としてリリース。新しい日付の版なので接尾辞は空のまま。`batch` サブコマンドを
  なくしたので、リリースノートの Breaking Change で知らせる。

### export: 包絡の混ぜ方（OT）を選べるようにする（2026-11-18、`cli_export.cpp`）
GUI のモーフィングタブの「包絡の混ぜ方」を、`export` でも選べるようにした（ユーザーの指示）。書き出しは GUI と同じ
`run_batch_export` で、もともと `BatchExportRequest::post` を受け取れるので、引数を足して渡しただけ。
- オプションは `--envelope-mix <average|ot>`（既定は `average`）、`--ot-gamma <γ>`（0.05〜1、既定 0.3）、
  `--ot-range <下限>-<上限>`（300〜24000 Hz、下限は上限より 100 Hz 以上低く、既定 `5000-12000`）。名前はユーザーが
  決めた。既定と範囲は GUI（`MorphPostOptions`）と同じ。値は GUI の表示とファイル名の印に合わせて `ot` にし、JSON の
  記録は今までどおり `"transport"`。「平均＋凹凸を戻す」は UI から外してあるので、ここでも選べない。
- `--ot-gamma` / `--ot-range` を `--envelope-mix ot` なしで付けると、引数の誤りで止まる（ユーザーの指示。黙って
  無視すると、OT が効いていると思い込んだまま書き出してしまうため）。
- OT は sl が 0 と 1 の間のときだけ効くので、`--sweep` で sl を外して 0 か 1 に固定すると、ファイル名に OT の印が
  付くのに中身は平均と同じになる。このときは警告を出して続ける。
- ファイル名の印（`_ot030_5000-12000`）と書き出しの JSON の記録（`envelope_mix`・`transport_gamma`・`transport_range_hz`）は
  GUI と同じ。`export` は、既存ファイルの確認とファイル名の一覧に包絡の混ぜ方を渡していなかったので、渡すように直した
  （これまでは平均しか書かなかったので、違いは出ていなかった）。
- 検証（実データ）: `harigane_batch_session.json` から 5 本を書き出すと、平均と OT のファイルが同じ出力先に並び、
  率 0 / 1 は平均と同じ音、率 0.5 は違う音になった。全体の時間は 0.58 秒から 0.68 秒（解析が大半を占める）。
- 単体テスト（計 197 項目）: 引数の解釈（既定・各値・知らない方式・`ot` なしの γ と範囲・γ と範囲の誤り）と、
  書き出し（ファイル名の印、平均を上書きしない、率 0 と 0.5 の中身、JSON の記録、sl を固定したときの警告）。

### export: base と target を入れ替えて書き出す `--swap`（2026-11-19、`cli_export.cpp`）
`export` に `--swap` を足した（ユーザーの指示。ほかのサブコマンドには入れない）。
- 入れ替えは `swap_base_target`（`session_io`）にまとめた。音声のパス、時間アンカーの `base_t` / `target_t`、周波数アンカーの
  `base_f` / `target_f` を入れ替え、入れ替える前のパスを extras の `swapped_from` に残す。extras のほかの記録（`auto_anchors`・
  `tcmorph`）は入れ替える前の向きのまま書き換えない。gui や convert に足すときも、この関数を呼べばよい。
- 既定の接頭辞は入れ替えたあとの base と target から作るので、target-base の順になる。書き出しの JSON は、入れ替えた音声と
  アンカーに `swapped_from` が付く。`--fixed` の率も入れ替えた向きで読む。入力のセッションは変えない。
- エンジンは base を基準にするところがある（出力のフレームの間隔、周波数の目盛り、周波数アンカーの本数を base から取る）
  ので、入れ替えると率を読み替えるのとは違う音になると考えていた。実データ（`harigane_batch_session.json`、5 本）で
  確かめると、入れ替えた率 r の音は、元の向きの率 1 − r の音とサンプル単位で同じだった（平均・OT・軸を固定したときの
  どれも）。本アプリでは base と target の標本化周波数とビン数が同じで、周波数アンカーが必ず対になっているため、
  エンジンの計算が向きについて対称になっていると見ている。
- 単体テスト（計 203 項目）: `--swap` を読めること、export だけで使えること、既定の接頭辞、書き出しの JSON の中身、
  手で入れ替えたセッションから書き出した音と同じこと、入力のセッションを変えないこと。

### export: 最大振幅を正規化する `--normalize`（2026-11-19、`batch_export.cpp`）
MATLAB 版の morphingSoundGenerator は、書き出す WAV を1本ごとに `x / max(abs(x)) * 0.8` で正規化している
（`docs/morphingSoundGenerator_worldParameter.md`）。本アプリは正規化せずに書いていたので、選べるようにした（ユーザーの指示）。
- `BatchExportSettings::normalize_peak`（0 = 正規化しない、既定）を足し、`run_batch_export` で1本ごとに最大振幅（絶対値）が
  この値になるよう定数倍してから書く。無音（最大振幅 0）はそのまま書く。GUI の連続書き出しは既定（正規化しない）のまま。
- `export --normalize <ピーク>`（0 より大きく 1 以下）。MATLAB と同じにするなら 0.8。ファイル名は変えない。
- 書き出しの JSON の `batch` に `normalize_peak`（正規化しないときは 0）を、`files` の各項目に掛けた倍率 `gain` を残す。
- 実データ（`harigane_batch_session.json`、5 本）で、どのファイルも最大振幅が 0.8 になった（倍率 1.30〜2.90）。
- 単体テスト（計 213 項目）: 引数の解釈（既定・値・範囲外）、書き出したファイルの最大振幅、JSON の記録、設定の検査。
- WAV の形式は変えていない（32 ビット浮動小数。MATLAB 版は 24 ビット）。

### tcmorph: 空の catch の真似を、MATLAB の interp1 が本当に失敗するときだけにする（2026-11-19、`word_tv2w_morphing.hpp`）
MATLAB 版とエンジンの出力（WORLD パラメータ）を比べた（ユーザーの指示）。入力は F0・包絡・非周期性を式で作った
ダミーデータ（実データの `edit.mat` と同じ形）で、MATLAB 版は R2025b（Update 5）で回した。比べる道具は別のプロジェクトに
移した。周波数アンカーが逆転するケース（crossed）だけで、包絡に最大 68 dB の差が出た。差のあるフレームは、C++ 版が「`interp1` が失敗した」とみなして
欠落させた（0 dB で平坦にした）フレームと一致し、MATLAB 側に欠落は無かった。
- 原因: C++ 版は、補間の格子が狭義の単調増加でなければ失敗とみなしていた。MATLAB の `interp1` は、重複の無い格子なら
  並べ替えて補間するので失敗しない（C++ の `Interp1` 自身も、そう扱っていた）。
- 直したこと（ユーザーの指示）: 失敗とみなすのを、格子に重複点か NaN / inf があるときだけにした
  （`detail_tv::Interp1WouldThrow`）。NaN を含む格子と重複点を含む格子が例外になることは、ユーザーが R2025b で確かめた。
  `Options::emulate_catch_dropout` の既定（true）はそのまま。
  あわせて、「どの区間にも書き込まれなかったフレーム」の警告が、欠落させたフレームまで数えていたのを直した。
- 本アプリへの影響: 周波数アンカーが逆転したアンカー（手で打つと起こり得る）で出ていたノイズのフレームが無くなる。
- 確かめたこと: 直したあとは crossed の 10 通りの率がすべて一致した（包絡の差 2e-11 dB 以下）。単体テスト
  `test_tcmorph_engine`（逆転したアンカーで欠落・平坦なフレームが無い）は、直す前は落ち、直した後は通る
  （main の `--swap` と `--normalize` を含めて計 216 項目）。
- 残る差: 時間アンカーと無声区間の端をフレームの格子（5 ms の倍数）ちょうどに置いたケースで、tx = 0 か fo = 0 の率に
  差が出る。MATLAB の `exp` / `log` と glibc の結果が最後の1ビットで違い、それが `floor(tAnchMrph/deltaT)+1`（区間の始まり。
  MATLAB は 100、C++ は 101 になることを確かめた）と、F0 が「0 か正か」の判定で増幅される。時間アンカーを格子から外した
  ケースでは、全部の率で一致した（ロジックの差は無い）。`f0_original` に 0 があると、tx = 0 / 1 で写像が恒等になる側の
  有声と無声の境目で F0 の差が残るが、実データの `f0_original` には 0 が無い。MFA の 10 ms 刻みの境界に打った時間アンカーと
  率 0 / 1 の組み合わせでは、区間の始まりの揺れが起こり得る（影響は1区間の補間がわずかにずれる程度）。

### 解析: MATLAB 版（worldHandler）と同じ解析を既定にする（2026-11-19、`analysis.cpp`）
MATLAB 版の流れ（`docs/morphingSoundGenerator_worldParameter.md` と worldGUItools の `worldHandler.mlapp`）と比べると、
エンジンに渡す `f0_original` が大きく違っていた。MATLAB 版は無声区間を埋めた途切れのない F0 を渡すが、本アプリは
空にしていたので、エンジンは無声が 0 の `source_parameter.f0` を使っていた。F0 は対数で混ぜるので、無声のフレームは
発話全体の最小の F0 で埋められ、有声との境目には低い F0 が混ざっていた（mis / mya、アンカーなし、率 0.5 で 55 Hz）。
ほかに、F0 の範囲（worldHandler は 40〜800 Hz、本アプリは 71〜800 Hz）と FFT 長（worldHandler は 4096 固定、本アプリは
標本化周波数から決め、48 kHz で 2048）も違っていた。
- worldHandler の `f0_original` の埋め方（`setupWaveAxesView` の 'update' の分岐）: 最初の有声区間より前は最初の有声
  フレームの値、最後の有声区間より後は最後の有声フレームの値で埋め、有声区間どうしの間は Hz のまま直線でつなぐ。
  Harvest の直後に先頭フレームを必ず無声にする（`f0(1) = 0`）。実データ 8 素材の `f0_original` を、保存された `f0` と
  `vuv` からこの手順で誤差 0 で再現できた（ただし、どれも有声区間は1つで、区間の間の直線は確かめられていない）。
- F0 の下限は有声・無声の判定にも効く。71 Hz だと、3 素材で発話の頭の 9〜20 フレームを有声と判定し、`f0_original` が
  最大 1750 cent 違った。MATLAB の Harvest（40〜800 Hz）でも最初の有声フレームは保存された値と同じだったので（ユーザーが
  確かめた）、手で直したのではなく下限の違いだった。C++ の Harvest も 40 Hz にすると一致した。
- 直したこと（ユーザーの指示）: 既定を worldHandler と同じ解析にし、`AnalysisOptions` で切り替えられるようにした。
  `f0_original`（`WorldHandler` = 埋める（既定）／`Empty` = 空のまま）、`first_frame_unvoiced`（既定 true）、
  `f0_floor` / `f0_ceil`（既定 40 / 800 Hz）、`fft_size`（既定 4096。0 なら WORLD の既定）。2026-11-19 までの解析は
  `legacy_analysis_options()` で戻せる。埋める処理は `continuous_f0` として公開した。オプションは今のところコードから
  だけ切り替えられる（GUI と CLI からは選べない）。
- 実データでの差（同じ wav を本アプリで解析し、worldHandler の `.mat` と比べた。8 素材）: 形（2049 ビン）、VUV、
  `f0_original`、包絡はすべて一致した（包絡の差の最大 0.00 dB）。非周期性だけ、差の中央値 0.001〜0.006 dB、最大 0.37 dB の
  差が残る。原因は、D4C が窓をかけた波形に足す微小な乱数の振幅。WORLD は 2024-09-13 に、この振幅を 1e-12
  （`kMySafeGuardMinimum`）から 1e-6（`kSafeGuardD4C`）に上げた（C++ 版は `d4c.cpp` の `GetWindowedWaveform`、MATLAB 版も
  同じ日に変えている）。比べた `.mat` は 2022 年に作られていて、上げる前の D4C の値になっている。MATLAB の F0 とフレーム時刻を
  そのまま C++ の D4C に入れ、乱数を止めると、8 素材とも差が最大 2e-6 dB になった。なお、いまの MATLAB 版（ユーザーが
  `.tmp/D4C.m` に置いたもの）は窓をかける前の波形に乱数を足し、C++ 版は窓をかけた後に足すので、足す位置も違う（MATLAB と
  同じ位置にしても、乱数の列が違うので差は最大 0.1〜0.2 dB 残る）。D4C はいまの C++ 版のまま使う（ユーザーの判断。差は
  聴いて分かるほど大きくない。WORLD はサブモジュールなので手を入れない）。
- 解析の時間は 1 素材（0.83 秒、48 kHz）で 0.18 秒から 0.27 秒になった（FFT 長が倍になったため）。
- 単体テスト（計 224 項目）: 既定で先頭フレームが無声・`f0_original` に 0 が無い・FFT 長が 4096 であること、
  `legacy_analysis_options` で以前の解析に戻ること、`continuous_f0` の埋め方（前後・区間の間・有声なし・すべて有声）。
- 出音が変わる変更なので、ブランチ `morph-engine-review` で作業し、main へ早送りでマージした（2026-11-19）。

### 版を 26.11.19 に更新（2026-11-19）
- 上の「export: 包絡の混ぜ方を選べるようにする」「`--swap`」「`--normalize`」と、tcmorph の catch の修正、解析の既定を
  MATLAB 版と同じにした変更を入れた版を `v26.11.19` としてリリース。新しい日付の版なので接尾辞は空のまま。
- 解析の既定が変わるので、同じ音声とアンカーでも、前の版とは出音が変わる。前の解析に戻すには
  `legacy_analysis_options()` を使う（コードから。GUI とコマンドラインにはまだ切り替えが無い）。

### 隠しモード（extra-dump モード）: 再合成に使った f0 / sp / ap を WAV と一緒に書き出す（2026-11-25、`world_dump.cpp`）
- 環境変数 `MORPHALIGNER_DUMP_WORLD` が空でも `0` でもなければ有効になる（ユーザーの指示）。設定の画面にも README にも
  出さない。GUI の「WAV 保存」、GUI の連続書き出し、`export` のすべてに効く。
- 有効なときは、タイトルバーの末尾に ` [extra-dump]` を付け、GUI の起動時と `export` の始めにログで知らせる
  （ユーザーの指示）。
- WAV（例: `morph_r050.wav`）と同じ場所に、`morph_r050.f0.npy`（フレーム数）、`.sp.npy` と `.ap.npy`
  （フレーム数 × ビン数）を書く。npy は float64 の C 連続で、向きは pyworld や tcmorph の `mat2json.py` と同じ。
  sp は線形パワー。モーフィング前の base / target の値は書かない（ユーザーの指示）。
- `morph_r050.world.json` には、合成し直すのに要る値（fs・fft_size・フレーム周期・波形のサンプル数・フレーム時刻）と、
  率・包絡の混ぜ方・波形に掛けた倍率（`--normalize`）を残す。倍率は波形にだけ掛かり、パラメータには掛かっていない。
- 書き出すのは `MorphOutput::morphed` の中身で、`Synthesis` に渡した値そのもの（OT で補間したときは補間した後の包絡）。
  記録のために `MorphOutput` に率と仕上げの設定（`rates` / `post`）を持たせた。
- npy の書き出しは tcmorph の `SaveNpy` を使わずに自前で書いた。Windows で日本語のパスを開けるよう `u8path` を通し、
  失敗を返すため。
- 連続書き出しの記録の JSON にはファイルごとに `"world": "<名前>"` を足す。
- 単体テスト（計 230 項目）: 読み戻した f0 / sp / ap が合成の入力とビット単位で一致する、記録の値だけで合成し直すと
  同じ波形になる、連続書き出しの記録に名前が残る、隠しモードでなければ npy を書かない。
- 注意: 上書きの確認（`count_existing_batch_files`）は npy と記録の JSON を数えない。

### 包絡の OT の改良を Python で試す環境 ot_lab（2026-12-14、ブランチ `experiment/ot-lab`、`tools/ot_lab/`）
OT の改良案を、GUI を触らずに試すための環境を作った（ユーザーの指示。案は Python で書く）。使い方は `tools/ot_lab/README.md`。
- tcmorph の解析と揃え方はどの案でも同じなので、OT にかける前の入力を一度だけ書き出し、混ぜ方だけを
  Python で差し替えて比べる。C++ は書き出しと合成だけにし、改良案を試すたびにビルドしなくて済むようにした。
- `bin/ot_lab` は開発用のコマンドで、次の2つを持つ（`MORPHALIGNER_BUILD_TOOLS`、既定 ON。配布物には含めない）。
  - `dump`: セッションと率から、揃えた base / target の包絡（sl = 0 / 1）、平均、現行の OT の出力、f0 / ap、
    フレームごとの帯を npy に書き、それぞれの WAV と `meta.json` も書く。
  - `synth`: npy の包絡を、ダンプの f0 / ap と合わせて、アプリと同じ引数の WORLD の `Synthesis` で WAV にする。
- 本体は次の2点を変えた（動作は変えていない）。
  - `transport_envelopes` から、各フレームで運ぶ帯を決める部分を `plan_transport_bands` に分けた。帯を書き出すため。
  - `world_dump` の npy の書き出し（`write_npy`）を公開した。
- Python 側（`tools/ot_lab/otlab/`。`.env` の Python で動く）には、ダンプの読み込みと合成、現行の OT の Python 版
  （`transport.py`）、指標（`metrics.py`）、案の一覧（`variants.py`）を置いた。スクリプトは照合（`check_repro.py`）、
  比較（`run.py`）、1フレームの図（`plot_frame.py`）の3つ。
- 検証の結果は次のとおり。
  - リファクタリングの前後で、OT の WAV（2つのセッション × 2つの範囲 × 率 5 点の 20 本）がバイト単位で一致した。
    単体テスト（計 230 項目）も通った。
  - `ot_lab dump` の `ot.wav` は、同じセッションと率の `export --envelope-mix ot` の WAV とバイト単位で一致した。
    `ot_lab synth` で npy から合成し直した WAV も、ダンプの WAV と一致した。
  - Python 版の OT は、4つのダンプ（harigane / hai × 5〜12 kHz / 300〜5500 Hz、率 0.5）で C++ の出力との差が
    最大 3e-14 dB だった。
  - 指標の値は、2026-09-27 の検証とおおむね合う（harigane の 5〜12 kHz で、フレーム間の差が平均 2.90 dB、基準
    3.83 dB。DEVLOG の値は 2.94 dB と 3.83 dB）。凹凸の指標は「凹凸 A」と定義が違うので比べていない。

### 周波数アンカーを使わず、全帯域を変位補間する（試作、2026-12-14、ブランチ `experiment/ot-lab`、`tools/ot_lab/`）
ユーザーの依頼で、周波数アンカーを使わずに、全帯域（50 Hz〜ナイキスト周波数）を1つの帯として変位補間する方法を愚直に試した。
時間アンカーは使う。時間を揃えないと、違う音素どうしの間で質量を運ぶことになるため。
- `ot_lab dump` に `--anchors time` を足した。周波数アンカーを外してモーフィングし、周波数軸をワープしない包絡を書き出す。
  これに `--range 50-24000` を合わせると、現行の C++ の OT が全帯域を1つの帯として運ぶ。
- Python に案 `ot_full`（帯を使わず、指定した範囲を1つの帯として運ぶ）を足した。上のダンプでは C++ の出力との差が
  最大 3e-14 dB だった。
- 実験のスクリプトは `tools/ot_lab/experiments/fullband_ot.py`。周波数アンカーのあり・なしを同じ基準で比べるため、
  指標の基準には周波数アンカーを外したダンプの base / target（時間だけ揃えたもの）を使う。
- 結果は次のとおり（率 0.5。各欄は「重心のずれ [Hz] / フレーム間の差 [dB]」。フレーム間の差の基準は、harigane の
  300〜5500 Hz が 2.90、5〜12 kHz が 3.70、hai の 300〜5500 Hz が 2.84）。

  | 組 | 範囲 | アンカーあり 平均 | アンカーなし 平均 | 全帯域 γ=0.1 | 全帯域 γ=0.3 | 全帯域 γ=1 |
  |---|---|---|---|---|---|---|
  | harigane | 300〜5500 Hz | 93 / 2.50 | 126 / 2.34 | 108 / 2.68 | 82 / 3.74 | 66 / 5.13 |
  | harigane | 5〜12 kHz | 472 / 2.90 | 404 / 2.82 | 358 / 3.51 | 456 / 4.87 | 882 / 6.24 |
  | hai | 300〜5500 Hz | 60 / 2.17 | 55 / 2.14 | 38 / 2.57 | 67 / 3.75 | 69 / 4.83 |

  - 低域では、重心が補間した位置に近づく（harigane の γ=1 で 66 Hz。アンカーありの平均は 93 Hz）。
  - 一方、フレーム間の差が基準を大きく超え、スペクトログラムに縦の筋と細い横の溝が出る。1次元の OT は分位点の
    対応で質量を運ぶので、包絡が少し変わるだけで対応が飛ぶことがある。
  - 高域の重心のずれは γ を上げるほど大きくなる（harigane の γ=1 で 882 Hz）。全帯域を1つの分布として扱うので、
    base / target の傾き（低域と高域の比）の違いに引っぱられて、帯域をまたいで質量が動くとみられる。
  - 言語情報が保たれるかは、まだ測っていない。聴感はユーザーが確認する。WAV と図は `.eval/ot_lab/fullband/` にある。
    ※ 同日、下の節で言語情報の指標を足して測った。

### 言語情報の指標と、変位補間のアニメーション（2026-12-14、ブランチ `experiment/ot-lab`、`tools/ot_lab/`）
ユーザーの指示で、モーフィングの前後で言語情報が崩れていないかを見る指標（中間性・フォルマントの軌跡・MFA の尤度）と、
変位補間の様子を見るアニメーションのスクリプトを足した。使い方と注意は `tools/ot_lab/README.md`。
- ダンプに `vuv.npy`（各フレームでの base / target の有声・無声）と `src_time.npy`（各フレームが当たる base /
  target の時刻）を足した。モーフ後の vuv は tcmorph が全フレームを有声にする（`force_all_voiced`）ので、元の解析の
  vuv を、時間アンカーから tcmorph と同じ計算で求めた時刻で引く。
- 中間性（`between` / `out_of_lens`）: メルケプストラム距離（50〜8000 Hz、24 次）で、モーフが base と target の
  「間」にあるかを見る。dB での平均はこの空間で base と target を結ぶ線分の上にあるので、`between` は定義から 1 になる。
  平均との順位づけには使えず、外れの見張りに使う。
- フォルマントの軌跡（`f1_err_bark` / `f2_err_bark` / `f2_jump_ratio`）: 包絡から LPC（0〜5500 Hz、10 次）で
  F1 / F2 を求め、base と target の値の幾何補間からのずれと、F2 のフレーム間の飛びを測る。有声のフレームだけで測る。
  - 根の帯域幅の上限を最初は 500 Hz にしたが、平滑な包絡では F1 を取りこぼして番号がずれた（harigane の base で、
    Praat の Burg 法の値との差の 90% 点が F1 で 7.2 Bark）。1200 Hz にすると 0.6 Bark になったので、1200 Hz にした。
- MFA の尤度（`mfa_ll` / `mfa_rel`、`otlab/mfa.py`）: 書き起こしに強制整列したときの1フレームあたりの対数尤度。
  MFA 3.4 は既定では `alignment_analysis.csv` を書かないので、設定ファイルで `output_analysis: true` を渡す。話者適応は
  切る。尤度は声質やなめらかさにも左右され、平均が元の base / target より高く出たので、同じ f0 / ap で合成した base /
  target の尤度を率で補間した値との差（`mfa_rel`）も出す。同じ WAV でも実行ごとに 0.3 程度ぶれる。
- `run.py` に `--ref`（指標の基準のダンプ）、`--mfa`、`--transcript` を足し、案に `ref` / `tgt`（揃えた base / target
  そのもの）を足した。`Dump` に `with_sl`（率だけを変えた写し）と `frames`（一部のフレームの写し）を足した。
- アニメーション（`animate_transport.py`）: 1つのフレームで率を 0 → 1 → 0 と動かし、dB の包絡、OT が運ぶ質量の
  密度、分位点の軌跡を描く（`--sweep rate`）。率を固定してフレームを送り、包絡とスペクトログラムを描くこともできる
  （`--sweep time`）。GIF か MP4 で書く。
- 全帯域の変位補間の結果は次のとおり（`experiments/fullband_ot.py`、率 0.5。各欄は「F2 のずれ [Bark] / F2 の飛び /
  外れたフレームの割合 / mfa_rel」）。

  | 方式 | harigane | hai |
  |---|---|---|
  | 周波数アンカーあり 平均 | 0.17 / 0.69 / 0.00 / +6.1 | 0.11 / 0.44 / 0.00 / +4.6 |
  | 周波数アンカーあり 現行の OT | 0.14 / 0.66 / 0.00 / +5.9 | 0.11 / 0.44 / 0.00 / +4.5 |
  | 周波数アンカーなし 平均 | 0.41 / 0.94 / 0.00 / +7.2 | 0.07 / 0.47 / 0.00 / +5.2 |
  | 全帯域 γ=0.1 | 0.22 / 0.69 / 0.00 / +6.3 | 0.04 / 1.23 / 0.00 / +5.6 |
  | 全帯域 γ=0.3 | 1.21 / 1.90 / 0.10 / −0.8 | 0.07 / 0.94 / 0.31 / +2.1 |
  | 全帯域 γ=1 | 1.33 / 2.03 / 0.35 / −9.2 | 0.69 / 2.05 / 0.66 / −3.7 |

  - γ=0.1 は、言語情報の指標が平均と同じくらいに保たれる。γ=0.3 から、F2 の飛びと外れたフレームが増え、MFA の尤度も
    下がる（harigane の γ=1 では両端の補間より 9.2 低い）。
  - アニメーションの分位点の軌跡では、質量が周波数をまたいで大きく動いていた（harigane の 0.400 s のフレームで、
    4700 Hz から 3800 Hz へ動く分位点がある）。base は低域に質量が偏り、target は中高域にも質量があるため。

### 傾きを除いてから全帯域を変位補間する（試作、2026-12-14、ブランチ `experiment/ot-lab`、`tools/ot_lab/`）
全帯域の変位補間（`ot_full`）では、base と target の傾き（低域と高域の比）の違いをそろえるために、質量が周波数を
またいで遠くまで動いた。ユーザーの指示で、傾きを除いてから運ぶ案 `ot_detilt` を試した。
- やり方: フレームごとに、dB の包絡をメル周波数の等間隔（256 点）に線形補間で再標本化し、DCT の 0〜`order` 次だけで戻したものを
  大まかな形（傾き）とする（※2026-12-15 に、係数を全 bin の積分で求める形に変えた。下の「傾きの係数を全 bin の積分で
  求める」を参照）。base / target で別々に傾きを引き、残り（細かい凹凸）だけを全帯域の変位補間で運ぶ。傾きは
  dB で線形に補間して戻す。範囲の外と無音に近いフレームは、定義から平均と一致する（確かめた差は 1e-13 dB）。
  γ を 0.01 にすると平均とほぼ同じになった。
- アニメーション（`animate_transport.py`）を `ot_detilt` に対応させた。中段と下段は傾きを除いた残りで描き、上段に傾きを
  点線で描く。分位点は、描く範囲に入る質量の中で等間隔に取るようにした（全帯域を運ぶと、0〜1 で等間隔に取った分位点が
  描く範囲の外にばかり並んだため）。
- 実験のスクリプトは `tools/ot_lab/experiments/detilt_ot.py`。結果は次のとおり（率 0.5。各欄は「F2 のずれ [Bark] /
  F2 の飛び / 外れたフレームの割合 / mfa_rel / 低域（300〜5500 Hz）の重心のずれ [Hz] / 低域のフレーム間の差 [dB]」。
  フレーム間の差の基準は harigane 2.90、hai 2.84）。

  | 方式 | harigane | hai |
  |---|---|---|
  | 周波数アンカーあり 平均 | 0.17 / 0.69 / 0.00 / +6.1 / 93 / 2.50 | 0.11 / 0.44 / 0.00 / +4.8 / 60 / 2.17 |
  | 周波数アンカーなし 平均 | 0.41 / 0.94 / 0.00 / +7.2 / 126 / 2.34 | 0.07 / 0.47 / 0.00 / +4.9 / 55 / 2.14 |
  | 全帯域 γ=0.3 | 1.21 / 1.90 / 0.10 / −0.8 / 82 / 3.74 | 0.07 / 0.94 / 0.31 / +2.2 / 67 / 3.75 |
  | 傾きを除く 1次 γ=0.3 | 0.30 / 1.64 / 0.08 / +1.3 / 71 / 3.51 | 0.06 / 2.23 / 0.09 / +3.9 / 55 / 3.16 |
  | 傾きを除く 2次 γ=0.3 | 0.14 / 0.80 / 0.00 / +5.1 / 69 / 3.43 | 0.05 / 0.56 / 0.00 / +4.0 / 49 / 2.99 |
  | 傾きを除く 4次 γ=0.3 | 0.18 / 1.00 / 0.00 / +6.0 / 75 / 3.17 | 0.05 / 0.46 / 0.00 / +4.7 / 40 / 2.76 |
  | 傾きを除く 2次 γ=0.3（〜8 kHz） | 0.23 / 0.79 / 0.00 / +6.5 / 86 / 2.88 | 0.05 / 0.42 / 0.00 / +5.4 / 43 / 2.68 |
  | 傾きを除く 2次 γ=0.5 | 0.68 / 1.83 / 0.16 / −0.5 / 81 / 4.69 | 0.08 / 1.70 / 0.31 / −3.6 / 49 / 4.08 |

  - 2次以上・γ=0.3 では、周波数アンカーを使わずに、F2 のずれが周波数アンカーありの平均と同じくらいになり、外れた
    フレームも無くなった。MFA の尤度は、4次と 8 kHz までのものでは周波数アンカーありの平均と同じくらいで、2次では
    1 程度低い。低域の重心は、周波数アンカーありの平均より補間した位置に近い。
  - 1次（単調な傾きだけ。DCT の1次の基底は半周期の余弦なので、直線ではなく両端で平らになる）では足りず、F2 が飛ぶ。γ=0.5 以上では、傾きを除いても崩れる。
  - 低域のフレーム間の差は、まだ基準より大きい（2次で 3.43 dB）。運ぶ範囲を 8 kHz までにすると基準並みになるが、
    harigane の高域（5〜12 kHz）の重心のずれが 1206 Hz に増えた（運ばない 8 kHz より上との境目の影響とみられる）。
  - スペクトログラムでは、全帯域 OT の縦の筋はかなり減った。4.8 kHz や 6.5 kHz あたりに細く深い谷が残る。
  - アニメーションでは、1 kHz 以下の分位点はほとんど動かなくなった。2〜4.5 kHz の分位点は、まだそろって 300〜500 Hz
    低い方へずれる（傾きを除いた残りの、高域での配分の違いによるとみられる）。
  - 聴感はユーザーが確認する。WAV と図は `.eval/ot_lab/detilt/` にある。

### 傾きを除いた変位補間に、時間方向の平滑化と質量の下限を足す（試作、2026-12-14、ブランチ `experiment/ot-lab`、`tools/ot_lab/`）
`ot_detilt`（2次、γ=0.3）は、言語情報の指標は周波数アンカーありの平均と同じくらいだったが、フレーム間の差が基準を
上回った（ちらつき）。ユーザーの指示で、次の2つを足した案 `ot_detilt_smooth` を試した。
※ この節の平滑化は、率 0 と 1 でも base / target に戻らなかった。後の節「平滑化の効きを率で変える（taper）」で、
平滑化の効きを率で変えるように改めた（率 0.5 の結果は変わらない）。
- 案1（`sigma`）: base / target の分位関数を、全フレームで共通の u の格子で求め、時間方向にガウス窓（標準偏差 `sigma`
  フレーム、±3σ）で平均してから補間する。1次元では分位関数の平均が Wasserstein 距離での重心なので、山の高さを
  ならさずに位置だけを前後のフレームでそろえる。無音のフレームと、有声かどうかが変わる所はまたがない。帯の質量の
  合計も対数で同じように平均する。
- 案2（`eps`）: 質量に、フレームの平均の密度の `eps` 倍の下限を足してから運ぶ。足した分は引かない。
- u の格子は既定で 32768 点。平滑化も下限も 0 にしたとき、`ot_detilt` との差は、8192 点で最大 1.1 dB、32768 点で
  最大 0.34 dB だった（`ot_detilt` は両側の累積の折れ点で正確に引くが、平均するには共通の格子が要る）。
- 実験の実行部分を `otlab/experiment.py` にまとめ、`experiments/detilt_ot.py` と新しい `experiments/smooth_ot.py` は
  比べる案の一覧を渡すだけにした。アニメーションも `ot_detilt_smooth` に対応させた（前後の窓のフレームも含めて計算
  し、全体で計算したものと一致することを確かめた。下段の軌跡は平滑化した分位関数のもの）。
- 結果は次のとおり（率 0.5、2次、γ=0.3。各欄は「F2 のずれ [Bark] / F2 の飛び / mfa_rel / 低域（300〜5500 Hz）の
  重心のずれ [Hz] / 低域のフレーム間の差 [dB]」。フレーム間の差の基準は harigane 2.90、hai 2.84）。

  | 方式 | harigane | hai |
  |---|---|---|
  | 周波数アンカーあり 平均 | 0.17 / 0.69 / +6.1 / 93 / 2.50 | 0.11 / 0.44 / +4.6 / 60 / 2.17 |
  | 平滑化なし（`ot_detilt`） | 0.14 / 0.80 / +5.1 / 69 / 3.43 | 0.05 / 0.56 / +4.8 / 49 / 2.99 |
  | σ=0.5 | 0.16 / 0.88 / +5.4 / 71 / 3.00 | 0.05 / 0.51 / +4.5 / 50 / 2.58 |
  | σ=1 | 0.15 / 0.76 / +6.0 / 75 / 2.37 | 0.06 / 0.46 / +5.3 / 54 / 2.03 |
  | σ=2 | 0.14 / 0.45 / +7.3 / 80 / 1.96 | 0.06 / 1.01 / +5.6 / 58 / 1.71 |
  | ε=0.1 | 0.13 / 0.81 / +7.7 / 96 / 2.88 | 0.05 / 0.48 / +5.9 / 83 / 2.53 |
  | ε=0.3 | 0.12 / 0.99 / +9.8 / 132 / 2.35 | 0.06 / 0.43 / +6.5 / 100 / 2.06 |
  | σ=0.5・ε=0.1 | 0.13 / 0.77 / +7.8 / 98 / 2.54 | 0.04 / 0.45 / +6.0 / 84 / 2.21 |
  | 4次・σ=1 | 0.14 / 0.54 / +6.6 / 81 / 2.21 | 0.05 / 0.42 / +5.5 / 45 / 1.91 |

  - 平滑化（案1）で、ちらつきは基準まで、またはそれより下まで下がった。σ=0.5 で基準並み、σ=1 で平均と同じくらいの
    なめらかさになる。F2 のずれは悪くならず、外れたフレームも出ない。σ=2 はかけすぎで、harigane では F2 の飛びの比が
    0.45 まで下がった（F2 の動きが鈍る）。
  - 下限（案2）は、ちらつきは下げるが、重心のずれが周波数アンカーありの平均と同じくらいか、それより大きくなる（谷を
    埋めて平均に近づくため）。ε=0.3 では
    hai で外れたフレームが 23% 出た。案1 だけの方が良い。
  - MFA の尤度は、なめらかな案ほど高く出る（尤度は声質やなめらかさにも左右されるという注意どおり）。
  - 有力なのは σ=0.5〜1（2次）と、4次・σ=1。どれも周波数アンカーを使わずに、F2 のずれと重心は周波数アンカーありの
    平均より補間した位置に近く、ちらつきは基準並み（σ=0.5）か平均並み（σ=1、4次・σ=1）。スペクトログラムでも、平滑化なしで目立った高域のざらつきが減った。
  - 聴感はユーザーが確認する。WAV と図は `.eval/ot_lab/smooth/` にある。

### 傾きの次数を振る・ノイズ感の指標を足す（2026-12-14、ブランチ `experiment/ot-lab`、`tools/ot_lab/`）
- 傾きを求める DCT の次数（`order`）を 1〜255 に振った（`ot_detilt_smooth`、σ=1、γ=0.3）。次数を上げるほど傾きが包絡の
  形を取り込み、運ぶ凹凸が減って、128 次以上では平均（dB の線形補間）とほぼ同じになった。2〜4 次（hai は 3〜6 次）で
  F2 のずれと重心が最も良い。6〜16 次では、harigane の F2 のずれが平均より悪くなった（8 次で 0.51 Bark、平均は
  0.41 Bark。どちらも周波数アンカーなし）。傾きがフォルマントの山を中途半端に取り込み、山の一部は傾きの側で平均され、残りは運ばれて、1つの山が
  割れるためとみられる。8 次の余弦の半周期は約 490 mel で、1〜2 kHz では F1 と F2 の間隔に近い。ユーザーの判断で
  次数は 2 のままにする。
- ユーザーが聴いて、平滑化なしの `ot_detilt`（`.eval/ot_lab/smooth/*/detilt.wav`）が若干ノイジーだった。WORLD の合成は
  各周波数の包絡のパワーを ap² の割合で雑音に振り分けるので、OT が ap の大きい高域へエネルギーを運ぶと雑音が増える。
  これを含め、ノイズ感を見る指標を4つ足した（`metrics.py`、`voice.py`）。
  - `hi_noise_rel_db`（↓）: 4 kHz 以上の非周期成分のパワー（包絡 × ap²）の割合の、base / target の補間からの増分 [dB]
  - `hi_flicker_ratio`（→1）: 4〜8 kHz のフレーム間の差の、補間した値に対する比
  - `jag_ratio`（↓）: 包絡の細かい凹凸（メル周波数の dB 包絡の DCT の 25 次以上）の、補間した値に対する比
  - `cpps_rel`（↑）: WAV の CPPS（parselmouth）の、base / target の補間との差 [dB]
- あわせて、フレーム間の差を基準との比 `frame_diff_ratio`（→1）でも出すようにし、指標の良い向き（↑ / ↓ / →1）を
  `metrics.DIRECTIONS` にまとめた。`run.py` と `otlab/experiment.py` は、見出しに印を付けた表を2つ（言語情報、包絡の形と
  ノイズ感）出す。ユーザーの指示で、今後は指標を表で出し、見出しに良い向きの印を付ける。HNR も試したが、差が小さく
  （0.3〜0.6 dB）、base と target の間で大きく違ったので入れなかった。
- 結果は次のとおり（`experiments/smooth_ot.py`、率 0.5、2 次、γ=0.3）。

  | 組 | 方式 | hi_noise_rel_db ↓ | hi_flicker_ratio →1 | jag_ratio ↓ | cpps_rel ↑ | frame_diff_ratio →1 |
  |---|---|---|---|---|---|---|
  | harigane | 周波数アンカーあり 平均 | −3.50 | 0.82 | 0.74 | +0.34 | 0.86 |
  | harigane | 平滑化なし（`detilt`） | −1.59 | 1.26 | 0.92 | −0.86 | 1.18 |
  | harigane | σ=0.5 | −1.78 | 1.15 | 0.80 | −0.34 | 1.03 |
  | harigane | σ=1 | −2.01 | 0.87 | 0.63 | +0.73 | 0.82 |
  | hai | 周波数アンカーあり 平均 | −0.86 | 0.74 | 0.73 | +0.78 | 0.77 |
  | hai | 平滑化なし（`detilt`） | −0.30 | 1.22 | 0.81 | +0.26 | 1.05 |
  | hai | σ=0.5 | −0.43 | 1.03 | 0.72 | +0.65 | 0.91 |
  | hai | σ=1 | −0.55 | 0.76 | 0.58 | +1.25 | 0.72 |

  - ノイジーに聞こえた平滑化なしの `detilt` を、harigane では4つの指標とも、モーフの中で最も悪い側に判定した。hai では
    高域の雑音以外の3つ（高域のちらつきと細かい凹凸が最も大きく、CPPS が最も低い）で最も悪かった。
  - σ=1 の平滑化で、高域のちらつき・細かい凹凸・CPPS は周波数アンカーありの平均と同じくらいか、それより良くなった。
    高域の雑音は、周波数アンカーありの平均より、まだ harigane で 1.5 dB、hai で 0.3 dB 多い。
  - CPPS は、なめらかな案ほど高く出る（σ=2 の harigane で +1.70）。MFA の尤度と同じく、高いほど良いとは言い切れない。

### スペクトログラム全体で率を動かすアニメーション（2026-12-14、ブランチ `experiment/ot-lab`、`tools/ot_lab/`）
- `animate_transport.py` に `--sweep spectrogram` を足した。発話全体のスペクトログラムで、スペクトルの率を
  0 → 1 → 0 と動かす。`--compare` で案を足すと縦に並べ、右の列に各案と平均の差を描く。案が2つのときは、案どうしの差も
  描く。時間の率はダンプの値（0.5）のまま。
- `ot_detilt` と `ot_detilt_smooth`（σ=1）を harigane と hai で比べた（`.eval/ot_lab/anim/*_detilt_vs_smooth_spectrogram.gif`）。
  - どちらの案も、平均との差は 4 kHz より上で大きい（±10 dB を超える所がある）。4 kHz より下では、フォルマントの縁に
    沿って赤と青が帯状に並び、山の位置が平均からずれて動いていることを示す。
  - 2つの案の差は主に 4 kHz より上にあり、フレームごとに符号が変わる細かい斑点になる。4 kHz より下ではほぼ 0。
    平滑化が取り除いているのは高域のフレーム間のちらつきで、`hi_flicker_ratio` の差（1.26 → 0.87）と合う。

### 平滑化の効きを率で変える（taper、2026-12-14、ブランチ `experiment/ot-lab`、`tools/ot_lab/`）
- ユーザーの指摘: `ot_detilt_smooth` は、率 0 と 1 でも base / target に戻らない。base / target の分位関数を先に
  平滑化してから補間していたため、率 0 でも平滑化した base が出ていた（harigane で最大 24.9 dB、hai で最大 22.9 dB の
  ずれ）。base が元から持っている時間方向の変化まで消していたことになる。
- 平滑化した分位関数と平滑化前の分位関数を、重み w(s) = 4s(1−s) で混ぜるようにした（`SmoothPlan.weight` / `at`、
  引数 `taper`、既定 1）。帯の質量の合計も対数で同じように混ぜる。運ぶことで生じるフレームごとの揺れは、率 0 と 1
  では 0 で、中央で最も大きいので、効きもそれに合わせる。
  - 率 0 と 1 で base / target との差は最大 0.27〜0.69 dB になり、平滑化なしの `ot_detilt` と同じ水準に戻った
    （この差は、分位関数から密度を作り直すときの離散化による）。
  - 率 0.5 では最初の版（`taper=0`）と一致する（差 0.0 dB）。これまでの率 0.5 の評価はそのまま使える。
  - `animate_transport.py` の分位点の軌跡は直線ではなく曲線で描くようにした。
- 率 0.25 / 0.5 / 0.75 で評価した（`experiments/taper_ot.py`。ダンプは `bin/ot_lab dump ... --rate 0.25` などで、
  周波数アンカーありと `--anchors time` を書き出した）。`otlab/experiment.run` に引数 `rate` を足した。
  `s1_flat` は `taper=0`、`s1_taper` は `taper=1`（どちらも σ=1）。

  | 組 | 率 | 方式 | f2_err_bark ↓ | f2_jump_ratio →1 | hi_noise_rel_db ↓ | hi_flicker_ratio →1 | jag_ratio ↓ | cpps_rel ↑ |
  |---|---|---|---|---|---|---|---|---|
  | harigane | 0.25 | 周波数アンカーあり 平均 | 0.087 | 0.82 | −1.92 | 0.90 | 0.77 | +0.17 |
  | harigane | 0.25 | `detilt` | 0.160 | 0.89 | −1.27 | 1.12 | 0.91 | −0.67 |
  | harigane | 0.25 | `s1_flat` | 0.166 | 0.40 | −1.64 | 0.84 | 0.62 | +0.26 |
  | harigane | 0.25 | `s1_taper` | 0.157 | 0.54 | −1.59 | 0.92 | 0.67 | +0.06 |
  | harigane | 0.75 | 周波数アンカーあり 平均 | 0.162 | 0.71 | −2.83 | 0.81 | 0.84 | +0.49 |
  | harigane | 0.75 | `detilt` | 0.083 | 0.71 | −1.21 | 1.24 | 0.91 | −0.47 |
  | harigane | 0.75 | `s1_flat` | 0.102 | 0.54 | −1.68 | 0.90 | 0.65 | +0.76 |
  | harigane | 0.75 | `s1_taper` | 0.095 | 0.56 | −1.61 | 0.96 | 0.69 | +0.50 |
  | hai | 0.25 | 周波数アンカーあり 平均 | 0.080 | 0.46 | −0.64 | 0.81 | 0.81 | +0.62 |
  | hai | 0.25 | `detilt` | 0.043 | 1.19 | −0.38 | 1.08 | 0.84 | +0.30 |
  | hai | 0.25 | `s1_flat` | 0.049 | 0.49 | −0.66 | 0.77 | 0.59 | +1.18 |
  | hai | 0.25 | `s1_taper` | 0.046 | 0.51 | −0.63 | 0.82 | 0.63 | +1.07 |
  | hai | 0.75 | 周波数アンカーあり 平均 | 0.086 | 0.75 | −0.72 | 0.82 | 0.81 | +0.45 |
  | hai | 0.75 | `detilt` | 0.028 | 0.82 | −0.08 | 1.12 | 0.88 | +0.00 |
  | hai | 0.75 | `s1_flat` | 0.045 | 0.71 | −0.33 | 0.77 | 0.63 | +1.02 |
  | hai | 0.75 | `s1_taper` | 0.045 | 0.73 | −0.30 | 0.84 | 0.67 | +0.88 |

  - 率 0.25 / 0.75 では平滑化の重みが 0.75 に下がるが、`s1_taper` の高域のちらつきは 0.82〜0.96 で、平滑化なし
    （1.08〜1.24）まで戻らなかった。`s1_flat`（0.77〜0.90）よりも 1 に近い。細かい凹凸も 0.63〜0.69 で、周波数
    アンカーありの平均（0.77〜0.84）より小さいまま。
  - F2 のずれは `s1_flat` と同じか小さい。F2 の飛びは `s1_flat` より 1 に近づいた（harigane 率 0.25 で 0.40 → 0.54）。
  - 高域の雑音は `s1_flat` とほぼ同じで、周波数アンカーありの平均より多いまま（harigane 率 0.75 で 1.2 dB）。
  - CPPS は `s1_flat` より少し低い（平滑化が弱いぶん）。harigane 率 0.25 では周波数アンカーありの平均を下回った。
  - MFA の尤度は、率 0.5 で包絡が同じ `s1_flat` と `s1_taper` の間でも、hai で 0.5 違った（5.08 と 5.61）。
    実行ごとの揺れがこの程度あるので、案の比較には使いにくい。

### 傾きの係数を全 bin の積分で求める（2026-12-15、ブランチ `experiment/ot-lab`、`tools/ot_lab/`）
- `spectral_trend`（`ot_detilt` / `ot_detilt_smooth` の傾き）は、dB の包絡をメル周波数の等間隔 256 点に線形補間で
  再標本化し、DCT-II をかけていた。256 点に根拠は無く、他の指標の点の数を流用しただけだった。点の数を変えて
  調べると、高域で点が粗いことが分かった。20 kHz 付近では 1 点が約 24 bin を受け持ち、細かい凹凸の山と谷の
  どちらを拾うかで係数が偏る。このため傾きは N を大きくしたときの極限から最大約 1 dB ずれていた。出力も
  N=256 と 2048 の間でフレームの RMS の平均 0.52 dB 違った（harigane 率 0.5）。違いは主に細い谷の位置のずれで、
  最大 11.5 dB だった。2048 と 8192 の差は 0.02 dB で、N を大きくすると収束する。
- ユーザーの指示で、再標本化をやめて、係数を全 bin を使った積分で求めるようにした（`trend_basis`）。範囲
  `lo_hz`〜`hi_hz` をメル周波数で 0〜1 に写した u の上で、基底 ψ_0 = 1、ψ_k = √2 cos(πku) を使う。係数
  a_k = ∫ y(u) ψ_k(u) du は、範囲の中の全 bin と範囲の両端を節点にした台形則で求める。これは N→∞ の DCT の極限に
  当たり、N=32768 の旧方式との差は最大 0.005 dB だった。点の数というパラメータは無くなった。
- 旧方式（256 点）と比べると、出力はフレームの RMS の平均で 0.43〜0.70 dB 変わった（6 通りの組と率、`detilt` と
  `s1_taper`）。`experiments/taper_ot.py` を回し直した（旧方式の結果は `.eval/ot_lab/taper_n256/` に残した）。
  `s1_taper` の指標は次のとおり（300〜5500 Hz の行）。

  | 組 | 率 | 傾き | f2_err_bark ↓ | f2_jump_ratio →1 | hi_noise_rel_db ↓ | hi_flicker_ratio →1 | jag_ratio ↓ | cpps_rel ↑ |
  |---|---|---|---|---|---|---|---|---|
  | harigane | 0.25 | 256 点 | 0.157 | 0.54 | −1.59 | 0.92 | 0.67 | +0.06 |
  | harigane | 0.25 | 積分 | 0.174 | 0.43 | −1.59 | 0.92 | 0.68 | +0.06 |
  | harigane | 0.5 | 256 点 | 0.153 | 0.76 | −2.01 | 0.87 | 0.63 | +0.73 |
  | harigane | 0.5 | 積分 | 0.149 | 0.76 | −2.01 | 0.87 | 0.63 | +0.68 |
  | harigane | 0.75 | 256 点 | 0.095 | 0.56 | −1.61 | 0.96 | 0.69 | +0.50 |
  | harigane | 0.75 | 積分 | 0.084 | 0.56 | −1.59 | 0.96 | 0.70 | +0.50 |
  | hai | 0.25 | 256 点 | 0.046 | 0.51 | −0.63 | 0.82 | 0.63 | +1.07 |
  | hai | 0.25 | 積分 | 0.044 | 0.99 | −0.63 | 0.81 | 0.64 | +1.03 |
  | hai | 0.5 | 256 点 | 0.056 | 0.46 | −0.55 | 0.76 | 0.58 | +1.25 |
  | hai | 0.5 | 積分 | 0.056 | 0.45 | −0.55 | 0.74 | 0.58 | +1.28 |
  | hai | 0.75 | 256 点 | 0.045 | 0.73 | −0.30 | 0.84 | 0.67 | +0.88 |
  | hai | 0.75 | 積分 | 0.040 | 0.73 | −0.32 | 0.81 | 0.67 | +0.90 |

  - 高域の雑音、ちらつき、細かい凹凸、CPPS はほとんど変わらない。前の節の結論（高域の雑音が周波数アンカーありの
    平均より多い）もそのまま。
  - F2 のずれは 6 通り中 4 通りで小さくなったが、harigane 率 0.25 では大きくなった（0.157 → 0.174）。
  - F2 の飛び（`f2_jump_ratio`）は、包絡が平均 0.6 dB ほど変わっただけで hai 率 0.25 で 0.51 → 0.99、harigane 率
    0.25 で 0.54 → 0.43 と大きく動いた。LPC のフォルマントの追跡がどの根を F2 に選ぶかで飛ぶためと思われる。
    この指標は小さな差の比較には使いにくい。
- 局所成分の質量の合計（`transport_band` の `ms`、`SmoothPlan.at` の `m_s`。base / target の幾何補間）は、出力に
  効いていないことが分かった。算術平均や 1 に変えても、1000 倍しても、出力の差は 1e-13 dB 以下だった。帯全体に
  かかる定数倍なので、そのあとの帯の両端の補正（dB で直線）で打ち消される。現行の C++ の OT も同じ作りになっている。
  `variants.py` に注記を入れた（`transport.py` は C++ の再現なので触っていない）。
- 指標の jag_ratio とメルケプストラム（`metrics.py`）は、今もメル周波数の等間隔 256 点に再標本化している。8 kHz
  までなので点の粗さの影響は小さいが、基準をそろえるなら同じ積分の形に変える。

### 時間方向の平滑化を、出力のビンごとにかける案と比べる（2026-12-16、ブランチ `experiment/ot-lab`、`tools/ot_lab/`）
- 分位関数の平滑化（`ot_detilt_smooth`）の副作用を調べた。base / target に平滑化だけをかけ（taper なし、σ = 1）、
  元の包絡と比べた（harigane と hai、50〜8000 Hz、有声のフレーム）。比べる相手は各ビンの dB を同じ窓と区切りで
  時間方向に平滑化したもの。フォルマントの位置（中央値のずれ 0.01〜0.05 Bark）と帯域幅（−3 dB 幅で F1 が +3%、
  F2 と F3 が +5〜10%）は、2つの方式でほぼ同じだった。違いは2つあった。
  - 深い谷（下位 10% のビン）は、分位関数では平均 +3〜+5 dB 浅くなり、ビンごとでは +0.6〜+0.9 dB だった。
    谷では分位関数が急に立ち上がり、その u の位置がフレームごとにぶれる。それを平均すると立ち上がりがなだらかに
    なり、密度が上がる。包絡に戻すときの 1/γ 乗で、dB では約 3.3 倍に効く。
  - フレーム間の変化（元との比）は、分位関数で 0.83〜0.95、ビンごとで 0.58〜0.82 だった。分位関数のほうが
    時間の動きを残す。
- ユーザーの指示で、`ot_detilt` の出力をビンごとに平滑化する案 `ot_detilt_binsmooth` を足した。窓、区切り、
  率による効きの弱め方（w(s) = 4s(1−s)）は `ot_detilt_smooth` と同じにした。各フレームのパワーの和は平滑化前に
  そろえる。`experiments/binsmooth_ot.py` で、harigane と hai を率 0.25 / 0.5 / 0.75 で、計 6 通り比べた
  （`.eval/ot_lab/binsmooth/`）。値は 6 通りの範囲（300〜5500 Hz の行）。

  | 方式 | contrast →1 | fdiff_ratio →1 | hi_flicker →1 | jag_ratio ↓ | hi_noise ↓ | cpps_rel ↑ | mfa_rel ↑ | f2_err_bark ↓ |
  |---|---|---|---|---|---|---|---|---|
  | anchor_avg | 0.86〜0.94 | 0.77〜0.92 | 0.74〜0.90 | 0.73〜0.84 | −3.50〜−0.64 | +0.17〜+0.78 | 3.36〜6.12 | 0.080〜0.173 |
  | detilt | 0.85〜0.91 | 0.96〜1.17 | 1.07〜1.25 | 0.81〜0.92 | −1.59〜−0.10 | −0.86〜+0.32 | 3.37〜5.06 | 0.031〜0.146 |
  | s1_taper（分位関数） | 0.79〜0.86 | 0.71〜0.91 | 0.74〜0.96 | 0.58〜0.70 | −2.01〜−0.32 | +0.06〜+1.28 | 3.73〜5.89 | 0.040〜0.174 |
  | b1_taper（ビンごと） | 0.82〜0.89 | 0.65〜0.77 | 0.60〜0.76 | 0.64〜0.80 | −2.05〜−0.28 | +0.84〜+1.53 | 3.30〜5.62 | 0.038〜0.154 |

  - ビンごとの平滑化は時間方向にならしすぎている。fdiff_ratio と hi_flicker が、周波数アンカーありの平均より
    小さい。分位関数のほうが 6 通りすべてで両方とも 1 に近い。
  - 凹凸（contrast）は、6 通りすべてでビンごとのほうが 1 に近い。谷が埋まる副作用の差と合う。jag_ratio は
    6 通りすべてで分位関数のほうが小さいが、谷が埋まったぶんも含まれている可能性がある。
  - CPPS は 6 通り中 5 通りでビンごとのほうが高い（差が大きいのは harigane。hai では差が 0.02 以下の組が 2 つある）。
    MFA の尤度は 6 通り中 5 通りで分位関数のほうが高い。
  - フォルマントのずれ、中間性、高域の雑音は、ほぼ同じ。
  - 指標だけではどちらが良いか決められない。聴いて比べる。

### 最適輸送（全帯域）をアプリに入れる（2026-12-22、ブランチ `experiment/ot-lab`）
- ユーザーの指示で、`tools/ot_lab` で最も良かった `ot_detilt_smooth`（gamma=0.3, order=2, sigma=1, taper=1, eps=0）を
  C++ に移し、包絡の混ぜ方の選択肢「最適輸送（全帯域）」（`EnvelopeMix::TransportFull`）として足した。これまでの
  「OT で補間」は残し、UI の名前を「最適輸送（高域のみ）」に変えた。既定は平均のまま。引数は固定で UI には出さない
  （γ と範囲のスライダーは、全帯域のときは使わない）。
- 範囲の下限はユーザーの指示でアプリの Harvest の F0 の探索範囲の下限（`AnalysisOptions::f0_floor`、40 Hz）に
  合わせた。Python の `ot_detilt` 系の既定（`variants.LO_HZ`）も 50 Hz から 40 Hz に変えた。`experiments/binsmooth_ot.py`
  を回し直すと、`s1_taper` の指標はほとんど変わらなかった（harigane 率 0.5 で contrast 0.796 → 0.797、hi_flicker
  0.867 → 0.867、jag_ratio 0.632 → 0.633）。50 Hz の結果は `.eval/ot_lab/binsmooth_lo50/` に残した。
- 中身（`envelope_transport.cpp` の `transport_envelopes_full`）は Python と同じ手順で、違いは2つある。
  - 分位関数を全フレームぶん持たず、平滑化に要る前後 3 フレームを含む 7 フレームぶんだけを使い回す。全フレームぶん
    持つと、10 秒の音声で 1 GB 近くになるため。
  - 有声・無声の区切りに使う「モーフ後の各フレームが当たる base / target の時刻」の計算を、`ot_lab.cpp` から本体の
    `morph_source_times` に移した。`ot_lab dump` もこれを使う。
- 次のことを確かめた。
  - `bin/ot_lab dump` に C++ の出力 `transport_full.npy`（と `transport_full.wav`）を足し、Python の `ot_detilt_smooth` と突き合わせた。
    harigane、hai、fhi–mis（アンカーなし）の率 0.25 / 0.5 / 0.75 の 9 通りで、差は最大 2.3e-10 dB だった。
  - アプリの `export --envelope-mix ot_full` を extra-dump つきで回した。sp は `transport_full.npy` と一致し、f0 / ap は
    Python で書き出したもの（`.eval/ot_lab/fhi_mis/export/`）と一致した。
  - 単体テストを足した（計 238 項目）。一定の包絡のトレンド、モーフ後の時刻、ずれた山が中間に運ばれること、
    パワーの和、無音と率 0 / 1 では触らないこと、モーフィング全体で凹凸が平均より強いこと、`--envelope-mix ot_full`。
  - fhi–mis（0.8 秒）を 5 本書き出すのにかかった時間は、平均で 0.89 秒、全帯域の OT で 1.21 秒（解析を含む）。
    （2026-12-22 に速くした。下の「最適輸送（全帯域）を速くする」を参照）
- 新しい選択肢は、UI のラジオボタン、`--envelope-mix ot_full`（ファイル名は `<接頭辞>_otfull_r050.wav`）、書き出しの JSON と extra-dump の
  `envelope_mix`（`transport_full`。extra-dump には固定の引数も残す）、ログにつないだ。記録に残す名前は
  `envelope_mix_name` にまとめた。
- 聴感と GUI の見た目は、ユーザーが確かめる。

### 最適輸送（全帯域）を速くする（2026-12-22、ブランチ `experiment/ot-lab`）
- GUI で全帯域を選ぶと、1 回の生成に約 290 ms かかっていた（平均は約 100 ms。fhi–mis、0.8 秒、161 フレーム）。
  増えた分の内訳は、sl = 0 / 1 の包絡を作る tcmorph の 2 回の実行が約 70 ms、`transport_envelopes_full` が約 90 ms。
  ユーザーの指示で、出力を変えない書き換えだけで速くした。
- `transport_envelopes_full` を書き換えた。
  - 時間方向の平滑化も変位補間も分位関数について線形なので、base / target の分位関数を先に率で混ぜてから平滑化する。
    平滑化の計算が半分になる。フレームごとのトレンド・局所成分・質量の合計も、率で混ぜた値だけを持つ。
  - `pow` を `exp` / `log` にまとめ、1 bin あたりの指数・対数の計算を 12 回から 6 回に減らした。
  - フレームを連続した塊に分けて、スレッドで並べて計算する。各スレッドは 7 フレームぶんの作業領域を輪のように使い回し、
    受け持ちの外のフレームも窓に入れば計算するので、スレッドの分け方で結果は変わらない。
- `morphing_channels` で、sl = 0 / 1 の tcmorph を本来の合成と同時に走らせる。tcmorph はヘッダだけのライブラリで、
  入力を読むだけで共有の状態を持たない。高域のみの OT と凹凸を戻す混ぜ方も、同じく速くなる。
- スレッドの数は `morph_worker_threads()` で、論理 CPU の数の半分を 1〜4 に収めたもの（ユーザーの指示）。半分にするのは、
  GUI の描画と音声の再生に CPU を残すため。上限を 4 にしたのは、輸送の本体が 4 スレッドで 13.8 ms、8 スレッドで 11.8 ms と、
  4 を超えてもほとんど速くならなかったため。tcmorph は、スレッドが 3 以上なら 3 回を同時に、2 なら本来の合成と sl = 0 の
  2 回を同時に走らせ、1 なら順に走らせる。`FullTransportOptions::threads` で数を指定することもできる（単体テスト用）。
- 次のことを確かめた。
  - 輸送の本体は 86 ms から 14 ms になった（このマシンは論理 CPU が 16 なので 4 スレッド）。1 スレッドでも 42 ms。
  - `export --count 11` の時間は、平均 1.25 秒、高域のみ 1.91 → 1.44 秒、全帯域 2.71 → 1.50 秒（解析を含む）。
  - GUI（Xvfb の上）での 1 回の生成は、平均 約 80 ms、高域のみ 約 120〜145 ms、全帯域 約 120〜130 ms。
  - Python の `ot_detilt_smooth` との差は、前回と同じ 9 通りで最大 2.3e-10 dB。変えたフレームの数も同じ。
  - fhi–mis を 5 本書き出した WAV は、前の書き出し（`.eval/ot_lab/fhi_mis/app_export/`）と 1 サンプルも違わなかった。
  - 単体テストに、スレッドの数を 1〜4 に変えても結果がビット単位で同じことを足した（計 239 項目）。
- 分位関数の点の数（nu）を減らす案も測ったが、8192 点で最大 0.55 dB、4096 点で最大 2.3 dB 変わるので、採らなかった。

### OT 由来の周波数アンカーを削除（2026-12-22、ブランチ `experiment/ot-lab`）
- ユーザーの指示で、試作の「OT 周波数アンカー（試作）」を削除した。2026-09-27 に試作し、ユーザーが聴いて従来法に対する
  優位性をあまり感じられなかったもの。包絡を OT で補間する2つの混ぜ方（高域のみ・全帯域）は残っている。
- 消したもの: `src/ot_anchors.hpp` / `.cpp`、アライメントタブの左パネルの折りたたみ（`draw_ot_anchor_controls` と、
  それだけが使っていた `row_label`）、`speech_controller` の `ot_anchors_ready` / `ot_would_rerun` /
  `ot_replaced_freq_count` / `run_ot_freq_anchors`、`App::ot`（`OtState`）、単体テストの `test_ot_anchors`（14 項目。
  計 225 項目になった）。
- `test_restore_contrast` と `test_envelope_transport` は、`static constexpr` にする理由を `test_ot_anchors` のコメントで
  説明していたので、その説明を `test_restore_contrast` に移した。
- セッションの形式は変わらない（OT 周波数アンカーの設定はセッションに保存していなかった）。この機能で作った周波数
  アンカーは、ふつうの周波数アンカーとしてセッションに入っているので、そのまま読める。

### 書き起こしのガイドラインを決め、辞書に無い語を補う（2026-12-22、ブランチ `feature/mfa-oov`）
ユーザーの相談で、MFA が書き起こしをどう処理するかを調べ、`<unk>` / `spn` を防ぐ方針を決めた。

- MFA 3.4.2 の処理（`montreal_forced_aligner/tokenization/japanese.py`）を調べて、次のことが分かった。
  - 書き起こしは sudachi（SplitMode.B、MFA 同梱の利用者辞書）で分け、字面（`surface()`）を語にする。動詞と助動詞、
    数詞と助数詞などは MFA 独自の規則で1語にまとめる。補助記号は捨て、小文字にする。
  - 語は辞書の見出しと完全一致で引く。無ければ `<unk>` になり、音素は `spn` の1区間になる。sudachi の読み
    （カタカナ）は G2P モデルを渡したときだけ使われる。
  - 辞書に無くなりやすいのは、活用が重なった形（見てなかった）、数字の付いた語（3時、5センチメートル）、英字の略語、
    新しい複合語（スカイツリー）、長音の表記ゆれ（すごーい、センチメ-トル）、半角カナ、「ゔ」。半角スペースは前後の語を
    「_」でつなぐ。`[ ]` `< >` で囲んだ語は `spn` になる。ひらがなの後ろの「ー」と、小書きのかなだけの語は、気づかないうちに捨てられる。
  - 「は」「へ」は辞書に /wa/ /ha/（確率 0.99 / 0.01）の2行があり、事前確率と音響で選ばれる（文法は見ない）。
- ガイドライン（README「書き起こしの書き方」と、書き起こし欄のツールチップ）: 全角のひらがな・カタカナ・句読点・中黒・
  長音符だけで書く、漢字と数字はひらがなに開く、長いひらがなは語の切れ目に句読点か中黒、カタカナ語と外来語の音は
  カタカナ、略語はカタカナで1字ずつ中黒で区切る、「ー」はカタカナ語の中だけ。30 文ほどで試し、かなだけにすると
  数字の読み違いと漢字の読みの曖昧さ（「行か」の /ゆか/ /いか/、「毒針」の /どくしん/）が消えることを確かめた。
  代わりに words の層の切れ目が不自然になり、まれに「は」の読みが変わる（「ははははなをみた」→ /ははは/）。
- 辞書に無い語を補う処理（`speech_tools.py` の `build_dictionary` / `supplement_dictionary`）: 絞り込んだ辞書を作ったあと、
  MFA と同じ単語分割で書き起こしを語に分け、辞書に無い語を、辞書の語の並び（区切りの数が最少）に分ける。各部分の
  発音を確率の積の高い順に最大 16 通り組み合わせて、一時辞書に足す（確率は書かないので、どれを使うかは MFA が音響で
  選ぶ）。分けた部分は書き起こしの部分文字列なので、絞り込んだ辞書だけを見ればよい。試した範囲では、活用形・くだけた
  言い方・複合語・外来語はすべて正しい発音になった。境目で音が変わる語（1回 → イッカイ、連濁）と、数字を含む語は
  補えない（数字は辞書に無いので分けられず、警告になる）。
- 単語分割は MFA を import する必要があり、MFA は Kaldi などの DLL を読むので、MFA と同じ conda 環境の PATH を通した
  子プロセス（`speech_tools.py --tokenize`、書き起こしはファイルで渡す）で行う。1 回あたり約 1.5 秒増える。単語分割が
  失敗しても整列は続け、警告を出す。
- 警告（`check_guideline` と、補えなかった語）: ガイドラインに無い文字、ひらがなの後ろの「ー」、補えなかった語を、
  該当する文（句点などで区切ったもの）を添えて返す。align の応答に `notes`（補った語）と `warnings` を足し、
  `Segmentation` に持たせた。GUI はログに「書き起こし: …」「警告: …」と出す（base / target で同じなので最初の1本の分だけ）。
  `auto-anchors` は `notes` をログに、`warnings` を最後の警告に出す。MFA が失敗したときは、エラーにも警告を添える。
- ユーザーの指示で、区切りなしに続くかなにも警告を出す。ひらがなとカタカナを別々に数え、12 字以上続いたら、その部分を
  添えて読点か中黒を入れるよう促す（`LONG_HIRAGANA` / `LONG_KATAKANA`）。カタカナ語は1語でも 9 字ほどある
  （ディープラーニング）ので、カタカナもひらがなと同じ 12 字にした。「にわにはにわにわとりがいる」（13 字）は警告になり、
  「おはようございます、きょうはさむいですね」「コミュニケーション」はならない。ユーザーの指示で、警告の文は
  「入れてください」ではなく「入れることを検討してください」と勧める形にした。
- ot_lab の MFA 指標（`tools/ot_lab/otlab/mfa.py`）も同じ辞書の作り方にした。
- `はい` / `スカイツリー` を `hai1.wav` に整列し、スカイツリーが words の層で1語、音素が s k a i ts ɨ ɾʲ iː になることを
  確かめた。`auto-anchors --transcript "はい!"` で警告が出ることと、ctest（core / speech_tools）が通ることも確かめた。
  GUI の見た目は確かめていない。

### GLFW から SDL3 への移行（2026-12-22、ブランチ `feature/sdl3`）
Linux（Wayland + fcitx5）で書き起こしに日本語を入力できなかったので、ウィンドウのライブラリを GLFW 3.4 から SDL3 3.4.12 に替えた。

- 移行の前に入力欄だけの試作を作り、X11 と Wayland でユーザーが打ち比べた。

  | | X11（XWayland） | Wayland |
  |---|---|---|
  | 短い文の確定 | 入る | 入る |
  | 長い文を一度に確定 | 消える（46 バイトまでは入った） | 入る（166 バイトで確認） |
  | 変換中の文字 | 出なかった | アプリが描けば出る |

  - X11 で消えるのは、SDL が確定した文字を 64 バイトのバッファで受け取り、あふれたときの処理が無いため
    （`X11_HandleKeyEvent`）。63 バイト（かなで 21 文字）を超えると捨てられる。SDL の main ブランチでも同じ。
  - SDL の既定では、コンポジタが fifo-v1 に対応していないと X11 になる。GNOME 46 がこれに当たる。
- そこで Linux では Wayland を優先し、使えなければ X11 にする（`choose_video_driver`）。環境変数 `SDL_VIDEO_DRIVER` で変えられる。
  どちらで動いているかは起動時のログの「ウィンドウ:」に出る。
- 変換中の文字は ImGui の SDL3 用バックエンドが入力欄に渡さないので、`AppWindow::draw_preedit` が入力位置に重ねて描く。
  変換の対象の文節には色を付け、画面の幅より長い文字は折り返す。
- SDL3 に替える前に、GLFW のままウィンドウの処理を `app_window.*`、フォントの読み込みを `fonts.*` に分けた。`main.cpp` に残るのは、引数の処理と
  メインループの呼び出し。仮想画面で2つのタブを撮り、分ける前と全画素が一致することを確かめた。
- 拡大表示の画面でもぼやけないよう、画面の画素数で描く（`SDL_WINDOW_HIGH_PIXEL_DENSITY`）。
- ウィンドウのアイコンは 64px を渡す。SDL は X11 と Windows で1枚しか使わないので、Windows では設定せず、実行ファイルの
  アイコン（全サイズ入り）に任せる。
- `app.cpp` で自前定義していた `GL_CLAMP_TO_EDGE` は `SDL_opengl.h` にあるので消した。
- `vcpkg.json` に `dbus` を書き、既定の機能（systemd 対応）を切っている。書かないと `libsystemd` や `libxcrypt` などもビルドされ、
  CI の Linux は `libxcrypt` に要る autoconf が無くて落ちた。SDL は D-Bus のヘッダーだけを使い、本体は実行時に読み込むので影響しない。
- 確かめたこと: 仮想画面（X11）で、アンカーの追加、時間と周波数の拡大、中ドラッグをして、移行の前と同じ画面になった
  （違うのはログの秒数と、足した行だけ）。Wayland でも起動した。core_test はすべて成功。
- Linux の配布物を動かせる環境を Ubuntu 22.04 以降にした。それまでは CI の `ubuntu-latest` が 26.04 に切り替わっていて、
  `main` と、当時公開していた v26.11.19 の配布物も Ubuntu 24.04 では `GLIBC_2.43 not found` で起動しなかった。
  - 方針: `build.yml` の Linux は標準サポートの残っているいちばん古い LTS に固定する。22.04 の標準サポートは 2027年4月ごろに
    切れるので、そのときに 24.04 へ上げ、README の動作環境も直す。
  - CI で、できた配布物を素の Ubuntu 22.04 / 24.04 / 26.04 のコンテナで起動する。
  - 本体は `libOpenGL.so.0` ではなく `libGL.so.1` にリンクする（`OpenGL_GL_PREFERENCE LEGACY`）。前者のパッケージは 26.04 の
    デスクトップには最初からは入っていない。
  - `libdecor` は 22.04 のデスクトップには最初からは入っていない。GNOME で無いときは、枠の無いウィンドウになるのを避けて X11 で動かし、
    ログで知らせる（`wayland_has_frame`）。
- Windows は CI でビルドできた。実行ファイルは SDL の DLL を必要とせず、アイコンは7サイズ入っている。
- Windows の実機では、ユーザーが CI の配布物で動作を確かめ、問題は見つからなかった。
- まだ確かめていないこと: 拡大表示の画面、Ubuntu 22.04 と 26.04 の実際のデスクトップでの動作。

### リファクタリング: モーフィングの画面まわり（2026-12-22、ブランチ `refactor/morph-ui`）
`MorphState` に状態と処理が集まっていたので分けた。画面の見た目と操作は変えていない。

- **非同期の計算を `MorphJob` に分けた**（`src/morph_job.*`、コア側）。実行中・やり直し・再生の予約・音声の世代の状態を中に持ち、
  外からは `request`（頼む）、`invalidate`（音声が差し替わった）、`poll`（結果を受け取る）だけで使う。
  - 計算の関数を差し替えられるので、要求が続いたときのまとめ方、再生の対象、音声を差し替えたときの扱いを単体テストで確かめられる。
  - ついでに直したこと: 生成のログに出す混ぜ方を、受け取った時点の画面の設定ではなく、その結果を作ったときの設定にした。
    音声を読み込む前に「離したら再生」でスライダーを離しても、再生の予約が残らないようにした。
- **連続書き出しを分けた**。状態は `MorphState` から `BatchState`（`App::batch`）へ、処理は `batch_controller.*` へ、ダイアログは
  `ui_batch.*` へ移した。`ui_morph.cpp` は 551 行から 305 行になった。軸の表示名は1か所（`ui_common.hpp` の `kMorphAxisLabels`）にまとめた。
- **スペクトログラムの画素の計算を分けた**（`src/heatmap.*`、コア側）。ERB 等間隔への引き直し、dB への変換、色付けを、GL を使わずに
  単体テストできる。`app.cpp` に残したのは、カラーマップの用意と GL への転送。`analysis.cpp` にあった dB の範囲の計算も共通にした。
- 確かめたこと: 変更の前後の実行ファイルを仮想画面で同じように操作し、アライメントのタブ、3つの混ぜ方での生成、軸ごとの率の画面が
  一致した（文字の縁の数画素は、同じ実行ファイルでも実行ごとに変わる）。画面から行った連続書き出しの WAV と JSON はバイト単位で一致し、
  途中での中止も同じ動きだった。core_test は成功し、ThreadSanitizer を付けても警告は出なかった。

### 版を 26.12.22 に更新（2026-12-22）
- 最適輸送（全帯域）、書き起こしの辞書に無い語を補う処理、SDL3 への移行（Linux での日本語入力、Ubuntu 22.04 以降への対応）、
  モーフィングの画面まわりのリファクタリングを入れた版を `v26.12.22` としてリリース。新しい日付の版なので接尾辞は空のまま。

## MATLAB版との差分

※ **旧・自前実装についての比較**。現在は tcmorph（MATLAB 版の移植、丸め誤差レベルで一致を
検証済み）を使っているため、この節は履歴として残している。tcmorph と MATLAB の差分は
`tcmorph/docs/porting-notes.md`、2つのエンジンの違いは `tcmorph/docs/engines.md` を参照。

`generalizedTCmorphing.m` を精読して現状実装と比較した結果（2026-07-21）。

**一致している点**
- 時間軸: セグメント長の重み付き幾何平均（log 補間）＋ cumsum。
- フレーム周期 5ms、時間の逆写像はアンカー間で区分線形。
- スペクトルの合成は log 領域の重み補間（幾何平均）→ exp。
- 周波数ワープの時間方向補間（左右アンカーを区間内で補間）。← 今回対応。
- 正規化/プリエンファシス/ゲイン補正なし。

**MATLAB に合わせて対応済み（2026-07-21）**
1. ✅ **周波数軸を log 周波数化**（`build_freq_warp`）。アンカー位置を幾何平均、逆写像も log 周波数で線形。
2. ✅ **sp/ap の補間を log 領域に**（`sample_log`）。log 値を時間・周波数とも bilinear 補間。
3. ✅ **非周期性(ap)の合成を log 領域に**（clamp `[1e-5,1]`→log→重み→exp）。
4. ✅ **F0**: 時間補間を log 線形に、voicing 閾値を **0.99** に（VUV を線形補間して重み和→閾値）。

**未対応（スコープ差／軽微）**
5. **多オブジェクト＋軸別重みベクトル**: MATLAB は N ソース各々に軸別重み。現状は 2 ソース＋
   `(1-r, r)`（機能的にはその部分集合）。
6. 境界: MATLAB は線形 extrap／現状は端クランプ（軽微）。

### 動作ログ領域（`log.cpp` / `ui.cpp`）
- グローバルな `applog`（`add`/`lines`/`clear`、`[HH:MM:SS]` 付き）を導入。
- `Track::status`・`App::session_status`・`App::morph_status` を廃止し、読み込み/再生/セッション/
  モーフィングの結果はすべて `applog::add` に集約（各パネルの個別ステータス表示は撤去）。
- レイアウトを `draw_root` に集約し縦 **8:2**（上=操作/表示 左1:右4、下=ログ）。ログは横スクロール可、
  最下部にいるとき自動追従。`ui.hpp` の公開は `draw_root` のみ。`main.cpp` は `draw_root(app)` を呼ぶだけ。

## ビルド / 実行

```sh
export VCPKG_ROOT="$HOME/.local/vcpkg"
cmake --preset vcpkg      # 初回は依存インストールで数分
cmake --build build
./bin/morphingAlignerCpp
```

- Linux でビルドするには、SDL3 のために次のパッケージが要る（CI の `build.yml` と同じ）。`libdecor-0-dev` が無くてもビルドは
  通るが、GNOME の Wayland でウィンドウの枠が出ない。
  ```sh
  sudo apt install xorg-dev libgl-dev libopengl-dev libwayland-dev libxkbcommon-dev libegl-dev \
      libdecor-0-dev libibus-1.0-dev libasound2-dev pkg-config
  ```
- 実行時に `font/` と `licenses/` を相対パス（カレント起動と bin/ 起動の2候補）で開くので、
  リポジトリ直下（または配布物のルート）から起動する。
- Windows 機（開発機の1台）では `VCPKG_ROOT=C:\Users\skanno\.vcpkg`。既存の `build/` は
  Visual Studio ジェネレータで構成されており、出力は `bin/Release/`（CI は Ninja で `bin/` 直下）。

### Python ツールの環境（`./.env`）
フォルマント・音素セグメンテーションに使う。無くてもアプリは動く（「音声解析」欄が「未セットアップ」になる）。
リポジトリのルートでもインストールスクリプトで作れる（利用者と同じ手順。conda 系ツールが PATH に要る）。
```sh
install-win.bat          # Windows（-Yes で非対話）
./install.sh             # Linux（-y で非対話）
./.env/python python/speech_tools.py --check    # 確認だけ（Linux は ./.env/bin/python）
```
- 定義は `python/environment.yml`。版を変えたら `--check` と CI（ci.yml）で確かめる。
- テスト: `cmake -DMORPHALIGNER_BUILD_TESTS=ON ...` でビルドし、ルートで `bin/core_test`（単体）と
  `bin/speech_tools_test`（結合。`.env` が要る）、または `ctest`。
- **sudachi の版は固定**: sudachipy 0.7 は MFA 付属の char.def（`NOOOVBOW2`）を読めず、
  sudachipy 0.6.11 は sudachidict-core 20260723 以降の辞書（ヘッダ版が新しい）を読めない。
  0.6.11 ＋ 20260428 で動作確認済み（MFA 3.4.2）。
- micromamba 環境を activate せずに python.exe を直接起動すると MFA が `libsndfile.dll` を
  読めずに落ちる。スクリプトが子プロセスの PATH に環境の `Library/bin` などを足して対処している。
- 別の場所の環境を使うときは環境変数 `MORPHALIGNER_PYTHON` に python のパスを入れる。

### リリース手順
1. `CMakeLists.txt` の `project(... VERSION x.y.z)` と `APP_VERSION_SUFFIX` を更新してコミット
   （新しい日付の版では接尾辞を `""` に戻す。同日の出し直しは `"a"`, `"b"`, ... でタグは `v26.09.25a` の形）。
2. `git tag vx.y.z<接尾辞> && git push origin vx.y.z<接尾辞>`（タグとアプリの版が食い違うとリリースが止まる）。
3. `release.yml` が両環境をビルドし、GitHub リリースを作成（同じタグの再実行は差し替え）。

## 既知の制約・メモ

- **Linux の GUI は仮想画面で確認できる**（2026-12-22）。Xvfb で `SDL_VIDEO_DRIVER=x11` を付けて起動し、xdotool で操作して
  `import -window root` で撮る。`xdotool click` は押す時間が短すぎて ImGui が拾わないことがあるので、`mousedown` と `mouseup` の
  間を空ける。日本語入力と Wayland での見た目は、ユーザーが実際の画面で確認する。
- ビルド/起動の検証は「数秒起動してstderrにエラーが出ないこと」で代替している。
- ヘッドレス検証用の素材は `.test/`（`hai1.wav`, `hai2.wav`, `test_session.json`）。`.gitignore` 対象なので
  マシン間では手で同期する（リポジトリには入らない）。
- base/target の fs 不一致は未対応（エラーで止める。リサンプリングなし）。
- GNOME の Wayland では `SDL_SetWindowIcon` が効かない。タスクバーのアイコンにはデスクトップエントリの登録が要る。
- 書き起こしは base/target 共通なので、別の文を読んだ2音声には音素アライメントを使えない。
- 環境を手で作った場合（定義のハッシュの印が無い）、インストールスクリプトは「今の定義で作られたもの
  ではない」として作り直しを確認してくる（開発用の .env も同様）。
- 音声解析の環境の確認（起動時）は、PC を起動して最初の1回は MFA の読み込みで 50 秒ほどかかることが
  ある（2回目以降は数秒）。`--align` はこれが済むまで待つ。
- MFA は1発話でも約 20 秒かかる（大半は MFA の起動とモデル展開）。書き起こしが音声と合わない、
  または辞書に無い語（`spn` になる）があると区間がずれる（2026-12-22 から、辞書に無い語は辞書の語の並びに分けて補い、
  補えなければ警告を出す。数字を含む語と、境目で音が変わる語は補えない）。フォルマント・音素セグメンテーションの
  結果は音声を読み直すと消え、セッションにも保存しない（書き起こしだけ保存する）。
- **Linux の X11 では、長い日本語を一度に確定すると消える**（63 バイトを超えたとき。SDL 3.4.12 の制限）。Wayland を使えない
  環境では、短く区切って確定するか、ほかのアプリで書いた文を Ctrl+V で貼る。
- Windows の GUI 自動確認: 実マウスの操作は前面の別ウィンドウを誤操作しうるので使わない。
  `PostMessage` のクリックは実カーソルが窓外だと GLFW がカーソル離脱として扱い効かない。
  撮影だけなら `PrintWindow`（PW_RENDERFULLCONTENT）で隠れていても撮れる。

## 注意点（fragile）

- **周波数軸の手組み入力処理**（`ui_align.cpp` の `FIXME(freq-axis-input)` ブロック）:
  ホイールは X 専用ズームにするため Y 軸を `Lock` し、Y の表示範囲は `tr.y_min/y_max` に
  自前で保持して毎フレーム `SetupAxisLimits(Always)` で再適用している。ImPlot の軸状態を
  複製しているため壊れやすい（`IsPlotHovered` ゲートが2段プロット間のドラッグ跨ぎで誤作動、
  Lock 解除や Y 軸追加でデシンク等）。拡張時は自前処理を伸ばさず ImPlot に軸を任せる方向で。
  Ctrl+ホイールの Y ズームもこのブロックに乗っている。
- **周波数アンカーの並べ替え**: モーフィング時に base_f 順へ並べ替えるため、逆転したアンカーは
  tcmorph 単体と結果が変わる（UI に順序の概念がないための意図的な仕様）。
- **描画リストの頂点数**: base/target の2段は同じ子ウィンドウに描くので頂点が積み上がる。OpenGL が
  3.2 未満（起動ログで「頂点オフセット: 無効」）だと 65536 頂点を超えた分が欠ける。点やマーカーを
  大量に描く機能を足すときは、塗りのみのマーカーにする・間引く等で頂点数を意識すること。
- **手元でビルドしたものが動いても、配布物が動くとは限らない**: ビルドした環境の glibc より古い環境では起動しない。CI の
  コンテナでの起動確認を外さないこと。
- **リリースは ci の結果を待たない**: `release.yml` はコアの単体テストを実行する（2026-11-16 から）が、
  Sanitizer のジョブと音声解析の結合テストは `ci.yml` にしかない。タグを打つ前に、そのコミットの ci が通っているかを
  確かめること（v26.11.16 は ci が落ちたままリリースされた）。
- **ブランチは ci を確かめてからマージする**: ci は push ごとにブランチでも走る。マージの前に、そのブランチの ci が
  通っているかを確かめること（2026-11-17、試作のブランチの Windows のビルドが落ちたままマージした）。

## 次にやること

- 再生の停止/一時停止・再生位置バー（現状は `play_oneshot` / `play_pcm` で頭から再生のみ）。
- アンカーの整列/ソートや、アンカー編集の Undo。
- base/target の fs 不一致への対応（リサンプリング）。
- 拡大時の見た目調整（`GL_LINEAR` ↔ `GL_NEAREST`）。
- Windows 版の実機確認（CI ビルド・.ico 埋め込み・フォント/ライセンスの表示）。
- ASCII 以外を含むパスで音素アライメントが実際に失敗するかの確認（今は警告を出すだけ）。
- 辞書に無い語を補う処理（2026-12-22）を、録音のある文で確かめる（補った語の区間と音素が正しいか）。
- 音素セグメンテーションの活用: 境界をスペクトログラムにも薄く重ねる、ホバー中の区間を
  スペクトログラム側で強調する、など。
- アンカー自動生成の改良: 音素数が違うときの対応づけ（ラベルの編集距離で揃える等）、
  使うフォルマントの選択（F4 は不安定なことがある）、無声区間の扱い。
- フォルマント/セグメンテーション結果のセッション保存（再計算を省く）。
- `export` / `auto-anchors` の拡張: 1本だけの書き出し（任意の率）、複数のペアの一括処理、最大フォルマントを base / target で
  別々に指定する（今は GUI と同じく共通）、MFA を使う結合テスト（CI に使える音声を用意する必要がある）。
- 包絡の OT の改良（`tools/ot_lab/` で試す）。有望な案は `morphaligner_core` に移し、Python の出力を正解として単体テストで照合する。
  （2026-12-22 に `ot_detilt_smooth` を「最適輸送（全帯域）」として移した。聴感の確認が残っている）
- CI に ThreadSanitizer を足す（GUI のジョブ（`JobQueue`・非同期のモーフィング・音声解析のジョブ）を GUI から
  切り離してテストできるようになってから。今は `core_test` で通るスレッドの処理が `auto-anchors` と `export` の2か所だけ）。
- 済: 時間アンカーの個別削除（右クリック）、対応線、周波数アンカー、モーフィング本体（tcmorph）、
  フォルマント表示・音素セグメンテーション（Python 連携）、アンカー自動生成、`batch` の整理（2026-11-17）、`export` での包絡の混ぜ方（2026-11-18）。
