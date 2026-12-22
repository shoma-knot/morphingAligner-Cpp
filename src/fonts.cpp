#include "fonts.hpp"

#include <fstream>
#include <string>

#include <imgui.h>

#include "log.hpp"
#include "resource_path.hpp"

namespace {

// 日本語 UI 用フォント。同梱の Gen Interface JP（OFL v1.1、font/ 以下）を読み、
// 見つからなければ ImGui 既定フォントにフォールバック（文字化けする旨をログに出す）。
// 配布物のルートからの相対パス（find_resource がルート起動と bin/ 起動の両方を試す）。
constexpr const char* kJpFont = "font/Gen Interface JP/GenInterfaceJP-Regular.ttf";

// 音素記号（IPA）の補助フォント。MFA の日本語モデルは ɕ ʑ や無声化の ̥ を出すが、
// Gen Interface JP にはこれらの字形が無い。OS 標準のフォントを見つかった場合だけ
// 日本語フォントに合成（MergeMode）して、足りない字形だけを補う。同梱はしない。
constexpr const char* kIpaFontCandidates[] = {
    "C:/Windows/Fonts/segoeui.ttf",                         // Windows
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",      // Debian / Ubuntu
    "/usr/share/fonts/TTF/DejaVuSans.ttf",                  // Arch など
    "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",    // Fedora
};

// 見つかった補助フォントを直前に追加したフォントへ合成する。
void merge_ipa_font(float size) {
    for (const char* path : kIpaFontCandidates) {
        std::ifstream probe { path };
        if (!probe.good()) continue;
        ImFontConfig cfg;
        cfg.MergeMode = true;
        ImGui::GetIO().Fonts->AddFontFromFileTTF(path, size, &cfg);
        applog::add(std::string { "補助フォント（音素記号用）: " } + path);
        return;
    }
    applog::add("音素記号用の補助フォントが見つかりません（一部の IPA 記号が表示できません）");
}

}    // namespace

ImFont* load_fonts() {
    ImGuiIO&          io   = ImGui::GetIO();
    const std::string path = find_resource(kJpFont);
    if (!path.empty()) {
        // 最初に追加したフォントが既定になるため、日本語フォントを先に読む。
        io.Fonts->AddFontFromFileTTF(path.c_str(), 18.0f, nullptr, io.Fonts->GetGlyphRangesJapanese());
        applog::add("フォント読み込み: " + path);
        merge_ipa_font(18.0f);
        return io.Fonts->AddFontDefault();    // 2番目: 等幅（ProggyClean）
    }
    applog::add("日本語フォントが見つからないため既定フォントを使用します（文字化けの可能性）");
    return nullptr;    // 既定が ProggyClean になるので等幅の追加は不要
}
