#pragma once

/// @file app_window.hpp
/// @brief アプリのウィンドウ（OpenGL と ImGui / ImPlot のコンテキストを含む）の所有者。
///
/// ウィンドウのライブラリに触るのは app_window.cpp と app_icon.cpp だけにする。GL テクスチャは
/// コンテキストより先に破棄する必要があるので、App はこれより後に作り、先に破棄すること。

#include <string>

struct GLFWwindow;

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
    GLFWwindow* window_ = nullptr;
};
