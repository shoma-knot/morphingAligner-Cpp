#include <cstdio>
#include <exception>
#include <memory>
#include <string>
#include <vector>

#include <imgui.h>
#include <implot.h>

#include "app.hpp"
#include "app_window.hpp"
#include "cli_commands.hpp"
#include "file_jobs.hpp"
#include "fonts.hpp"
#include "launch_options.hpp"
#include "log.hpp"
#include "speech_tools.hpp"
#include "ui.hpp"
#include "world_dump.hpp"

namespace {

// CMake から渡される版（project() の VERSION）。CMake を通さずに単体で
// コンパイルされた場合に備えて既定値を置く。
#ifndef APP_VERSION
    #define APP_VERSION "unknown"
#endif

constexpr const char* kWindowTitle = "morphingAligner v" APP_VERSION;

// 見た目とプロットの操作の設定（ImGui / ImPlot のコンテキストを作ってから呼ぶ）。
void setup_ui() {
    ImGui::StyleColorsDark();
    // 左ボタンをアンカーの追加・ドラッグに使うため、プロットのパン（表示範囲の移動）は中ボタンに移す。
    ImPlot::GetInputMap().Pan = ImGuiMouseButton_Middle;
    // 既定では Ctrl は OverrideMod（押下中は入力を無視して DnD ソース化）に割り当た
    // っている。Ctrl+左クリックを周波数アンカー追加に使うため無効化する。
    ImPlot::GetInputMap().OverrideMod = ImGuiMod_None;
}

}    // namespace

int main(int argc, char** argv) {
    // コマンドライン引数。--help / --version、引数の誤り、gui 以外のサブコマンドは、ウィンドウを開く前に
    // 処理して終わる（GUI の無い環境、たとえば CI やサーバーでも動く）。
    const std::vector<std::string> args   = utf8_arguments(argc, argv);
    const Result<LaunchOptions>    parsed = parse_launch_options(args);
    if (!parsed.ok() || parsed.value.help || parsed.value.version) {
        use_utf8_console();
        if (!parsed.ok()) {
            // 誤りのあったサブコマンドの使い方を添える（サブコマンドが分からなければ全体の説明）。
            std::fprintf(stderr, "%s\n\n%s", parsed.error.c_str(), launch_usage(launch_command_of(args)).c_str());
            return 2;
        }
        if (parsed.value.help) std::fputs(launch_usage(parsed.value.command).c_str(), stdout);
        else std::printf("morphingAligner v%s\n", APP_VERSION);
        return 0;
    }
    LaunchOptions launch = parsed.value;
    make_paths_absolute(launch);
    switch (launch.command) {
    case LaunchCommand::AutoAnchors: use_utf8_console(); return run_auto_anchors_command(launch);
    case LaunchCommand::Convert: use_utf8_console(); return run_convert_command(launch);
    case LaunchCommand::Export: use_utf8_console(); return run_export_command(launch);
    case LaunchCommand::None:
    case LaunchCommand::Gui: break;
    }

    // extra-dump モード（隠しモード）が有効なら、タイトルバーに印を付けて分かるようにする。
    const std::string window_title = std::string { kWindowTitle } + (world_dump::enabled() ? world_dump::kTitleMark : "");
    std::unique_ptr<AppWindow> window;
    try {
        window = std::make_unique<AppWindow>(window_title);
    } catch (const std::exception& e) {
        std::fprintf(stderr, "%s\n", e.what());
        return 1;
    }
    setup_ui();
    ImFont* mono_font = load_fonts();

    try {
        App app;
        app.view.mono_font = mono_font;
        applog::add("起動しました");
        if (world_dump::enabled()) applog::add(world_dump::kNotice);
        apply_launch_options(app, launch);    // コマンドライン引数で指定された音声・セッションを読み込む

        while (window->poll_events()) {
            window->begin_frame();
            draw_root(app);
            window->end_frame();
        }
        // 実行中の Python ツール（MFA は数十秒かかる）を止める。App を破棄すると実行中
        // ジョブの future が子プロセスの終了を待つため、止めないと閉じた後も固まる。
        terminate_speech_tools();
    } catch (const std::exception& e) {
        std::fprintf(stderr, "Fatal: %s\n", e.what());
    }
    return 0;
}
