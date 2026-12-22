#include "morph_controller.hpp"

#include <algorithm>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>
#include <vector>

#include "app.hpp"
#include "log.hpp"
#include "morphing.hpp"

namespace {

// 生成の結果をログに出す1行にまとめる。
std::string morph_summary(const MorphOutput& out, double ms) {
    const MorphPostOptions& post = out.post;    // 画面の今の設定ではなく、この結果を作ったときの設定
    char buf[256];
    std::snprintf(buf, sizeof buf, "モーフィング生成: %zu samples (%.2f ms)", out.wave.size(), ms);
    std::string line = buf;
    if (out.contrast_gain > 0.0) {
        std::snprintf(buf, sizeof buf, "（包絡の凹凸を平均 %.2f 倍に戻しました）", out.contrast_gain);
        line += buf;
    }
    if (out.transport_frames > 0 && post.envelope == EnvelopeMix::TransportFull) {
        std::snprintf(buf, sizeof buf, "（包絡を最適輸送（全帯域）で補間: %d フレーム）", out.transport_frames);
        line += buf;
    } else if (out.transport_frames > 0) {
        std::snprintf(buf, sizeof buf, "（包絡を %.0f〜%.0f Hz で最適輸送（高域のみ）で補間: %d フレーム、区間の数 平均 %.1f）",
                      post.transport_lo_hz, post.transport_hi_hz, out.transport_frames, out.transport_bands);
        line += buf;
    }
    if (out.transport_skipped > 0) {
        std::snprintf(buf, sizeof buf, "（周波数アンカーの逆転で %d フレームは平均のまま）", out.transport_skipped);
        line += buf;
    }
    return line;
}

}    // namespace

// 解析は読み込み時に済んでいる（Track::channel）ので、ここでは取り込んでテクスチャを作るだけ。
void ensure_morph_channels(App& app) {
    MorphState& m       = app.morph;
    bool        changed = false;
    for (Side s : kSides) {
        const auto& ch = app.track(s).channel;
        if (m.ch[side_index(s)] == ch) continue;
        m.ch[side_index(s)] = ch;
        changed             = true;
    }
    if (!changed) return;
    m.job.invalidate();    // 実行中の計算は古い base/target のものなので、結果を捨てさせる
    m.out = {};            // 元が変わったので以前の morphed は無効
    rebuild_morph_bt_textures(m);
}

void request_morph(App& app, bool play) {
    MorphState& m = app.morph;
    if (!m.channel(Side::Base) || !m.channel(Side::Target)) return;
    m.job.request({ m.ch[side_index(Side::Base)], m.ch[side_index(Side::Target)], app.anchors, m.rates, m.post }, play);
}

void play_wave(App& app, const std::vector<double>& wave, int fs) {
    std::vector<float> pcm(wave.size());
    for (std::size_t i = 0; i < wave.size(); ++i) pcm[i] = static_cast<float>(std::clamp(wave[i], -1.0, 1.0));
    try {
        app.engine.play_pcm(pcm.data(), pcm.size(), 1, static_cast<unsigned>(fs));
    } catch (const std::exception& e) {
        applog::add(std::string { "再生失敗: " } + e.what());
    }
}

// GL への反映はここ＝メインスレッドで行う。
void poll_morph_job(App& app) {
    MorphState& m    = app.morph;
    auto        done = m.job.poll();
    if (!done) return;

    if (!done->stale) {
        m.out     = std::move(done->output);
        m.last_ms = done->ms;    // 連続書き出しの所要時間の見積もりに使う
        // 警告はアンカーが同じなら毎回同じ内容になる。リアルタイム更新でスライダーを
        // 動かすたびに積むとログが埋まるので、内容が変わったときだけ出す。
        if (m.out.warnings != m.last_warnings) {
            m.last_warnings = m.out.warnings;
            for (const std::string& w : m.last_warnings) applog::add("警告: " + w);
        }
        applog::add(m.out.ok() ? morph_summary(m.out, done->ms) : m.out.error);
        rebuild_morphed_texture(m);
        if (done->play && m.out.ok()) play_wave(app, m.out.wave, m.out.fs);
    }
    if (done->rerun) request_morph(app);
}
