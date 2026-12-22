#pragma once

/// @file world_dump.hpp
/// @brief 再合成に使った f0 / sp / ap を WAV と一緒に書き出す隠しモード。
///
/// 環境変数 MORPHALIGNER_DUMP_WORLD が空でも "0" でもなければ有効になる。画面にもヘルプにも出さない。
/// 有効なとき、WAV（例: morph_r050.wav）と同じ場所に次のファイルを書く。
///   morph_r050.f0.npy      … (n_frames,)          F0 [Hz]（合成に渡した値）
///   morph_r050.sp.npy      … (n_frames, n_bins)   スペクトル包絡（線形パワー）
///   morph_r050.ap.npy      … (n_frames, n_bins)   非周期性
///   morph_r050.world.json  … 合成し直すのに要る値（fs・fft_size・フレーム周期・波形の長さ・フレーム時刻）と、
///                            率・包絡の混ぜ方・正規化の倍率の記録
/// npy は float64（'<f8'）の C 連続で、向きは pyworld や tcmorph の mat2json.py と同じ。

#include <cstddef>
#include <string>
#include <vector>

#include "morphing.hpp"    // MorphOutput
#include "result.hpp"

namespace world_dump {

// 環境変数を読む名前。
inline constexpr const char* kEnvName = "MORPHALIGNER_DUMP_WORLD";

// 隠しモード（extra-dump モード）が有効か（環境変数は最初の呼び出しで1回だけ読む）。
bool enabled();

// 有効なときにタイトルバーの末尾に付ける印と、ログに出す知らせ（GUI と export で共通）。
inline constexpr const char* kTitleMark = " [extra-dump]";
inline constexpr const char* kNotice =
  "extra-dump モード: 合成に使った f0 / sp / ap も WAV の隣に npy で書き出します（環境変数 MORPHALIGNER_DUMP_WORLD）";

// wav_path と同じ場所に、拡張子を除いた名前で f0 / sp / ap の npy と記録の JSON を書く。
// o は wav_path に書いた波形を合成した結果。gain は波形に掛けた倍率（正規化しなければ 1）。
Status write(const std::string& wav_path, const MorphOutput& o, double gain = 1.0);

// float64 の npy（版 1.0、C 連続）を path（UTF-8）に書く。shape は形、data は shape の要素数ぶん並んだ値。
// Eigen の MatrixXd(n_bins, n_frames) は列優先なので、そのまま渡せば (n_frames, n_bins) になる。
// 実験用のツール（tools/ot_lab）も使う。
Status write_npy(const std::string& path, const std::vector<std::size_t>& shape, const double* data);

// wav_path から、書き出すファイルの名前の共通部分（フォルダと拡張子を除いたもの）を返す。
// 例: "out/morph_r050.wav" → "morph_r050"。
std::string stem_of(const std::string& wav_path);

}    // namespace world_dump
