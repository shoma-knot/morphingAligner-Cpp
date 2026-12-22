#include "ui_batch.hpp"

#include <algorithm>
#include <cfloat>
#include <cstdio>
#include <initializer_list>
#include <string>
#include <vector>

#include <imgui.h>
#include <imgui_stdlib.h>    // std::string 版 InputText

#include "app.hpp"
#include "batch_controller.hpp"
#include "batch_export.hpp"
#include "file_jobs.hpp"
#include "ui_common.hpp"

namespace {

constexpr ImVec4 kErrCol { 1.00f, 0.45f, 0.40f, 1.0f };
constexpr ImVec4 kWarnCol { 1.00f, 0.80f, 0.35f, 1.0f };

// ボタンを右寄せで並べるための幅（ラベルの幅＋枠の余白＋ボタン間の間隔）。
float buttons_width(std::initializer_list<const char*> labels) {
    const ImGuiStyle& st = ImGui::GetStyle();
    float             w  = 0.0f;
    for (const char* l : labels) w += ImGui::CalcTextSize(l, nullptr, true).x + st.FramePadding.x * 2.0f;
    return w + st.ItemSpacing.x * static_cast<float>(labels.size() - 1);
}

// 続けて置くボタン群が右端に揃うよう、カーソルを動かす。
void align_right(float width) {
    ImGui::SetCursorPosX(std::max(ImGui::GetCursorPosX(), ImGui::GetContentRegionMax().x - width));
}

// フォームの項目どうしの間隔 [px]。項目の行の間に、この高さの空の行を挟んで空ける。
constexpr float kFormRowGap = 8.0f;

// フォームの1行の見出し（左の列）。右の列の入力欄と縦位置を揃える。
// 2行目以降は、前の項目との間に空の行を挟む（セルの余白を広げると、項目の中の行間まで開くため）。
void form_label(const char* label) {
    if (ImGui::TableGetRowIndex() >= 0) ImGui::TableNextRow(ImGuiTableRowFlags_None, kFormRowGap);
    ImGui::TableNextRow();
    ImGui::TableNextColumn();
    ImGui::AlignTextToFramePadding();
    ImGui::TextUnformatted(label);
}

// 変化させる軸の表（軸ごとのチェックと、外した軸の固定値）。設定が変わったら true。
bool draw_axes(BatchExportSettings& s, const MorphRates& slider_rates) {
    bool changed = false;
    if (ImGui::BeginTable("##axes", 2, ImGuiTableFlags_SizingStretchProp)) {
        ImGui::TableSetupColumn("軸", ImGuiTableColumnFlags_WidthFixed);
        ImGui::TableSetupColumn("値", ImGuiTableColumnFlags_WidthStretch);
        constexpr double kZero = 0.0, kOne = 1.0;
        for (int i = 0; i < kMorphAxisCount; ++i) {
            ImGui::PushID(i);
            ImGui::TableNextRow();
            ImGui::TableNextColumn();
            // ファイル名に入る軸の名前が変わるので、上書きの数を数え直す。
            changed |= ImGui::Checkbox(kMorphAxisLabels[i], &s.sweep[i]);
            ImGui::TableNextColumn();
            if (s.sweep[i]) {
                ImGui::AlignTextToFramePadding();
                ImGui::TextDisabled("0 → 1 に変化");
            } else {
                // 固定値は JSON にそのまま残るので、float を経由せず double のまま編集する。
                ImGui::SetNextItemWidth(-FLT_MIN);
                ImGui::SliderScalar("##fixed", ImGuiDataType_Double, &(s.fixed.*kMorphAxes[i].rate), &kZero,
                                    &kOne, "固定 %.2f");
            }
            ImGui::PopID();
        }
        ImGui::EndTable();
    }

    ImGui::BeginDisabled(batch_sweeps_all_axes(s));
    if (ImGui::Button("すべて選択")) {
        for (bool& b : s.sweep) b = true;
        changed = true;
    }
    ImGui::EndDisabled();
    ImGui::SameLine();
    if (ImGui::Button("固定値に今のスライダーの率を使う")) s.fixed = slider_rates;
    return changed;
}

}    // namespace

void draw_batch_dialog(App& app) {
    constexpr const char* kPopup     = "連続書き出し";
    constexpr float       kSizeRatio = 0.8f;

    const MorphState& m = app.morph;
    BatchState&       b = app.batch;
    if (!b.open) return;
    if (!ImGui::IsPopupOpen(kPopup)) ImGui::OpenPopup(kPopup);

    const ImGuiViewport* vp = ImGui::GetMainViewport();
    ImGui::SetNextWindowPos(vp->GetCenter(), ImGuiCond_Always, ImVec2(0.5f, 0.5f));
    ImGui::SetNextWindowSize(ImVec2(vp->WorkSize.x * kSizeRatio, vp->WorkSize.y * kSizeRatio), ImGuiCond_Always);
    if (!ImGui::BeginPopupModal(kPopup, nullptr,
                                ImGuiWindowFlags_NoMove | ImGuiWindowFlags_NoResize | ImGuiWindowFlags_NoSavedSettings)) {
        b.open = false;
        return;
    }

    const bool        running = b.running();
    const ImGuiStyle& style   = ImGui::GetStyle();

    // 下端に固定する部分の高さ: 区切り2本＋見込み3行＋操作2行（実行中の進捗バーと「中止」）。
    // 行数を実行中かどうかで変えないのは、切り替わった瞬間に設定欄の高さが跳ねないようにするため。
    const float footer_h = 2.0f * (1.0f + style.ItemSpacing.y) + 3.0f * ImGui::GetTextLineHeightWithSpacing()
                         + 2.0f * ImGui::GetFrameHeightWithSpacing();

    bool changed = false;
    ImGui::BeginChild("##batch_body", ImVec2(0.0f, -footer_h));
    ImGui::TextWrapped("チェックした軸のモーフィング率を、連動させて 0（Base）から 1（Target）まで"
                       "等間隔に変えながら WAV を書き出します。");
    ImGui::Separator();

    ImGui::BeginDisabled(running);
    if (ImGui::BeginTable("##form", 2, ImGuiTableFlags_SizingStretchProp)) {
        ImGui::TableSetupColumn("見出し", ImGuiTableColumnFlags_WidthFixed);
        ImGui::TableSetupColumn("入力", ImGuiTableColumnFlags_WidthStretch);

        form_label("本数");
        ImGui::TableNextColumn();
        ImGui::SetNextItemWidth(160.0f);
        if (ImGui::InputInt("##count", &b.settings.count)) {
            b.settings.count =
              std::clamp(b.settings.count, BatchExportSettings::kCountMin, BatchExportSettings::kCountMax);
            changed = true;
        }
        char count_help[192];
        std::snprintf(count_help, sizeof count_help,
                      "率 0 と 1 を含めた本数です（%d〜%d）。11 なら 0.00, 0.10, ... 1.00 の 11 本になります。",
                      BatchExportSettings::kCountMin, BatchExportSettings::kCountMax);
        help_marker(count_help);

        // チェックした軸はすべて同じ値で変化し、外した軸は固定値のまま。
        form_label("変化させる軸");
        help_marker("チェックした軸を同じ率で 0 → 1 に変化させます（連動）。すべて選ぶと全軸を一括で変化させます。\n"
                    "チェックを外した軸は右の固定値のままです（Ctrl+クリックで数値を入力できます）。");
        ImGui::TableNextColumn();
        changed |= draw_axes(b.settings, m.rates);

        // 出力先（ネイティブのダイアログはブロックするのでワーカーで開く）。
        form_label("出力先");
        ImGui::TableNextColumn();
        ImGui::BeginDisabled(app.jobs.ui.busy());
        if (ImGui::Button("選択...")) launch_select_batch_dir_job(app);
        ImGui::EndDisabled();
        ImGui::SameLine();
        ImGui::SetNextItemWidth(-FLT_MIN);
        changed |= ImGui::InputText("##dir", &b.settings.dir);

        form_label("接頭辞");
        ImGui::TableNextColumn();
        ImGui::SetNextItemWidth(-FLT_MIN);
        changed |= ImGui::InputText("##prefix", &b.settings.prefix);

        form_label("");    // 見出しなし（出力の設定の続き）
        ImGui::TableNextColumn();
        changed |= ImGui::Checkbox("率とアンカーを JSON に残す", &b.settings.write_manifest);
        help_marker("書き出した各ファイルの率のほか、base/target のパスとアンカーを "
                    "<接頭辞>_batch.json（軸を選んだときは軸の名前入り）に残します。"
                    "中身はセッション形式なので、そのまま「セッション読み込み」で開けます。");

        ImGui::EndTable();
    }
    ImGui::EndDisabled();
    ImGui::EndChild();

    // 上書きの数を数えるのはディスクを見るので、設定が変わったときだけにする。
    if (changed) b.existing = -1;
    if (b.existing < 0 && !running) b.existing = count_existing_batch_files(b.settings, m.post);

    // ── 下端: 結果の見込みと操作 ──
    ImGui::Separator();

    const Status st = validate_batch_settings(b.settings);
    if (!st.ok()) {
        ImGui::TextColored(kErrCol, "%s", st.error.c_str());
    } else {
        const std::vector<double> rates = batch_rates(b.settings.count);
        ImGui::Text("%d ファイル: %s … %s", static_cast<int>(rates.size()),
                    batch_wav_name(b.settings, rates.front(), m.post).c_str(),
                    batch_wav_name(b.settings, rates.back(), m.post).c_str());
        // 所要時間は直前の対話的な生成の実測から見積もる（未生成なら出せない）。
        if (m.last_ms > 0.0)
            ImGui::TextDisabled("直前の生成 %.0f ms/本 → 所要 約 %.0f 秒", m.last_ms,
                                m.last_ms * static_cast<double>(rates.size()) / 1000.0);
        else
            ImGui::TextDisabled("一度モーフィングを生成すると、所要時間を見積もれます");
        if (b.existing > 0)
            ImGui::TextColored(kWarnCol, "既にある %d ファイルを上書きします", b.existing);
    }

    // 操作（区切り＋2行）は下端に揃える（見込みの行数が変わってもボタンの位置が動かないように）。
    // 2行の高さは 2 * FrameHeightWithSpacing - ItemSpacing.y、区切りは 1 + ItemSpacing.y なので、
    // 区切りの位置は下端から 2 * FrameHeightWithSpacing + 1 だけ上。
    const float controls_y = ImGui::GetWindowHeight() - style.WindowPadding.y
                           - 2.0f * ImGui::GetFrameHeightWithSpacing() - 1.0f;
    ImGui::SetCursorPosY(std::max(ImGui::GetCursorPosY(), controls_y));
    ImGui::Separator();

    if (running) {
        const int   done = b.progress->done.load();
        const float frac = b.total > 0 ? static_cast<float>(done) / b.total : 0.0f;
        char        bar[32];
        std::snprintf(bar, sizeof bar, "%d / %d", done, b.total);
        ImGui::ProgressBar(frac, ImVec2(-FLT_MIN, 0.0f), bar);

        const bool canceling = b.progress->cancel.load();
        if (canceling) {
            ImGui::AlignTextToFramePadding();
            ImGui::TextDisabled("中止します（書き出し中の1本が終わるまで待ちます）");
            ImGui::SameLine();
        }
        align_right(buttons_width({ "中止" }));
        ImGui::BeginDisabled(canceling);
        if (ImGui::Button("中止")) b.progress->cancel.store(true);
        ImGui::EndDisabled();
    } else {
        // 実行中と行数を揃えるため、ボタンは2行目（下端）に置く。
        ImGui::Dummy(ImVec2(0.0f, ImGui::GetFrameHeight()));
        align_right(buttons_width({ "実行", "閉じる" }));
        ImGui::BeginDisabled(!st.ok() || app.jobs.ui.busy());
        if (ImGui::Button("実行")) start_batch_export(app);
        ImGui::EndDisabled();
        ImGui::SameLine();
        if (ImGui::Button("閉じる")) {
            b.open = false;
            ImGui::CloseCurrentPopup();
        }
    }
    ImGui::EndPopup();
}
