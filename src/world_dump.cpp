#include "world_dump.hpp"

#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

#include <nlohmann/json.hpp>

#include "envelope_transport.hpp"    // FullTransportOptions

namespace world_dump {

namespace {

namespace fs = std::filesystem;



// float64 の npy（版 1.0）を書く（内部用。パスは fs::path）。shape は C 連続での形。data は shape の要素数ぶん並んだ値。
// Eigen の MatrixXd(n_bins, n_frames) は列優先なので、そのまま (n_frames, n_bins) の C 連続になる。
// tcmorph::io::SaveNpy と同じ形式だが、Windows で日本語のパスを開けるよう u8path を通し、失敗を返す。
Status write_npy_path(const fs::path& path, const std::vector<std::size_t>& shape, const double* data) {
    std::string dims;
    std::size_t n = 1;
    for (const std::size_t d : shape) {
        dims += std::to_string(d) + ", ";
        n *= d;
    }
    if (shape.size() > 1) dims.erase(dims.size() - 2);    // 2次元以上は末尾の ", " を外す（1次元は "(n,)" の形）
    else dims.erase(dims.size() - 1);
    std::string header = "{'descr': '<f8', 'fortran_order': False, 'shape': (" + dims + "), }";
    // 先頭の 10 バイト（マジック・版・ヘッダ長）と合わせて 64 バイトの倍数にそろえ、改行で終える。
    while ((10 + header.size() + 1) % 64 != 0) header += ' ';
    header += '\n';
    const auto hlen = static_cast<std::uint16_t>(header.size());

    std::ofstream os(path, std::ios::binary);
    if (!os) return Status::failure("開けません: " + path.u8string());
    os.write("\x93NUMPY", 6);
    os.put(1).put(0);
    const char hl[2] = { static_cast<char>(hlen & 0xff), static_cast<char>(hlen >> 8) };    // リトルエンディアン
    os.write(hl, 2);
    os.write(header.data(), static_cast<std::streamsize>(header.size()));
    os.write(reinterpret_cast<const char*>(data), static_cast<std::streamsize>(n * sizeof(double)));
    if (!os) return Status::failure("書けません: " + path.u8string());
    return {};
}

}    // namespace

Status write_npy(const std::string& path, const std::vector<std::size_t>& shape, const double* data) {
    try {
        return write_npy_path(fs::u8path(path), shape, data);
    } catch (const std::exception& e) {
        return Status::failure(e.what());
    }
}

bool enabled() {
    static const bool on = [] {
        const char* v = std::getenv(kEnvName);
        return v != nullptr && *v != '\0' && std::string(v) != "0";
    }();
    return on;
}

std::string stem_of(const std::string& wav_path) {
    return fs::u8path(wav_path).stem().u8string();
}

Status write(const std::string& wav_path, const MorphOutput& o, double gain) {
    const MorphChannel& c = o.morphed;
    if (!o.ok() || c.empty()) return Status::failure("書き出す合成パラメータがありません");

    try {
        const fs::path    wav  = fs::u8path(wav_path);
        const fs::path    dir  = wav.parent_path();
        const std::string stem = wav.stem().u8string();
        const auto        file = [&](const char* suffix) { return dir / fs::u8path(stem + suffix); };

        const auto n_frames = static_cast<std::size_t>(c.f0().size());
        const auto n_bins   = static_cast<std::size_t>(c.sp().rows());
        if (static_cast<std::size_t>(c.sp().cols()) != n_frames || c.ap().rows() != c.sp().rows()
            || c.ap().cols() != c.sp().cols())
            return Status::failure("f0 / sp / ap のフレーム数かビン数がそろっていません");

        if (Status st = write_npy_path(file(".f0.npy"), { n_frames }, c.f0().data()); !st.ok()) return st;
        if (Status st = write_npy_path(file(".sp.npy"), { n_frames, n_bins }, c.sp().data()); !st.ok()) return st;
        if (Status st = write_npy_path(file(".ap.npy"), { n_frames, n_bins }, c.ap().data()); !st.ok()) return st;

        const Eigen::VectorXd& tp = c.world.source_parameter.temporal_positions;
        nlohmann::json rates = nlohmann::json::object();
        for (const MorphAxis& a : kMorphAxes) rates[a.key] = o.rates.*a.rate;

        nlohmann::json j;
        j["wav"]             = wav.filename().u8string();
        j["files"]           = { { "f0", stem + ".f0.npy" }, { "sp", stem + ".sp.npy" }, { "ap", stem + ".ap.npy" } };
        j["dtype"]           = "float64";
        j["layout"]          = "f0: (n_frames,)、sp / ap: (n_frames, n_bins)。sp は線形パワー";
        j["fs"]              = c.fs;
        j["fft_size"]        = c.fft_size;
        j["frame_period_ms"] = c.frame_period;
        j["n_frames"]        = n_frames;
        j["n_bins"]          = n_bins;
        j["y_length"]        = o.wave.size();    // 合成した波形のサンプル数
        j["temporal_positions"] = std::vector<double>(tp.data(), tp.data() + tp.size());
        j["rates"]           = rates;
        j["envelope_mix"]    = envelope_mix_name(o.post.envelope);
        if (o.post.envelope == EnvelopeMix::Transport) {
            j["transport_gamma"]    = o.post.transport_gamma;
            j["transport_range_hz"] = { o.post.transport_lo_hz, o.post.transport_hi_hz };
        } else if (o.post.envelope == EnvelopeMix::TransportFull) {
            const FullTransportOptions f;    // 値は固定（既定値）
            j["transport_gamma"]    = f.gamma;
            j["transport_range_hz"] = { f.lo_hz, std::min(f.hi_hz, c.fs / 2.0) };
            j["transport_full"]     = { { "order", f.order }, { "sigma", f.sigma }, { "taper", f.taper }, { "nu", f.nu } };
        }
        j["gain"] = gain;    // WAV の波形に掛けた倍率（パラメータには掛かっていない）

        std::ofstream os(file(".world.json"), std::ios::binary);
        if (!os) return Status::failure("開けません: " + file(".world.json").u8string());
        os << j.dump(2) << '\n';
        if (!os) return Status::failure("書けません: " + file(".world.json").u8string());
    } catch (const std::exception& e) {
        return Status::failure(e.what());
    }
    return {};
}

}    // namespace world_dump
