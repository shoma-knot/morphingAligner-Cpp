#pragma once

/// @file ui_batch.hpp
/// @brief 連続書き出しの設定ダイアログ。

struct App;

// 連続書き出しの設定ダイアログを描く（BatchState::open でなければ何もしない）。実行中は進捗と「中止」に
// 切り替わる。Esc で閉じられても書き出しは続く（進捗はモーフィングのタブの出力行にも出る）。
// 子ウィンドウの外（タブの直下）で呼ぶこと。
void draw_batch_dialog(App& app);
