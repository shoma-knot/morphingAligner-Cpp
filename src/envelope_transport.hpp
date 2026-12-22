#pragma once

/// @file envelope_transport.hpp
/// @brief スペクトル包絡を 1次元の最適輸送（変位補間）で混ぜる（試作。MorphPostOptions の OT で補間）。
///
/// tcmorph は、アンカーで同じ周波数軸に揃えた base/target の包絡を dB で線形に平均するので、山の位置
/// が少しでも残ってずれていると、山が低く広くなる。ここでは平均の代わりに、揃えた2つの包絡の間で
/// 質量を「運ぶ」補間（displacement interpolation）をする。ずれた山は、平らな2つの山ではなく、中間の
/// 位置の1つの山になる。
///
/// - 質量はパワーを gamma 乗で圧縮したもの。運ぶのは、base 側の帯と target 側の対応する帯の間だけ。
///   帯は周波数アンカーの構造ごとに1つで、端は隣り合う構造の中間（谷のあたり）。各構造が揃えた後の
///   包絡のどこにあるかは tcmorph と同じ計算で求める。時間アンカーの時刻では base/target で同じ位置に
///   重なるが、その間のフレームでは tcmorph が両側のワープを別々に線形補間するので、同じ構造でも
///   base 側と target 側で位置がずれる。そのため帯の端は側ごとに持ち、補間後の帯はその間（率で線形
///   補間した位置）になる。フォルマントの山は1つの塊のまま、対応する山へ運ばれる（帯をまたいで質量が
///   流れない）。
/// - 帯の中の質量の合計は、base/target の値を率で幾何補間する。帯の両端の値は、端に当たる base 側と
///   target 側の値の幾何補間に合わせる（dB で直線の補正を足す）。隣の帯とは同じ端を共有するので境目で
///   段差ができず、範囲の両端では tcmorph の平均と一致するので範囲の外ともつながる。
/// - 範囲（lo_hz〜hi_hz）の外の形と、無音に近いフレームは tcmorph の平均のまま。
///
/// 周波数軸の目盛りは tcmorph の中間の軸に合わせる（bin b が b * fs / (2 * nbin) Hz。WORLD の
/// b * fs / fft_size とは 1 bin の幅がわずかに違う）。GUI 非依存。

#include <vector>

#include <Eigen/Core>

#include "morphing.hpp"    // AnchorMatrices / MorphRates

// 1つの帯の変位補間。ref / tgt は同じ格子に揃えた1フレームの包絡（線形パワー、n 点）、[a_ref, b_ref] と
// [a_tgt, b_tgt] は対応する帯（bin の単位の実数。0 <= a < b <= n-1）。補間後の帯
// [(1-s) a_ref + s a_tgt, (1-s) b_ref + s b_tgt] の内側の bin の out を書き換える（外側と、ちょうど帯の端に
// 当たる bin は触らない）。s は率（0 = ref, 1 = tgt）。質量が 0 の帯は何もしない（単体テスト用に公開）。
void transport_band(const double* ref, const double* tgt, double* out, int n, double a_ref, double b_ref, double a_tgt,
                    double b_tgt, double s, double gamma);

// tcmorph が1つの時間アンカーで、中間の周波数軸に置く周波数アンカーの位置 [Hz]（昇順）。ref_hz / tgt_hz は
// base / target 側の周波数アンカー（同じ本数、base 側の昇順）。アンカーの間隔（対数周波数）を fx の率で
// 幾何補間して積み上げる（tcmorph の word_tv2w_morphing.hpp と同じ式）。間隔が正でない（target 側が
// 逆転している）ときは空を返す（単体テスト用に公開）。
std::vector<double> morph_axis_freq_anchors(const std::vector<double>& ref_hz, const std::vector<double>& tgt_hz,
                                            double fx, double fs);

struct TransportStats {
    int    frames  = 0;      // OT で補間したフレーム数
    double bands   = 0.0;    // そのフレームの帯の数の平均
    int    skipped = 0;      // 周波数アンカーの逆転などで帯を決められず、平均のままにしたフレーム数
};

// 1フレームで運ぶ1つの帯（bin の単位の実数）。base 側 [a_ref, b_ref] と target 側 [a_tgt, b_tgt] が対応する。
struct TransportBand {
    double a_ref = 0.0, b_ref = 0.0, a_tgt = 0.0, b_tgt = 0.0;
};

// 1フレームの帯の決まり方。
enum class FrameBandsState {
    Silent,     // 無音に近い（最大のフレームより 40 dB 以上小さい）。運ばない
    Skipped,    // 周波数アンカーの逆転などで帯を決められない。運ばない（TransportStats::skipped に数える）
    NoBand,     // 帯を決めたが、どれも狭すぎて運ぶ帯が無い。運ばない
    Bands,      // bands の帯を運ぶ
};

struct FrameBands {
    FrameBandsState            state = FrameBandsState::Silent;
    std::vector<TransportBand> bands;
};

// transport_envelopes が各フレームで運ぶ帯を決める（引数は transport_envelopes と同じ。gamma は使わない）。
// mix は無音のフレームを見分けるためだけに読む。入力の形が合わない、時間アンカーの順序が逆、などで
// 何も運べないときは空を返す。実験用のツール（tools/ot_lab）が、帯を書き出すために使う。
std::vector<FrameBands> plan_transport_bands(const Eigen::MatrixXd& mix, const Eigen::MatrixXd& ref,
                                             const Eigen::MatrixXd& tgt, const AnchorMatrices& am, double end_ref,
                                             double end_tgt, double frame_s, const MorphRates& rate, int fs,
                                             double lo_hz, double hi_hz);

// 包絡を OT で混ぜる（MorphPostOptions の OT で補間の中身）。mix は tcmorph が混ぜた包絡で、これを
// 書き換える。ref / tgt は同じ格子に揃えた base / target の包絡（sl = 0 / 1 で合成したもの）。
// am はモーフィングに使ったアンカー、end_ref / end_tgt は base / target の最終フレーム時刻 [s]、
// frame_s はフレーム周期 [s]（いずれも tcmorph がモーフ後の時間軸を作るのに使う値）。
// 各フレームのパワーの和は mix のまま（聴き比べが音量に引きずられないように）。
// lo_hz〜hi_hz は運ぶ範囲（hi_hz はナイキスト周波数で切り詰める）。範囲の外は形を変えない（フレームの
// パワーを戻すための一律の倍率だけ）。帯は plan_transport_bands で決め、各帯を transport_band で運ぶ。
TransportStats transport_envelopes(Eigen::MatrixXd& mix, const Eigen::MatrixXd& ref, const Eigen::MatrixXd& tgt,
                                   const AnchorMatrices& am, double end_ref, double end_tgt, double frame_s,
                                   const MorphRates& rate, int fs, double gamma, double lo_hz, double hi_hz);

// ── 最適輸送（全帯域）（EnvelopeMix::TransportFull、2026-12-22）──
// tools/ot_lab の ot_detilt_smooth（gamma=0.3, order=2, sigma=1, taper=1, eps=0）を移したもの。Python の
// 実装（tools/ot_lab/otlab/variants.py）が参照の実装で、bin/ot_lab dump が書く ot_full.npy と突き合わせる。
//   1. 揃えた base / target の dB 包絡から、大まかな形（トレンド）を引く。トレンドは、範囲をメル周波数で 0〜1 に
//      写した u の上の余弦級数 ψ_0 = 1、ψ_k = √2 cos(πku) の 0〜order 次。係数は全 bin の台形則で求める。
//   2. 残り（局所成分。包絡 ÷ トレンド）を gamma 乗した質量を、範囲全体を1つの帯として変位補間する。
//      分位関数は全フレームで共通の u の格子（nu 点）で引き、時間方向にガウス窓（標準偏差 sigma フレーム、
//      ±3σ）で平均する（1次元の Wasserstein の重心。山の位置を前後のフレームでそろえ、フレームごとのちらつきを
//      抑える）。無音のフレームと、base / target の両方で有声かどうかが変わる所はまたがない。平滑化の効きは
//      率 s で w(s) = 4s(1−s) に弱める（s = 0 / 1 で base / target に戻る）。
//   3. 補間した分布から密度を作り直し、範囲の両端を局所成分の幾何補間に合わせて（dB で直線の補正）、トレンドの
//      線形補間（dB）を掛け戻す。各フレームのパワーの和は平均のまま。
// 周波数アンカーは使わない（tcmorph が揃えた後の包絡をそのまま運ぶ）。
struct FullTransportOptions {
    double gamma = 0.3;    // 質量 = 局所成分^gamma
    int    order = 2;      // トレンドの次数
    // 範囲 [Hz]。下限はアプリの Harvest の F0 の探索範囲の下限（AnalysisOptions::f0_floor、40 Hz）に合わせる
    // （ユーザーの指示）。上限はナイキスト周波数で切り詰める。
    double lo_hz = AnalysisOptions {}.f0_floor;
    double hi_hz = 1e9;
    double sigma = 1.0;      // 時間方向の平滑化の標準偏差 [フレーム]（0 なら平滑化しない）
    bool   taper = true;     // 平滑化の効きを w(s) = 4s(1−s) で弱める
    int    nu    = 32768;    // 分位関数を引く u の格子の点の数
    int    threads = 0;      // フレームを分けて計算するスレッドの数（0 なら morph_worker_threads()。結果は変わらない）
};

// モーフィングの計算に使うスレッドの数。論理 CPU の数の半分（GUI の描画と音声の再生に CPU を残すため）を、
// 1〜4 に収める（4 を超えてもほとんど速くならなかった）。
int morph_worker_threads();

struct FullTransportStats {
    int frames = 0;    // 補間したフレーム数
};

// 包絡のトレンド [dB]（(n_bins, n_frames)）。sp は (n_bins, n_frames) の線形パワー、bin b の周波数は
// b * fs / (2 * n_bins)（tcmorph の中間の軸）。lo_hz〜hi_hz の外は範囲の端の値で延ばす（単体テスト用に公開）。
Eigen::MatrixXd spectral_trend_db(const Eigen::MatrixXd& sp, int fs, int order, double lo_hz, double hi_hz);

// モーフ後の各フレーム（時刻 j * frame_s）が、base / target のどの時刻に当たるか [s]（n_frames 行 2 列。
// 0 列目が base、1 列目が target）。tcmorph と同じく、時間アンカーの区間の長さを tx で幾何補間して積み上げ、
// 区間の中は線形。時間アンカーの順序が逆なら空を返す。
Eigen::MatrixXd morph_source_times(const AnchorMatrices& am, double end_ref, double end_tgt, double frame_s, double tx,
                                   int n_frames);

// 包絡を全帯域の OT で混ぜる（EnvelopeMix::TransportFull の中身）。mix は tcmorph が混ぜた包絡（平均）で、
// これを書き換える。ref / tgt は同じ格子に揃えた base / target の包絡（sl = 0 / 1 で合成したもの）。
// voiced はフレームごとに base / target の両方で有声か（n_frames 個。空なら全フレーム有声とみなす）。
// 無音のフレーム（パワーの和が最大のフレームより 40 dB 以上小さい）は平均のまま。
FullTransportStats transport_envelopes_full(Eigen::MatrixXd& mix, const Eigen::MatrixXd& ref, const Eigen::MatrixXd& tgt,
                                            const std::vector<bool>& voiced, double sl, int fs,
                                            const FullTransportOptions& opt = {});
