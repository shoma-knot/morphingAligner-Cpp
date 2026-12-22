#pragma once

/// @file batch_controller.hpp
/// @brief 連続書き出しの処理（ダイアログを開くときの既定値、書き出しの開始）。

struct App;

// 連続書き出しのダイアログを開く。空の項目には既定値（出力先・接頭辞・固定する率）を入れる。
// 書き出しの実行中なら設定には触れず、進捗を表示するために開くだけにする。
void open_batch_dialog(App& app);

// 設定（BatchState::settings）に従って連続書き出しを始める。App::jobs.ui のジョブなので、
// 実行中はタブの切り替えとファイル操作が止まる。ほかのジョブが動いていれば何もしない。
void start_batch_export(App& app);
