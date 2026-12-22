#pragma once

/// @file fonts.hpp
/// @brief UI で使うフォントの読み込み。

struct ImFont;

// フォントを読み込む。UI 全体は日本語フォント、戻り値はライセンス表示用の
// 等幅フォント（ImGui 埋め込みの ProggyClean。ASCII のみだがライセンス英文には十分）。
// 日本語フォントが見つからなければ nullptr（既定が ProggyClean になるので等幅の追加は不要）。
// ImGui のコンテキストを作ってから（AppWindow の作成後に）呼ぶこと。
ImFont* load_fonts();
