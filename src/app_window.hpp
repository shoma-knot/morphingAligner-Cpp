#pragma once

/// @file app_window.hpp
/// @brief アプリのウィンドウ（OpenGL と ImGui / ImPlot のコンテキストを含む）の所有者。
///
/// ウィンドウのライブラリ（SDL3）に触るのは app_window.cpp と app_icon.cpp だけにする。GL テクスチャは
/// コンテキストより先に破棄する必要があるので、App はこれより後に作り、先に破棄すること。

#include <string>

struct SDL_Window;
struct SDL_GLContextState;
union SDL_Event;

class AppWindow {
public:
    // ウィンドウを作って表示する。作れなければ std::runtime_error を投げる。
    explicit AppWindow(const std::string& title);
    ~AppWindow();

    AppWindow(const AppWindow&)            = delete;
    AppWindow& operator=(const AppWindow&) = delete;

    // 溜まった入力を処理する。ウィンドウを閉じる操作があれば false。
    bool poll_events();

    // 1フレームの描画の始めと終わり。この間に ImGui の描画の関数を呼ぶ。
    void begin_frame();
    void end_frame();

private:
    void handle_ime_event(const SDL_Event& e);
    void draw_preedit();

    SDL_Window*         window_ = nullptr;
    SDL_GLContextState* gl_     = nullptr;

    // 日本語入力などで変換中（未確定）の文字。確定した文字は ImGui の SDL3 用バックエンドが入力欄に
    // 渡すが、変換中の文字は渡さないので、自前で入力位置に重ねて描く。
    struct Preedit {
        std::string text;
        int         sel_start  = -1;    // 変換の対象の文節の先頭 [文字]。負なら不明
        int         sel_length = 0;     // その長さ [文字]
    } preedit_;
};
