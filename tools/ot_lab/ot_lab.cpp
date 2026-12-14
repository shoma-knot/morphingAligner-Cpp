/// @file ot_lab.cpp
/// @brief 包絡の OT（変位補間）の改良を Python で試すための入口と出口（開発用。配布物には含めない）。
///
///   ot_lab dump <セッション> --out <フォルダ> [--rate r | --rates tx=..,fx=..,fo=..,sl=..,ap=..]
///               [--gamma γ] [--range 下限-上限] [--anchors all|time]
///     モーフィングの率を1つ決め、OT にかける前の入力と、現行の OT の出力をまとめて書き出す。
///     --anchors time なら周波数アンカーを外す（時間アンカーだけで揃える。周波数軸はワープしない）。
///       ref.npy / tgt.npy … 揃えた base / target の包絡（sl = 0 / 1 で合成したもの）(n_frames, n_bins)
///       avg.npy           … tcmorph の平均（「平均」のときに合成に渡す包絡）
///       ot.npy            … 現行の OT で補間した包絡（照合の正解）
///       f0.npy / ap.npy   … 合成に渡す F0 と非周期性（sl によらない）
///       bands.npy         … 運ぶ帯 (K, 5)。各行は [フレーム, a_ref, b_ref, a_tgt, b_tgt]（bin の単位の実数）
///       frame_state.npy   … フレームごとの帯の決まり方 (n_frames,)。0 = 無音、1 = 帯を決められない、
///                            2 = 狭すぎて運ぶ帯が無い、3 = 帯を運ぶ
///       src_time.npy      … 各フレームが当たる base / target の時刻 [s] (n_frames, 2)
///       vuv.npy           … そこでの base / target の有声（1）・無声（0）(n_frames, 2)
///       ref.wav / tgt.wav / avg.wav / ot.wav … それぞれを合成した音
///       meta.json         … 合成に要る値と、率・γ・範囲・フレーム時刻などの記録
///   ot_lab synth <dump のフォルダ> <sp.npy> <出力.wav>
///     dump のフォルダの f0 / ap と、sp.npy の包絡（線形パワー、(n_frames, n_bins)）を WORLD で合成する。
///     アプリと同じ Synthesis を同じ引数で呼ぶ。

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>

#include <Eigen/Core>
#include <nlohmann/json.hpp>

#include "analysis.hpp"
#include "anchor.hpp"
#include "cli_common.hpp"
#include "envelope_transport.hpp"
#include "morphing.hpp"
#include "world/synthesis.h"
#include "world_dump.hpp"

namespace fs = std::filesystem;
using Eigen::MatrixXd;

namespace {

int usage() {
    std::fputs(
      "使い方:\n"
      "  ot_lab dump <セッション> --out <フォルダ> [--rate r | --rates tx=..,fx=..,fo=..,sl=..,ap=..]\n"
      "              [--gamma γ] [--range 下限-上限] [--anchors all|time]\n"
      "  ot_lab synth <dump のフォルダ> <sp.npy> <出力.wav>\n",
      stderr);
    return 2;
}

[[noreturn]] void die(const std::string& msg) {
    std::fprintf(stderr, "エラー: %s\n", msg.c_str());
    std::exit(1);
}

void check(const Status& st, const std::string& what) {
    if (!st.ok()) die(what + ": " + st.error);
}

// MatrixXd(n_bins, n_frames) を (n_frames, n_bins) の npy に書く。
void save_matrix(const fs::path& path, const MatrixXd& m) {
    check(world_dump::write_npy(path.u8string(),
                                { static_cast<std::size_t>(m.cols()), static_cast<std::size_t>(m.rows()) }, m.data()),
          "npy を書けません");
}

// float64・C 連続の npy を読む（ot_lab と numpy.save が書く形だけを扱う）。
std::vector<double> read_npy(const fs::path& path, std::vector<std::size_t>& shape) {
    std::ifstream is(path, std::ios::binary);
    if (!is) die("開けません: " + path.u8string());
    char magic[8];
    is.read(magic, 8);
    if (!is || std::memcmp(magic, "\x93NUMPY", 6) != 0) die("npy ではありません: " + path.u8string());
    std::size_t hlen = 0;
    if (magic[6] == 1) {
        unsigned char b[2];
        is.read(reinterpret_cast<char*>(b), 2);
        hlen = b[0] | (b[1] << 8);
    } else {
        unsigned char b[4];
        is.read(reinterpret_cast<char*>(b), 4);
        hlen = b[0] | (b[1] << 8) | (b[2] << 16) | (static_cast<std::size_t>(b[3]) << 24);
    }
    std::string header(hlen, '\0');
    is.read(header.data(), static_cast<std::streamsize>(hlen));
    if (header.find("'<f8'") == std::string::npos) die("float64 ではありません: " + path.u8string());
    if (header.find("'fortran_order': False") == std::string::npos) die("C 連続ではありません: " + path.u8string());
    const auto open = header.find('(', header.find("'shape'")), close = header.find(')', open);
    shape.clear();
    std::stringstream dims(header.substr(open + 1, close - open - 1));
    std::string       tok;
    std::size_t       n = 1;
    while (std::getline(dims, tok, ','))
        if (tok.find_first_not_of(' ') != std::string::npos) {
            shape.push_back(std::stoul(tok));
            n *= shape.back();
        }
    std::vector<double> v(n);
    is.read(reinterpret_cast<char*>(v.data()), static_cast<std::streamsize>(n * sizeof(double)));
    if (!is) die("読めません: " + path.u8string());
    return v;
}

// アプリ（morphing_channels）と同じ引数で WORLD の Synthesis を呼ぶ。sp / ap は (n_frames, n_bins) の C 連続。
std::vector<double> synthesize(const std::vector<double>& f0, const double* sp, const double* ap, std::size_t n_bins,
                               int fft_size, int fs, int y_length) {
    const int                  M = static_cast<int>(f0.size());
    std::vector<const double*> spp(M), app(M);
    for (int i = 0; i < M; ++i) {
        spp[i] = sp + static_cast<std::size_t>(i) * n_bins;
        app[i] = ap + static_cast<std::size_t>(i) * n_bins;
    }
    std::vector<double> y(static_cast<std::size_t>(y_length), 0.0);
    Synthesis(f0.data(), M, spp.data(), app.data(), fft_size, kFramePeriodMs, fs, y_length, y.data());
    return y;
}

bool parse_rates(const std::string& s, MorphRates& r) {
    std::stringstream ss(s);
    std::string       item;
    while (std::getline(ss, item, ',')) {
        const auto eq = item.find('=');
        if (eq == std::string::npos) return false;
        const std::string key = item.substr(0, eq);
        bool              hit = false;
        for (const MorphAxis& a : kMorphAxes)
            if (key == a.key) {
                r.*a.rate = std::stod(item.substr(eq + 1));
                hit       = true;
            }
        if (!hit) return false;
    }
    return true;
}

int run_dump(int argc, char** argv) {
    if (argc < 3) return usage();
    const std::string session = argv[2];
    std::string       out;
    MorphRates        rates = MorphRates::uniform(0.5);
    MorphPostOptions  post;
    std::string       anchor_mode = "all";
    for (int i = 3; i < argc; ++i) {
        const std::string a    = argv[i];
        const auto        next = [&]() -> std::string {
            if (i + 1 >= argc) die(a + " に値がありません");
            return argv[++i];
        };
        if (a == "--out") out = next();
        else if (a == "--rate") rates = MorphRates::uniform(std::stod(next()));
        else if (a == "--rates") {
            if (!parse_rates(next(), rates)) die("--rates を読めません");
        } else if (a == "--gamma") post.transport_gamma = std::stod(next());
        else if (a == "--range") {
            const std::string v    = next();
            const auto        dash = v.find('-');
            if (dash == std::string::npos) die("--range は 下限-上限 の形で書いてください");
            post.transport_lo_hz = std::stod(v.substr(0, dash));
            post.transport_hi_hz = std::stod(v.substr(dash + 1));
        } else if (a == "--anchors") {
            anchor_mode = next();
            if (anchor_mode != "all" && anchor_mode != "time") die("--anchors は all か time です");
        } else {
            std::fprintf(stderr, "知らないオプション: %s\n", a.c_str());
            return usage();
        }
    }
    if (out.empty()) return usage();

    Result<SessionFile> sf = cli::read_session_file(session, stderr);
    if (!sf.ok()) die(sf.error);
    if (sf.value.anchors_only) die("音声のパスがありません（tcmorph のアンカー形式は convert でセッションにしてください）");
    if (anchor_mode == "time")
        for (Anchor& a : sf.value.anchors) a.freqs.clear();    // 周波数アンカーを外す

    MorphChannel ch[2];
    const std::string paths[2] = { sf.value.base_path, sf.value.target_path };
    for (int k = 0; k < 2; ++k) {
        std::fprintf(stderr, "解析中: %s\n", paths[k].c_str());
        Result<MorphChannel> c = analyze_channel(paths[k]);
        if (!c.ok()) die("解析できません: " + c.error);
        ch[k] = std::move(c.value);
    }
    const MorphChannel& B = ch[0];
    const MorphChannel& T = ch[1];

    // ref / tgt は sl = 0 / 1、avg は平均、ot は現行の OT（morphing_channels の中と同じ組み立て）。
    const auto run = [&](double sl, EnvelopeMix mix) {
        MorphRates r = rates;
        r.sl         = sl;
        MorphPostOptions p = post;
        p.envelope         = mix;
        MorphOutput o      = morphing_channels(B, T, sf.value.anchors, r, p);
        if (!o.ok()) die(o.error);
        return o;
    };
    const MorphOutput o_ref = run(0.0, EnvelopeMix::Average);
    const MorphOutput o_tgt = run(1.0, EnvelopeMix::Average);
    const MorphOutput o_avg = run(rates.sl, EnvelopeMix::Average);
    const MorphOutput o_ot  = run(rates.sl, EnvelopeMix::Transport);
    for (const std::string& w : o_ot.warnings) std::fprintf(stderr, "警告: %s\n", w.c_str());

    // 帯（transport_envelopes と同じ引数。morphing_channels の中の呼び出しに合わせる）。
    const Eigen::VectorXd& tb      = B.world.source_parameter.temporal_positions;
    const Eigen::VectorXd& tt      = T.world.source_parameter.temporal_positions;
    const double           nyquist = B.fs / 2.0;
    const AnchorMatrices   am      = build_anchor_matrices(sf.value.anchors, tb[tb.size() - 1], tt[tt.size() - 1], nyquist);
    const double           frame_s = tb.size() >= 2 ? tb[1] - tb[0] : kFramePeriodMs / 1000.0;
    MorphRates             rc      = rates;
    for (const MorphAxis& a : kMorphAxes) rc.*a.rate = std::clamp(rc.*a.rate, 0.0, 1.0);
    const std::vector<FrameBands> plan =
      plan_transport_bands(o_avg.morphed.sp(), o_ref.morphed.sp(), o_tgt.morphed.sp(), am, tb[tb.size() - 1],
                           tt[tt.size() - 1], frame_s, rc, B.fs, post.transport_lo_hz, post.transport_hi_hz);

    const fs::path dir = fs::u8path(out);
    std::error_code ec;
    fs::create_directories(dir, ec);

    save_matrix(dir / "ref.npy", o_ref.morphed.sp());
    save_matrix(dir / "tgt.npy", o_tgt.morphed.sp());
    save_matrix(dir / "avg.npy", o_avg.morphed.sp());
    save_matrix(dir / "ot.npy", o_ot.morphed.sp());
    save_matrix(dir / "ap.npy", o_avg.morphed.ap());
    const Eigen::VectorXd& f0 = o_avg.morphed.f0();
    check(world_dump::write_npy((dir / "f0.npy").u8string(), { static_cast<std::size_t>(f0.size()) }, f0.data()),
          "npy を書けません");

    const std::size_t   n_frames = static_cast<std::size_t>(f0.size());
    std::vector<double> state(n_frames, 0.0), bands;
    std::size_t         n_bands = 0;
    for (std::size_t j = 0; j < plan.size(); ++j) {
        state[j] = static_cast<double>(plan[j].state);
        for (const TransportBand& b : plan[j].bands) {
            bands.insert(bands.end(), { static_cast<double>(j), b.a_ref, b.b_ref, b.a_tgt, b.b_tgt });
            ++n_bands;
        }
    }
    check(world_dump::write_npy((dir / "frame_state.npy").u8string(), { n_frames }, state.data()), "npy を書けません");

    // モーフ後の各フレームが base / target のどの時刻に当たるか（tcmorph と同じく、時間アンカーの区間の長さを tx で
    // 幾何補間して積み上げ、区間の中は線形）と、そこでの有声・無声（元の解析の vuv、いちばん近いフレーム）。
    // モーフ後の vuv は tcmorph が全フレーム有声にする（MATLAB 版の再現）ので、指標の有声の判定にはこちらを使う。
    {
        const Eigen::Index  na = am.t_ref.size();
        std::vector<double> ta { 0.0 }, sr { 0.0 }, st { 0.0 };
        for (Eigen::Index k = 0; k <= na; ++k) {
            const double tr = k < na ? am.t_ref[k] : tb[tb.size() - 1];
            const double tt_ = k < na ? am.t_tgt[k] : tt[tt.size() - 1];
            const double dr = tr - sr.back(), dt = tt_ - st.back();
            if (!(dr > 0.0 && dt > 0.0)) die("時間アンカーの順序が逆です");
            ta.push_back(ta.back() + std::exp((1.0 - rc.tx) * std::log(dr) + rc.tx * std::log(dt)));
            sr.push_back(tr);
            st.push_back(tt_);
        }
        const auto vuv_at = [](const MorphChannel& ch, double t) {
            const Eigen::VectorXd& v  = ch.world.source_parameter.vuv;
            const double           fp = ch.frame_period / 1000.0;
            const Eigen::Index     i  = std::clamp<Eigen::Index>(static_cast<Eigen::Index>(std::lround(t / fp)), 0, v.size() - 1);
            return v.size() > 0 ? v[i] : 1.0;
        };
        std::vector<double> src(n_frames * 2), vuv(n_frames * 2);
        for (std::size_t j = 0; j < n_frames; ++j) {
            const double t  = static_cast<double>(j) * frame_s;
            std::size_t  ii = 0;
            while (ii + 2 < ta.size() && ta[ii + 1] <= t) ++ii;
            const double frac = std::clamp((t - ta[ii]) / (ta[ii + 1] - ta[ii]), 0.0, 1.0);
            src[2 * j]        = sr[ii] + frac * (sr[ii + 1] - sr[ii]);
            src[2 * j + 1]    = st[ii] + frac * (st[ii + 1] - st[ii]);
            vuv[2 * j]        = vuv_at(B, src[2 * j]);
            vuv[2 * j + 1]    = vuv_at(T, src[2 * j + 1]);
        }
        check(world_dump::write_npy((dir / "src_time.npy").u8string(), { n_frames, 2 }, src.data()), "npy を書けません");
        check(world_dump::write_npy((dir / "vuv.npy").u8string(), { n_frames, 2 }, vuv.data()), "npy を書けません");
    }
    check(world_dump::write_npy((dir / "bands.npy").u8string(), { n_bands, 5 }, bands.data()), "npy を書けません");

    for (const auto& [name, o] : { std::pair { "ref", &o_ref }, std::pair { "tgt", &o_tgt }, std::pair { "avg", &o_avg },
                                   std::pair { "ot", &o_ot } })
        check(write_wav((dir / (std::string { name } + ".wav")).u8string(), o->wave, o->fs), "WAV を書けません");

    const MorphChannel&    c  = o_avg.morphed;
    const Eigen::VectorXd& tp = c.world.source_parameter.temporal_positions;
    nlohmann::json         rj = nlohmann::json::object();
    for (const MorphAxis& a : kMorphAxes) rj[a.key] = rc.*a.rate;
    nlohmann::json j;
    j["session"]            = fs::absolute(fs::u8path(session)).u8string();
    j["anchors"]            = anchor_mode;    // all = セッションのまま、time = 周波数アンカーを外した
    j["base"]               = sf.value.base_path;
    j["target"]             = sf.value.target_path;
    j["fs"]                 = c.fs;
    j["fft_size"]           = c.fft_size;
    j["frame_period_ms"]    = c.frame_period;
    j["n_frames"]           = n_frames;
    j["n_bins"]             = c.sp().rows();
    j["y_length"]           = o_avg.wave.size();
    j["temporal_positions"] = std::vector<double>(tp.data(), tp.data() + tp.size());
    j["rates"]              = rj;
    j["transport_gamma"]    = post.transport_gamma;
    j["transport_range_hz"] = { post.transport_lo_hz, post.transport_hi_hz };
    // OT の帯の周波数の目盛り（bin b が b * hz_per_bin Hz。tcmorph の中間の軸）。
    j["hz_per_bin"]         = B.fs / (2.0 * static_cast<double>(c.sp().rows()));
    j["transport_stats"]    = { { "frames", o_ot.transport_frames },
                                { "bands", o_ot.transport_bands },
                                { "skipped", o_ot.transport_skipped } };
    j["frame_state_names"]  = { "silent", "skipped", "no_band", "bands" };
    std::ofstream os(dir / "meta.json", std::ios::binary);
    os << j.dump(2) << '\n';
    if (!os) die("meta.json を書けません");

    std::fprintf(stderr, "書き出しました: %s（%zu フレーム、OT で運ぶフレーム %d、帯 %zu）\n", dir.u8string().c_str(),
                 n_frames, o_ot.transport_frames, n_bands);
    return 0;
}

int run_synth(int argc, char** argv) {
    if (argc != 5) return usage();
    const fs::path dir = fs::u8path(argv[2]);
    std::ifstream  is(dir / "meta.json", std::ios::binary);
    if (!is) die("meta.json がありません: " + dir.u8string());
    const nlohmann::json meta = nlohmann::json::parse(is);

    std::vector<std::size_t> s_f0, s_ap, s_sp;
    const std::vector<double> f0 = read_npy(dir / "f0.npy", s_f0);
    const std::vector<double> ap = read_npy(dir / "ap.npy", s_ap);
    const std::vector<double> sp = read_npy(fs::u8path(argv[3]), s_sp);
    if (s_sp != s_ap || s_ap.size() != 2 || s_ap[0] != f0.size())
        die("sp の形が dump と合いません（(n_frames, n_bins) にしてください）");

    const int fs_ = meta.at("fs").get<int>();
    const std::vector<double> y =
      synthesize(f0, sp.data(), ap.data(), s_ap[1], meta.at("fft_size").get<int>(), fs_, meta.at("y_length").get<int>());
    check(write_wav(argv[4], y, fs_), "WAV を書けません");
    return 0;
}

}    // namespace

int main(int argc, char** argv) {
    if (argc < 2) return usage();
    const std::string cmd = argv[1];
    if (cmd == "dump") return run_dump(argc, argv);
    if (cmd == "synth") return run_synth(argc, argv);
    return usage();
}
