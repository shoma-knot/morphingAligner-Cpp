#include "ui_tabs.hpp"

#include <algorithm>
#include <cstdio>
#include <vector>

#include <imgui.h>
#include <implot.h>

#include "app.hpp"
#include "batch_controller.hpp"
#include "file_jobs.hpp"
#include "freqscale.hpp"
#include "morph_controller.hpp"
#include "ui_batch.hpp"
#include "ui_common.hpp"

namespace {

// double 値を [0,1] スライダーで編集（幅指定つき）。再合成トリガを返す
// （realtime=true なら値が変わったフレーム、false なら離したフレーム）。
// つまみを離したフレームは、自動再生の判定用に released にも立てる（realtime とは
// 独立: リアルタイム更新中でも再生は離した時だけにしたいため）。
bool rate_slider(const char* label, double& v, float width, bool realtime, bool& released) {
    ImGui::SetNextItemWidth(width);
    float      f       = static_cast<float>(v);
    const bool changed = ImGui::SliderFloat(label, &f, 0.0f, 1.0f, "%.2f");
    if (changed) v = f;
    const bool done = ImGui::IsItemDeactivatedAfterEdit();
    released |= done;
    return realtime ? changed : done;
}

// 上段: 軸ごとの率スライダー（一括リンク・リアルタイム更新の切替つき）。
// 再合成すべきフレームで true を返し、つまみを離したフレームは released に立てる。
bool draw_morph_sliders(App& app, bool& released) {
    ImGui::TextUnformatted("モーフィング率 (0 = Base, 1 = Target)");
    ImGui::SameLine();
    if (ImGui::Checkbox("全軸を一括操作", &app.morph.link) && app.morph.link)
        app.morph.rates = MorphRates::uniform(app.morph.rates.tx);
    ImGui::SameLine();
    ImGui::Checkbox("リアルタイム更新", &app.morph.realtime);
    ImGui::SameLine();
    ImGui::Checkbox("離したら再生", &app.morph.autoplay);
    if (ImGui::IsItemHovered())
        ImGui::SetTooltip("スライダーのつまみを離したら、その率で合成し直して自動で再生します。");

    // 2行目: 包絡の混ぜ方（試作）。切り替えたら合成し直す（「離したら再生」がオンなら再生もして、
    // すぐ聴き比べられるようにする）。圧縮 γ はつまみの動かし方を率のスライダーと同じ扱いにする。
    MorphPostOptions& post = app.morph.post;
    ImGui::AlignTextToFramePadding();
    ImGui::TextUnformatted("包絡の混ぜ方");
    ImGui::SameLine();
    int  mix          = static_cast<int>(post.envelope);
    bool post_changed = false;
    post_changed |= ImGui::RadioButton("平均（tcmorph のまま）", &mix, static_cast<int>(EnvelopeMix::Average));
    ImGui::SameLine();
    // 「平均＋凹凸を戻す」（EnvelopeMix::AverageRestore）は、ユーザーの指示で一旦 UI から外した
    // （2026-11-17）。処理（restore_envelope_contrast）と単体テストは残してある。
    // 「最適輸送（高域のみ）」は 2026-12-22 まで「OT で補間」と呼んでいた（ユーザーの指示で名前を変えた）。
    post_changed |= ImGui::RadioButton("最適輸送（高域のみ）", &mix, static_cast<int>(EnvelopeMix::Transport));
    if (ImGui::IsItemHovered())
        ImGui::SetTooltip("右の範囲の中では、揃えた base と target の包絡を平均せず、包絡の間で質量を運んで補間します\n"
                          "（1次元の最適輸送）。範囲の外は平均のままです。ずれた山は平らな2つの山ではなく中間の位置の\n"
                          "1つの山になります。周波数アンカーがあれば、周波数アンカーで区切った区間の中だけで運びます。");
    ImGui::SameLine();
    post_changed |= ImGui::RadioButton("最適輸送（全帯域）", &mix, static_cast<int>(EnvelopeMix::TransportFull));
    if (ImGui::IsItemHovered())
        ImGui::SetTooltip("包絡の大まかな形（傾き）を除いた残りを、40 Hz からナイキスト周波数までの全体で、揃えた base と\n"
                          "target の間で運んで補間します（1次元の最適輸送）。フレームごとのちらつきは、時間方向の平滑化で\n"
                          "抑えます。周波数アンカーは使いません。右の γ と範囲は使いません（値は固定）。");
    post.envelope = static_cast<EnvelopeMix>(mix);

    ImGui::SameLine();
    ImGui::BeginDisabled(post.envelope != EnvelopeMix::Transport);
    ImGui::SetNextItemWidth(ImGui::GetFontSize() * 6.0f);
    const bool gamma_changed = ImGui::SliderScalar("##ot_gamma", ImGuiDataType_Double, &post.transport_gamma,
                                                   &MorphPostOptions::kGammaMin, &MorphPostOptions::kGammaMax, "γ %.2f");
    const bool gamma_done = ImGui::IsItemDeactivatedAfterEdit();
    if (ImGui::IsItemHovered(ImGuiHoveredFlags_AllowWhenDisabled))
        ImGui::SetTooltip("OT で補間するときの質量 = パワー^γ。1 ならパワーそのもの（強い山で運び方がほぼ決まる）。\n"
                          "小さくするほど、弱い山や谷の形も運び方に影響します。Ctrl+クリックで数値を入力できます。");
    // 範囲（Hz は対数で動かす）。下限 < 上限を保つ。
    ImGui::SameLine();
    const double lo_max = post.transport_hi_hz - 100.0, hi_min = post.transport_lo_hz + 100.0;
    ImGui::SetNextItemWidth(ImGui::GetFontSize() * 6.5f);
    bool range_changed = ImGui::SliderScalar("##ot_lo", ImGuiDataType_Double, &post.transport_lo_hz,
                                             &MorphPostOptions::kRangeMinHz, &lo_max, "%.0f Hz", ImGuiSliderFlags_Logarithmic);
    bool range_done = ImGui::IsItemDeactivatedAfterEdit();
    ImGui::SameLine(0.0f, ImGui::GetStyle().ItemInnerSpacing.x);
    ImGui::TextUnformatted("〜");
    ImGui::SameLine(0.0f, ImGui::GetStyle().ItemInnerSpacing.x);
    ImGui::SetNextItemWidth(ImGui::GetFontSize() * 6.5f);
    range_changed |= ImGui::SliderScalar("##ot_hi", ImGuiDataType_Double, &post.transport_hi_hz, &hi_min,
                                         &MorphPostOptions::kRangeMaxHz, "%.0f Hz", ImGuiSliderFlags_Logarithmic);
    range_done |= ImGui::IsItemDeactivatedAfterEdit();
    if (ImGui::IsItemHovered(ImGuiHoveredFlags_AllowWhenDisabled))
        ImGui::SetTooltip("OT で補間する範囲。既定は 5000〜12000 Hz（5 kHz 以下は平均のまま）。\n"
                          "上限はナイキスト周波数で切り詰めます。");
    ImGui::EndDisabled();
    released |= gamma_done || range_done;
    const bool gamma_or_range_changed = gamma_changed || range_changed;
    const bool gamma_or_range_done    = gamma_done || range_done;
    if (post_changed || gamma_or_range_changed || gamma_or_range_done)
        app.batch.existing = -1;    // 連続書き出しのファイル名が変わる
    ImGui::Separator();

    // スライダーを中央揃えにする。バー位置が行間で揃うよう、最長ラベルを基準に
    // 「バー＋ラベル」全体の幅から共通のオフセットを計算して Indent する。
    const float avail    = ImGui::GetContentRegionAvail().x;
    const float slider_w = avail * 0.5f;
    float       label_w  = ImGui::CalcTextSize("率 (全軸)").x;
    for (const char* l : kMorphAxisLabels)
        label_w = std::max(label_w, ImGui::CalcTextSize(l).x);
    const float offset =
      std::max(0.0f, (avail - (slider_w + ImGui::GetStyle().ItemInnerSpacing.x + label_w)) * 0.5f);

    ImGui::Indent(offset);
    bool trigger = false;
    if (app.morph.link) {
        ImGui::SetNextItemWidth(slider_w);
        float      f       = static_cast<float>(app.morph.rates.tx);
        const bool changed = ImGui::SliderFloat("率 (全軸)", &f, 0.0f, 1.0f, "%.2f");
        if (changed) app.morph.rates = MorphRates::uniform(f);
        const bool done = ImGui::IsItemDeactivatedAfterEdit();
        released |= done;
        trigger = app.morph.realtime ? changed : done;
    } else {
        for (int i = 0; i < kMorphAxisCount; ++i)
            trigger |= rate_slider(kMorphAxisLabels[i], app.morph.rates.*kMorphAxes[i].rate, slider_w,
                                   app.morph.realtime, released);
    }
    ImGui::Unindent(offset);
    if (post_changed) {
        trigger  = true;
        released = true;
    }
    if (app.morph.realtime ? gamma_or_range_changed : gamma_or_range_done) trigger = true;
    return trigger;
}

// 中段: base / morphed / target × f0 / sp / ap の 3×3 グリッド。
// サブプロット（LinkAllX + LinkRows）で軸範囲を共有し、目盛りラベルは左端列と最下行のみ、
// タイトルは最上行のみに出して隙間を最小化する。
void draw_morph_plots(App& app) {
    // 共通レンジ: X は base/target の長い方、F0 は base/target の最大値、sp/ap は ERB 全域
    // （読み込まれている側から算出。morphed は必ずこの範囲に収まる）。
    double              x_max = 0.0, f0_max = 0.0;
    const MorphChannel* ref = nullptr;
    for (Side s : kSides) {
        const MorphChannel* ch = app.morph.channel(s);
        if (ch == nullptr || ch->empty()) continue;
        ref   = ch;
        x_max = std::max(x_max, ch->duration);
        if (ch->f0().size() > 0) f0_max = std::max(f0_max, ch->f0().maxCoeff());
    }
    if (ref == nullptr) {
        ImGui::TextDisabled("音声を読み込むとここに base / morphed / target のプロットを表示します");
        return;
    }
    const double y_f0    = f0_max > 0.0 ? f0_max * 1.1 : 500.0;
    const double nyq     = ref->fs / 2.0;
    const double erb_max = freqscale::hz_to_erb(nyq);

    static const MorphChannel kEmptyCh;    // 未解析の列は空データとして描く（軸のみ）
    const auto          or_empty      = [](const MorphChannel* c) { return c ? c : &kEmptyCh; };
    const MorphChannel* chs[3]        = { or_empty(app.morph.channel(Side::Base)), &app.morph.out.morphed,
                                          or_empty(app.morph.channel(Side::Target)) };
    const char*         col_titles[3] = { "Base", "Morphed", "Target" };
    const char*         row_ylabel[3] = { "F0 [Hz]", "SP [Hz]", "AP [Hz]" };

    if (ImPlot::BeginSubplots("##morphgrid", 3, 3, ImVec2(-1, -1),
                              ImPlotSubplotFlags_LinkAllX | ImPlotSubplotFlags_LinkRows
                                | ImPlotSubplotFlags_NoMenus | ImPlotSubplotFlags_NoResize)) {
        for (int row = 0; row < 3; ++row) {
            for (int col = 0; col < 3; ++col) {
                const MorphChannel& ch = *chs[col];

                char label[32];
                std::snprintf(label, sizeof label, "%s###cell%d%d", col_titles[col], row, col);
                ImPlotFlags flags = ImPlotFlags_NoLegend | ImPlotFlags_NoMenus | ImPlotFlags_NoBoxSelect;
                if (row != 0) flags |= ImPlotFlags_NoTitle;    // タイトルは最上行のみ

                if (!ImPlot::BeginPlot(label, ImVec2(-1, 0), flags)) continue;

                // 目盛りラベルは左端列・最下行のみ（位置は全セル共通なのでグリッドは揃う）。
                const ImPlotAxisFlags xf = row == 2 ? ImPlotAxisFlags_None : ImPlotAxisFlags_NoTickLabels;
                const ImPlotAxisFlags yf = col == 0 ? ImPlotAxisFlags_None : ImPlotAxisFlags_NoTickLabels;
                // 時間軸ラベルは非表示（目盛りは最下行のみ）。
                ImPlot::SetupAxes(nullptr, col == 0 ? row_ylabel[row] : nullptr, xf, yf);
                ImPlot::SetupAxisLimits(ImAxis_X1, 0, x_max, ImPlotCond_Always);
                if (row == 0) {
                    ImPlot::SetupAxisLimits(ImAxis_Y1, 0, y_f0, ImPlotCond_Always);
                } else {
                    ImPlot::SetupAxisLimits(ImAxis_Y1, 0, erb_max, ImPlotCond_Always);
                    setup_erb_yaxis_ticks(nyq);    // 位置は全セル同じ、ラベル表示は yf が制御
                }

                if (row == 0) {
                    // F0 ライン。
                    std::vector<double> xs(ch.n_frames), ys(ch.n_frames);
                    for (int i = 0; i < ch.n_frames; ++i) {
                        xs[i] = i * ch.frame_period / 1000.0;
                        ys[i] = ch.f0()[i];    // base/target は無声が 0（morphed は全フレーム有声）
                    }
                    if (ch.n_frames > 0) ImPlot::PlotLine("F0", xs.data(), ys.data(), ch.n_frames);
                } else {
                    // sp / ap のヒートマップ（ERB 等間隔テクスチャ、色スケールは3枚共通）。
                    const GlTexture& tex = row == 1 ? app.morph.tex_sp[col] : app.morph.tex_ap[col];
                    if (tex)
                        ImPlot::PlotImage("##hm", tex.imgui_id(), ImPlotPoint(0, 0),
                                          ImPlotPoint(ch.duration, erb_max));
                }
                ImPlot::EndPlot();
            }
        }
        ImPlot::EndSubplots();
    }
}

// 下段: 出力設定（生成/再生/WAV保存/連続書き出し）。
void draw_morph_output(App& app) {
    MorphState& m        = app.morph;
    const bool  ready    = m.channel(Side::Base) && m.channel(Side::Target);
    const bool  batching = app.batch.running();

    // 連続書き出し中は、同じ音声を取り合わないよう対話的な生成と再生を止める。
    ImGui::BeginDisabled(!ready || batching);
    if (ImGui::Button("生成して再生")) request_morph(app, /*play=*/true);
    ImGui::EndDisabled();

    ImGui::SameLine();
    ImGui::BeginDisabled(m.out.wave.empty() || batching);
    if (ImGui::Button("再生")) play_wave(app, m.out.wave, m.out.fs);
    ImGui::SameLine();
    ImGui::BeginDisabled(app.jobs.ui.busy());
    if (ImGui::Button("WAV 保存")) launch_save_wav_job(app);
    ImGui::EndDisabled();
    ImGui::EndDisabled();

    // 連続書き出し。実行中も押せるようにして、閉じた進捗のダイアログを開き直せるようにする。
    ImGui::SameLine();
    ImGui::BeginDisabled(!ready || (app.jobs.ui.busy() && !batching));
    if (ImGui::Button("連続書き出し...")) open_batch_dialog(app);
    ImGui::EndDisabled();

    // 実行中インジケータ。
    if (m.job.running()) {
        ImGui::SameLine();
        ImGui::TextDisabled("生成中...");
    }
    if (batching) {
        ImGui::SameLine();
        ImGui::TextDisabled("連続書き出し %d / %d", app.batch.progress->done.load(), app.batch.total);
    }
}

}    // namespace

// 「モーフィング」タブ: 上=スライダー(内容の高さ) / 中=プロット(残り全部) / 下=出力設定(内容の高さ)。
void draw_morph_tab(App& app) {
    // タブ表示中は base/target の解析チャンネルを最新化（パス変更時のみ再解析）。
    ensure_morph_channels(app);

    const float spacing = ImGui::GetStyle().ItemSpacing.y;
    const float fh      = ImGui::GetFrameHeight();
    const float wpy     = ImGui::GetStyle().WindowPadding.y;
    // 出力設定はボタン1行ぶんの高さ（子ウィンドウのパディング＋枠込み）。
    const float out_h = fh + wpy * 2.0f + 2.0f;
    // スライダー部は「ラベル行＋包絡の混ぜ方の行＋区切り＋スライダー5本」の固定高さ。
    // 一括操作の切替（1本/5本）でレイアウトが変わらないよう、常に5本分を確保する。
    const float slider_h = (fh + spacing)              // ラベル＋チェックボックス行
                         + (fh + spacing)              // 包絡の混ぜ方の行
                         + (1.0f + spacing)            // セパレータ
                         + (5 * fh + 4 * spacing)      // スライダー5本
                         + wpy * 2.0f + 2.0f;          // 子ウィンドウのパディング＋枠

    bool rates_changed = false, rates_released = false;
    ImGui::BeginChild("morph_sliders", ImVec2(0, slider_h), true);
    // 連続書き出し中は率を動かせない（動かすと対話的な再合成が始まり、CPU を取り合う）。
    ImGui::BeginDisabled(app.batch.running());
    rates_changed = draw_morph_sliders(app, rates_released);
    ImGui::EndDisabled();
    ImGui::EndChild();

    // 再合成トリガ（リアルタイム更新 ON=値が変わった各フレーム / OFF=離した時）。
    // 非同期実行なので UI はブロックしない。実行中の再要求は最新条件に畳まれる。
    // 「離したら再生」時は、離したフレームでも必ず合成し直す。リアルタイム更新 ON だと
    // 離したフレーム自体は値が変わらず rates_changed が立たないため、これがないと
    // 最後の率の結果を再生できない（実行中なら pending に畳まれて1回で済む）。
    const bool play_on_release = rates_released && app.morph.autoplay;
    if (rates_changed || play_on_release) request_morph(app, play_on_release);

    // プロットは出力設定ぶんを下に残して、残り全部を使う。
    ImGui::BeginChild("morph_plots", ImVec2(0, -(out_h + spacing)), true);
    draw_morph_plots(app);
    ImGui::EndChild();

    ImGui::BeginChild("morph_output", ImVec2(0, 0), true);
    draw_morph_output(app);
    ImGui::EndChild();

    // モーダルは子ウィンドウの外（タブの直下）で開く。
    draw_batch_dialog(app);
}
