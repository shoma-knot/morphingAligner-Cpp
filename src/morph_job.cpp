#include "morph_job.hpp"

#include <exception>
#include <string>
#include <utility>

MorphJob::MorphJob()
    : MorphJob([](const Input& in) {
          return morphing_channels(*in.base, *in.target, in.anchors, in.rates, in.post);
      }) {}

void MorphJob::request(Input input, bool play) {
    next_play_ |= play;
    if (running()) {
        rerun_ = true;
        return;
    }
    running_play_  = std::exchange(next_play_, false);
    running_epoch_ = epoch_;
    started_       = std::chrono::steady_clock::now();
    future_        = std::async(std::launch::async, [work = work_, in = std::move(input)] { return work(in); });
}

std::optional<MorphJob::Done> MorphJob::poll() {
    if (!running() || future_.wait_for(std::chrono::seconds(0)) != std::future_status::ready) return std::nullopt;

    Done done;
    // morphing_channels は内部で例外を捕まえて error に入れるが、それ以外（メモリ不足など）で
    // 投げられてもアプリを落とさず、失敗として扱う。
    try {
        done.output = future_.get();    // future_ は無効になる（実行中でなくなる）
    } catch (const std::exception& e) {
        done.output.error = std::string { "モーフィング失敗（内部エラー）: " } + e.what();
    }
    done.ms    = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - started_).count();
    done.stale = running_epoch_ != epoch_;
    if (done.stale) next_play_ = false;    // 差し替わる前の音声に対する再生の要求なので取り消す
    done.play  = running_play_ && !done.stale;
    done.rerun = std::exchange(rerun_, false);
    return done;
}
