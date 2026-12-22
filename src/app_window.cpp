#include "app_window.hpp"

#include <algorithm>
#include <cstdlib>
#include <stdexcept>
#include <string>

#include <SDL3/SDL.h>
#define SDL_MAIN_HANDLED    // main は自前のものを使う（SDL に差し替えさせない）
#include <SDL3/SDL_main.h>
#include <SDL3/SDL_opengl.h>

#include <imgui.h>
#include <imgui_impl_opengl3.h>
#include <imgui_impl_sdl3.h>
#include <implot.h>

#include "app_icon.hpp"
#include "log.hpp"

namespace {

// アプリの識別名（X11 の WM_CLASS / Wayland の app_id）。デスクトップエントリの StartupWMClass と
// 一致させる（違うとタスクバーのアイコンが外れる）。タイトルには版が入るので、別に決めておく。
constexpr const char* kAppId = "morphingAligner";

[[noreturn]] void fail(const char* what) {
    throw std::runtime_error(std::string { what } + ": " + SDL_GetError());
}

#if defined(__linux__)
// Wayland でウィンドウの枠（タイトルバーと閉じるボタン）を出せるか。GNOME は枠をアプリに描かせるので libdecor が
// 要るが、Ubuntu 22.04 のデスクトップには最初からは入っていない。
bool wayland_has_frame() {
    const char* desktop = std::getenv("XDG_CURRENT_DESKTOP");
    if (!desktop || std::string { desktop }.find("GNOME") == std::string::npos) return true;
    if (SDL_SharedObject* lib = SDL_LoadObject("libdecor-0.so.0")) {
        SDL_UnloadObject(lib);
        return true;
    }
    applog::add("libdecor が無いので X11 で動かします（長い日本語を一度に確定すると消えることがあります。"
                "Ubuntu では libdecor-0-0 を入れると Wayland で動きます）");
    return false;
}
#endif

// Linux では Wayland を優先し、使えなければ X11 にする。SDL の既定は、コンポジタが fifo-v1 に対応して
// いないと（GNOME 46 など）X11 になる。X11 だと、一度に確定した文字が 63 バイト（かなで 21 文字）を
// 超えると SDL が捨ててしまい、長い書き起こしを入力できない（SDL 3.4.12 の X11_HandleKeyEvent）。
// WAYLAND_DISPLAY が無いときに Wayland を先に試さないのは、DISPLAY だけで仮想画面（Xvfb）などを
// 指定しても、実際の画面の Wayland につながってしまうため。
// 環境変数 SDL_VIDEO_DRIVER があれば、そちらが優先される。
void choose_video_driver() {
#if defined(__linux__)
    const char* display = std::getenv("WAYLAND_DISPLAY");
    const bool  wayland = display && *display && wayland_has_frame();
    SDL_SetHint(SDL_HINT_VIDEO_DRIVER, wayland ? "wayland,x11" : "x11,wayland");
#endif
}

}    // namespace

AppWindow::AppWindow(const std::string& title) {
    SDL_SetMainReady();
    SDL_SetAppMetadata("morphingAligner", nullptr, kAppId);
    choose_video_driver();
    if (!SDL_Init(SDL_INIT_VIDEO)) fail("Failed to initialize SDL");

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
        SDL_GL_ResetAttributes();
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, req.major);
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, req.minor);
        if (req.core) {
            SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, SDL_GL_CONTEXT_PROFILE_CORE);
            SDL_GL_SetAttribute(SDL_GL_CONTEXT_FLAGS, SDL_GL_CONTEXT_FORWARD_COMPATIBLE_FLAG);    // macOS で core を作るのに必要
        }
        // 拡大表示の画面（Wayland の 150% など）でもぼやけないよう、画面の画素数で描く。
        window_ = SDL_CreateWindow(title.c_str(), 1280, 720,
                                   SDL_WINDOW_OPENGL | SDL_WINDOW_RESIZABLE | SDL_WINDOW_HIGH_PIXEL_DENSITY);
        if (!window_) continue;
        gl_ = SDL_GL_CreateContext(window_);
        if (gl_) {
            glsl_version = req.glsl;
            break;
        }
        SDL_DestroyWindow(window_);
        window_ = nullptr;
    }
    if (!window_) {
        const std::string error = SDL_GetError();
        SDL_Quit();
        throw std::runtime_error("Failed to create window: " + error);
    }
#if !defined(_WIN32)
    // Windows では設定しない。SDL はウィンドウクラスに実行ファイルのアイコン（app_icon.rc.in。全サイズ入り）を
    // 使うが、ここで設定すると1枚の画像を大小の両方に使ってしまい、縮小した方がぼやける。
    set_window_icon(window_);
#endif
    SDL_GL_MakeCurrent(window_, gl_);
    SDL_GL_SetSwapInterval(1);    // vsync

    IMGUI_CHECKVERSION();
    ImGui::CreateContext();
    ImPlot::CreateContext();
    ImGui_ImplSDL3_InitForOpenGL(window_, gl_);
    ImGui_ImplOpenGL3_Init(glsl_version);

    // OpenGL の版と、描画リストの頂点数上限（16bit インデックスで 65536）を超えられるか。
    // 頂点オフセットが無効だと、1つのウィンドウで上限を超えた分の描画が崩れる。
    {
        const char* ver     = reinterpret_cast<const char*>(glGetString(GL_VERSION));
        const bool  vtx_off = (ImGui::GetIO().BackendFlags & ImGuiBackendFlags_RendererHasVtxOffset) != 0;
        applog::add(std::string { "ウィンドウ: " } + SDL_GetCurrentVideoDriver());
        applog::add(std::string { "OpenGL: " } + (ver ? ver : "?") + "（頂点オフセット: "
                    + (vtx_off ? "有効" : "無効。描画が多いと表示が欠けることがあります") + "）");
    }
}

AppWindow::~AppWindow() {
    ImGui_ImplOpenGL3_Shutdown();
    ImGui_ImplSDL3_Shutdown();
    ImPlot::DestroyContext();
    ImGui::DestroyContext();
    SDL_GL_DestroyContext(gl_);
    SDL_DestroyWindow(window_);
    SDL_Quit();
}

bool AppWindow::poll_events() {
    bool      open = true;
    SDL_Event e;
    while (SDL_PollEvent(&e)) {
        ImGui_ImplSDL3_ProcessEvent(&e);
        handle_ime_event(e);
        if (e.type == SDL_EVENT_QUIT) open = false;    // 最後のウィンドウを閉じたときにも届く
    }
    return open;
}

void AppWindow::handle_ime_event(const SDL_Event& e) {
    // 確定や取り消しのときは空の文字列が届くので、それで消える。
    if (e.type == SDL_EVENT_TEXT_EDITING) preedit_ = { e.edit.text, e.edit.start, e.edit.length };
}

void AppWindow::draw_preedit() {
    if (!SDL_TextInputActive(window_)) preedit_ = {};    // 変換中に入力欄から離れた
    if (preedit_.text.empty()) return;

    // 入力位置（ImGui の SDL3 用バックエンドが、候補のウィンドウを出す場所として SDL に渡したもの）。
    SDL_Rect caret {};
    if (!SDL_GetTextInputArea(window_, &caret, nullptr)) return;

    const ImVec2 screen = ImGui::GetIO().DisplaySize;
    const char*  text   = preedit_.text.c_str();
    const ImVec2 size   = ImGui::CalcTextSize(text, nullptr, false, screen.x);
    // 右端からはみ出すなら左へずらす。画面の幅より長ければ、幅いっぱいで折り返す。
    const ImVec2 pos { std::max(0.0f, std::min(static_cast<float>(caret.x), screen.x - size.x)),
                       static_cast<float>(caret.y) };
    const ImVec2 end { pos.x + size.x, pos.y + size.y };

    // 入力欄の外（隣のプロットなど）にも重なるので、最前面に不透明な背景を付けて描く。
    ImDrawList* dl = ImGui::GetForegroundDrawList();
    dl->AddRectFilled(pos, end, ImGui::GetColorU32(ImGuiCol_PopupBg, 1.0f) | IM_COL32_A_MASK);
    // 変換の対象の文節（1行に収まっているときだけ）。
    if (preedit_.sel_start >= 0 && preedit_.sel_length > 0 && size.y < ImGui::GetTextLineHeight() * 1.5f) {
        const auto x_at = [&](int chars) {
            const char* p = text;
            for (int i = 0; i < chars && *p; ++i) SDL_StepUTF8(&p, nullptr);
            return pos.x + ImGui::CalcTextSize(text, p).x;
        };
        dl->AddRectFilled(ImVec2(x_at(preedit_.sel_start), pos.y),
                          ImVec2(x_at(preedit_.sel_start + preedit_.sel_length), end.y),
                          ImGui::GetColorU32(ImGuiCol_TextSelectedBg));
    }
    dl->AddText(nullptr, 0.0f, pos, ImGui::GetColorU32(ImGuiCol_Text), text, nullptr, screen.x);
    dl->AddLine(ImVec2(pos.x, end.y), end, ImGui::GetColorU32(ImGuiCol_Text));
}

void AppWindow::begin_frame() {
    ImGui_ImplOpenGL3_NewFrame();
    ImGui_ImplSDL3_NewFrame();
    ImGui::NewFrame();
}

void AppWindow::end_frame() {
    draw_preedit();
    ImGui::Render();
    int w = 0, h = 0;
    SDL_GetWindowSizeInPixels(window_, &w, &h);
    glViewport(0, 0, w, h);
    glClearColor(0.10f, 0.10f, 0.11f, 1.0f);
    glClear(GL_COLOR_BUFFER_BIT);
    ImGui_ImplOpenGL3_RenderDrawData(ImGui::GetDrawData());
    SDL_GL_SwapWindow(window_);
}
