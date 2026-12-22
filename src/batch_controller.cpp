#include "batch_controller.hpp"

#include <chrono>
#include <cstdio>
#include <filesystem>
#include <memory>
#include <string>
#include <system_error>

#include "app.hpp"
#include "batch_export.hpp"
#include "log.hpp"
#include "world_dump.hpp"

namespace {

// 既定の接頭辞（読み込んである音声のファイル名をつなげたもの）。
std::string default_prefix(const App& app) {
    std::string s;
    for (Side side : kSides) {
        const std::string& p = app.track(side).path;
        if (p.empty()) continue;
        if (!s.empty()) s += '-';
        s += std::filesystem::u8path(p).stem().u8string();
    }
    return s.empty() ? std::string { "morph" } : s;
}

// 既定の出力先。書き出したものを素材の隣に置くことが多いので、素材の置き場所にする。
std::string default_dir(const App& app) {
    if (!app.base.path.empty()) return std::filesystem::u8path(app.base.path).parent_path().u8string();
    std::error_code ec;
    const auto      d = std::filesystem::current_path(ec);
    return ec ? std::string {} : d.u8string();
}

// どの軸を掃引し、ほかをどこに固定したか（ログ用）。
std::string axes_summary(const BatchExportSettings& s) {
    if (batch_sweeps_all_axes(s)) return "全軸";
    std::string swept, fixed;
    for (int i = 0; i < kMorphAxisCount; ++i) {
        if (s.sweep[i]) {
            swept += (swept.empty() ? "" : "+") + std::string { kMorphAxes[i].key };
        } else {
            char buf[32];
            std::snprintf(buf, sizeof buf, "%s%s=%.2f", fixed.empty() ? "" : ", ", kMorphAxes[i].key,
                          s.fixed.*kMorphAxes[i].rate);
            fixed += buf;
        }
    }
    return swept + "、固定: " + fixed;
}

}    // namespace

void open_batch_dialog(App& app) {
    BatchState& b = app.batch;
    if (!b.running()) {
        if (!b.initialized) {
            b.settings.fixed = app.morph.rates;
            b.initialized    = true;
        }
        if (b.settings.dir.empty()) b.settings.dir = default_dir(app);
        if (b.settings.prefix.empty()) b.settings.prefix = default_prefix(app);
        b.existing = -1;    // 開くたびに数え直す（外でファイルが増えているかもしれない）
    }
    b.open = true;
}

// ワーカーは App に触れない。解析チャンネルは immutable なので shared_ptr のまま共有し、
// アンカーと設定はコピーを渡す（書き出し中に UI で編集されても結果が揺れないように）。
void start_batch_export(App& app) {
    const MorphState& m = app.morph;
    BatchState&       b = app.batch;
    if (b.running()) return;
    if (!m.channel(Side::Base) || !m.channel(Side::Target)) return;

    BatchExportRequest req;
    req.base        = m.ch[side_index(Side::Base)];
    req.target      = m.ch[side_index(Side::Target)];
    req.anchors     = app.anchors;
    req.base_path   = app.base.path;
    req.target_path = app.target.path;
    req.transcript  = app.speech.transcript;
    req.settings    = b.settings;
    req.settings.dump_world = world_dump::enabled();    // 隠しモード（環境変数）
    req.post        = m.post;

    auto       progress = std::make_shared<BatchExportProgress>();
    const bool started  = app.jobs.ui.try_launch(
      [req, progress]() -> JobApply {
          applog::add("連続書き出し中: " + std::to_string(req.settings.count) + " 本（" + axes_summary(req.settings) + "）→ "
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
          return [](App& a) { a.batch.progress.reset(); };
      },
      /*on_error=*/[](App& a) { a.batch.progress.reset(); });
    if (!started) return;    // ほかのジョブが実行中（ボタン側でも無効にしてある）

    b.progress = progress;
    b.total    = b.settings.count;
}
