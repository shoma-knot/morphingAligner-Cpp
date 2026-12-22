#pragma once

/// @file morph_job.hpp
/// @brief モーフィングを別スレッドで1つずつ走らせ、続けて来た要求を1回にまとめる。
///
/// スライダーを動かすと毎フレーム要求が来るので、実行中に来た分は溜めず、終わってから最新の条件で1回だけ
/// やり直す。GUI には依存しない（結果の表示や再生は呼び出し側が行う）。メソッドはすべてメインスレッドで呼ぶこと。

#include <chrono>
#include <functional>
#include <future>
#include <memory>
#include <optional>
#include <utility>
#include <vector>

#include "anchor.hpp"
#include "morphing.hpp"

class MorphJob {
public:
    // 計算の入力。ワーカーは App に触れず、これだけを使う（チャンネルは immutable なので共有し、ほかは
    // コピーを渡す。実行中に UI で編集されても結果に影響しない）。
    struct Input {
        std::shared_ptr<const MorphChannel> base, target;
        std::vector<Anchor>                 anchors;
        MorphRates                          rates;
        MorphPostOptions                    post;
    };

    // 終わったジョブ。
    struct Done {
        MorphOutput output;
        double      ms    = 0.0;      // 開始から受け取りまでの時間
        bool        stale = false;    // 実行中に invalidate された（output は捨てること）
        bool        play  = false;    // 再生を頼まれていた（stale なら常に false）
        bool        rerun = false;    // 実行中に要求が来ていた。最新の条件で request し直すこと
    };

    using Work = std::function<MorphOutput(const Input&)>;

    // 引数なしなら morphing_channels で計算する。work を渡すのは単体テスト用。
    MorphJob();
    explicit MorphJob(Work work) : work_(std::move(work)) {}

    // 計算を始める。実行中なら始めず、やり直しを予約する（予約は何度頼んでも1回分。input は使わない）。
    // play を立てると、これから始まる計算の結果を再生の対象にする。実行中に頼んだときは、実行中の古い条件の
    // 結果ではなく、やり直した結果が対象になる。
    void request(Input input, bool play);

    // base / target が差し替わったことを伝える。実行中の計算の結果は stale になる。
    void invalidate() { ++epoch_; }

    // 毎フレーム: 計算が終わっていれば結果を返す（終わっていない・実行していないなら nullopt）。
    // 計算が例外を投げたときは、output.error に理由を入れて返す。
    std::optional<Done> poll();

    bool running() const { return future_.valid(); }

private:
    Work                                  work_;
    std::future<MorphOutput>              future_;            // 実行中だけ有効
    std::chrono::steady_clock::time_point started_;
    int                                   epoch_         = 0;    // base / target の世代
    int                                   running_epoch_ = 0;    // 実行中の計算を始めたときの世代
    bool                                  running_play_  = false;    // 実行中の計算の結果を再生する
    bool                                  next_play_     = false;    // 次に始める計算の結果を再生する
    bool                                  rerun_         = false;    // 実行中に要求が来た
};
