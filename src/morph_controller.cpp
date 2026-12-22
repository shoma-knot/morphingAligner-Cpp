#include "morph_controller.hpp"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <exception>
#include <filesystem>
#include <memory>
#include <string>
#include <system_error>
#include <utility>
#include <vector>

#include "app.hpp"
#include "batch_export.hpp"
#include "log.hpp"
#include "morphing.hpp"
#include "world_dump.hpp"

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

// ── 連続書き出し ────────────────────────────────────────────
std::string batch_default_prefix(const App& app) {
    std::string s;
    for (Side side : kSides) {
        const std::string& p = app.track(side).path;
        if (p.empty()) continue;
        if (!s.empty()) s += '-';
        s += std::filesystem::u8path(p).stem().u8string();
    }
    return s.empty() ? std::string { "morph" } : s;
}

std::string batch_default_dir(const App& app) {
    // 素材の置き場所を既定にする（書き出したものを素材の隣に置くことが多いため）。
    if (!app.base.path.empty()) return std::filesystem::u8path(app.base.path).parent_path().u8string();
    std::error_code ec;
    const auto      d = std::filesystem::current_path(ec);
    return ec ? std::string {} : d.u8string();
}

// ワーカーは App に触れない。解析チャンネルは immutable なので shared_ptr のまま共有し、
// アンカーと設定はコピーを渡す（書き出し中に UI で編集されても結果が揺れないように）。
void start_batch_export(App& app) {
    MorphState& m = app.morph;
    if (m.batch_running()) return;
    if (!m.channel(Side::Base) || !m.channel(Side::Target)) return;

    BatchExportRequest req;
    req.base        = m.ch[side_index(Side::Base)];
    req.target      = m.ch[side_index(Side::Target)];
    req.anchors     = app.anchors;
    req.base_path   = app.base.path;
    req.target_path = app.target.path;
    req.transcript  = app.speech.transcript;
    req.settings    = m.batch;
    req.settings.dump_world = world_dump::enabled();    // 隠しモード（環境変数）
    req.post        = m.post;

    auto       progress = std::make_shared<BatchExportProgress>();
    const bool started  = app.jobs.ui.try_launch(
      [req, progress]() -> JobApply {
          // どの軸を掃引し、ほかをどこに固定したかもログに残す。
          std::string axes;
          if (batch_sweeps_all_axes(req.settings)) {
              axes = "全軸";
          } else {
              std::string swept, fixed;
              for (int i = 0; i < kMorphAxisCount; ++i) {
                  if (req.settings.sweep[i]) {
                      swept += (swept.empty() ? "" : "+") + std::string { kMorphAxes[i].key };
                  } else {
                      char buf[32];
                      std::snprintf(buf, sizeof buf, "%s%s=%.2f", fixed.empty() ? "" : ", ", kMorphAxes[i].key,
                                    req.settings.fixed.*kMorphAxes[i].rate);
                      fixed += buf;
                  }
              }
              axes = swept + "、固定: " + fixed;
          }
          applog::add("連続書き出し中: " + std::to_string(req.settings.count) + " 本（" + axes + "）→ "
                      + req.settings.dir);
          const auto        t0  = std::chrono::steady_clock::now();
          BatchExportResult r   = run_batch_export(req, *progress);
          const double      sec = applog::seconds_since(t0);

          for (const std::string& w : r.warnings) applog::add("警告: " + w);
          if (!r.ok()) {
              applog::add("連続書き出し失敗: " + r.error);
          } else {
              char buf[160];
              std::snprintf(buf, sizeof buf, "連続書き出し%s: %d 本 (%.1f 秒)",
                            r.canceled ? "を中止しました" : "完了", r.written, sec);
              applog::add(buf);
              if (!r.manifest.empty()) applog::add("設定を保存しました: " + r.manifest);
          }
          return [](App& a) { a.morph.batch_progress.reset(); };
      },
      /*on_error=*/[](App& a) { a.morph.batch_progress.reset(); });
    if (!started) return;    // ほかのジョブが実行中（ボタン側でも無効にしてある）

    m.batch_progress = progress;
    m.batch_total    = m.batch.count;
}
