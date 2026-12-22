#pragma once

/// @file heatmap.hpp
/// @brief スペクトル包絡などの行列を、画面に貼る画像（ERB 等間隔の行、カラーマップで色付け）にする。
///
/// 画素の計算だけを行う。GL のテクスチャへの転送と、カラーマップの用意は app.cpp が行う。

#include <array>
#include <vector>

#include <Eigen/Core>

// カラーマップを 256 段に分けた色（RGBA）。
using ColorLut = std::array<std::array<unsigned char, 4>, 256>;

// RGBA の画像。行0が画像の上端。空なら幅も高さも 0。
struct HeatmapImage {
    int                        width = 0, height = 0;
    std::vector<unsigned char> rgba;    // width * height * 4

    bool empty() const { return rgba.empty(); }
};

// 値の範囲。
struct ValueRange {
    double min = 0, max = 0;
};

// パワー（線形）の行列の最小と最大を dB にしたもの。
ValueRange power_db_range(const Eigen::MatrixXd& power);

// data(bin, frame)（bin は線形周波数の等間隔で 0〜fs/2）を画像にする。横がフレーム、縦が周波数で、縦は
// ERB レートの等間隔に引き直す（行0がナイキスト周波数、最下行が 0 Hz）。値は range を 0〜1 にして lut の色を付け、
// 範囲の外は端の色にする。as_db なら、値を 10*log10 で dB にしてから補間する。
// ビンが2つ未満かフレームが無ければ、空の画像を返す。
HeatmapImage make_heatmap(const Eigen::MatrixXd& data, int fs, bool as_db, ValueRange range, const ColorLut& lut);
