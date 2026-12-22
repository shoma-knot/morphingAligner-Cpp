#include "heatmap.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>

#include "freqscale.hpp"

namespace {

double to_db(double power) {
    return 10.0 * std::log10(std::max(power, 1e-12));
}

}    // namespace

ValueRange power_db_range(const Eigen::MatrixXd& power) {
    // log は単調なので、最小/最大の係数から dB の範囲が決まる。
    return { to_db(power.minCoeff()), to_db(power.maxCoeff()) };
}

HeatmapImage make_heatmap(const Eigen::MatrixXd& data, int fs, bool as_db, ValueRange range, const ColorLut& lut) {
    const int H = static_cast<int>(data.rows());    // 周波数ビン数
    const int W = static_cast<int>(data.cols());    // フレーム数
    if (H < 2 || W < 1) return {};

    const double span    = range.max > range.min ? range.max - range.min : 1.0;
    const double nyquist = fs / 2.0;
    const double erb_max = freqscale::hz_to_erb(nyquist);

    // 線形ビン b・フレーム t の値（as_db なら dB に変換してから補間する）。
    const auto value_at = [&](int b, int t) { return as_db ? to_db(data(b, t)) : data(b, t); };

    HeatmapImage img;
    img.width  = W;
    img.height = H;
    img.rgba.resize(static_cast<std::size_t>(H) * W * 4);
    for (int r = 0; r < H; ++r) {
        const double erb  = erb_max * (1.0 - static_cast<double>(r) / (H - 1));    // 行0=最大ERB
        const double hz   = freqscale::erb_to_hz(erb);
        const double binf = hz / nyquist * (H - 1);
        const int    b0   = std::clamp(static_cast<int>(std::floor(binf)), 0, H - 1);
        const int    b1   = std::min(b0 + 1, H - 1);
        const double fr   = std::clamp(binf - b0, 0.0, 1.0);
        for (int t = 0; t < W; ++t) {
            const double v = value_at(b0, t) + (value_at(b1, t) - value_at(b0, t)) * fr;
            const double u = std::clamp((v - range.min) / span, 0.0, 1.0);
            const auto&  c = lut[static_cast<std::size_t>(u * 255.0)];
            std::copy(c.begin(), c.end(), &img.rgba[(static_cast<std::size_t>(r) * W + t) * 4]);
        }
    }
    return img;
}
