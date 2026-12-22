#include "app_window.hpp"

#include <cstdio>
#include <stdexcept>
#include <string>

#include <imgui.h>
#include <imgui_impl_glfw.h>
#include <imgui_impl_opengl3.h>
#include <implot.h>

#include <GLFW/glfw3.h>

#include "app_icon.hpp"
#include "log.hpp"

namespace {

// ウィンドウのクラス名（X11 の WM_CLASS / Wayland の app_id）。
// GLFW は既定でこれをウィンドウタイトルから決めるため、タイトルに版を入れると
// クラス名まで版込みになり、デスクトップエントリの StartupWMClass と一致しなくなって
// タスクバーのアイコンが外れる。版と切り離すために明示する。
constexpr const char* kWindowClass = "morphingAligner";

void glfw_error_callback(int error, const char* description) {
    std::fprintf(stderr, "GLFW error %d: %s\n", error, description);
}

}    // namespace

AppWindow::AppWindow(const std::string& title) {
    glfwSetErrorCallback(glfw_error_callback);
    if (!glfwInit()) throw std::runtime_error("Failed to initialize GLFW");

    // OpenGL 3.3 core を要求する。3.0 だと ImGui の OpenGL3 バックエンドが頂点オフセット
    // （RendererHasVtxOffset。GL 3.2 以上で有効）を使わず、1つのウィンドウの描画が 16bit
    // インデックスの上限（65536 頂点）を超えると、それ以降の描画が崩れる。実際に Intel の
    // Windows ドライバで 3.0.0 が返り、base/target の両方にフォルマントと移動平均を描くと
    // target 側の線やカラースケールが消えた。3.3 core を作れない環境向けに 3.0 へ戻す。
    struct GlRequest {
        int         major, minor;
        bool        core;
        const char* glsl;
    };
    constexpr GlRequest kGlRequests[] = { { 3, 3, true, "#version 330" }, { 3, 0, false, "#version 130" } };

    const char* glsl_version = nullptr;
    for (const GlRequest& req : kGlRequests) {
        glfwDefaultWindowHints();
        glfwWindowHint(GLFW_CONTEXT_VERSION_MAJOR, req.major);
        glfwWindowHint(GLFW_CONTEXT_VERSION_MINOR, req.minor);
        if (req.core) {
            glfwWindowHint(GLFW_OPENGL_PROFILE, GLFW_OPENGL_CORE_PROFILE);
            glfwWindowHint(GLFW_OPENGL_FORWARD_COMPAT, GLFW_TRUE);    // macOS で core を作るのに必要
        }
        // タイトルに版を入れてもクラス名が変わらないよう固定する（kWindowClass のコメント参照）。
        glfwWindowHintString(GLFW_X11_CLASS_NAME, kWindowClass);
        glfwWindowHintString(GLFW_X11_INSTANCE_NAME, kWindowClass);
        glfwWindowHintString(GLFW_WAYLAND_APP_ID, kWindowClass);

        window_ = glfwCreateWindow(1280, 720, title.c_str(), nullptr, nullptr);
        if (window_) {
            glsl_version = req.glsl;
            break;
        }
    }
    if (!window_) {
        glfwTerminate();
        throw std::runtime_error("Failed to create window");
    }
    set_window_icon(window_);
    glfwMakeContextCurrent(window_);
    glfwSwapInterval(1);    // vsync

    IMGUI_CHECKVERSION();
    ImGui::CreateContext();
    ImPlot::CreateContext();
    ImGui_ImplGlfw_InitForOpenGL(window_, true);
    ImGui_ImplOpenGL3_Init(glsl_version);

    // OpenGL の版と、描画リストの頂点数上限（16bit インデックスで 65536）を超えられるか。
    // 頂点オフセットが無効だと、1つのウィンドウで上限を超えた分の描画が崩れる。
    {
        const char* ver     = reinterpret_cast<const char*>(glGetString(GL_VERSION));
        const bool  vtx_off = (ImGui::GetIO().BackendFlags & ImGuiBackendFlags_RendererHasVtxOffset) != 0;
        applog::add(std::string { "OpenGL: " } + (ver ? ver : "?") + "（頂点オフセット: "
                    + (vtx_off ? "有効" : "無効。描画が多いと表示が欠けることがあります") + "）");
    }
}

AppWindow::~AppWindow() {
    ImGui_ImplOpenGL3_Shutdown();
    ImGui_ImplGlfw_Shutdown();
    ImPlot::DestroyContext();
    ImGui::DestroyContext();
    glfwDestroyWindow(window_);
    glfwTerminate();
}

bool AppWindow::poll_events() {
    glfwPollEvents();
    return !glfwWindowShouldClose(window_);
}

void AppWindow::begin_frame() {
    ImGui_ImplOpenGL3_NewFrame();
    ImGui_ImplGlfw_NewFrame();
    ImGui::NewFrame();
}

void AppWindow::end_frame() {
    ImGui::Render();
    int w, h;
    glfwGetFramebufferSize(window_, &w, &h);
    glViewport(0, 0, w, h);
    glClearColor(0.10f, 0.10f, 0.11f, 1.0f);
    glClear(GL_COLOR_BUFFER_BIT);
    ImGui_ImplOpenGL3_RenderDrawData(ImGui::GetDrawData());
    glfwSwapBuffers(window_);
}
