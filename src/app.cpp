#include "app.hpp"

#include <algorithm>
#include <cstddef>
#include <string>
#include <utility>
#include <vector>

#include <SDL3/SDL_opengl.h>

#include "freqscale.hpp"
#include "heatmap.hpp"
#include "log.hpp"

namespace {

// スペクトログラムは dB 値を RGBA のテクスチャに一度だけ焼き込み、毎フレームは1枚の四角形として
// 描く。ImPlot のヒートマップ（ビン×フレームのセルを毎フレーム CPU で組み立てる）だと、長い
// 音声で描画が極端に遅くなったため。

// カラーマップを 256 段に分けた色。
ColorLut colormap_lut() {
    ColorLut lut;
    for (std::size_t i = 0; i < lut.size(); ++i) {
        const ImVec4 c = ImPlot::SampleColormap(static_cast<float>(i) / 255.0f, kColormap);
        lut[i]         = { static_cast<unsigned char>(c.x * 255.0f), static_cast<unsigned char>(c.y * 255.0f),
                           static_cast<unsigned char>(c.z * 255.0f), 255 };
    }
    return lut;
}

// 画像を GL テクスチャにアップロードする（GL_LINEAR）。空の画像なら空のテクスチャ。
GlTexture upload_texture(const HeatmapImage& img) {
    if (img.empty()) return {};
    unsigned int tex = 0;
    glGenTextures(1, &tex);
    glBindTexture(GL_TEXTURE_2D, tex);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, img.width, img.height, 0, GL_RGBA, GL_UNSIGNED_BYTE, img.rgba.data());
    glBindTexture(GL_TEXTURE_2D, 0);
    return GlTexture { tex };
}

// 包絡 sp（dB で色付け）と非周期性 ap（0〜1 の値のまま色付け）のテクスチャ。
GlTexture sp_texture(const MorphChannel& ch, ValueRange db) {
    return upload_texture(make_heatmap(ch.sp(), ch.fs, /*as_db=*/true, db, colormap_lut()));
}
GlTexture ap_texture(const MorphChannel& ch) {
    return upload_texture(make_heatmap(ch.ap(), ch.fs, /*as_db=*/false, { 0.0, 1.0 }, colormap_lut()));
}

}    // namespace

void rebuild_morphed_texture(MorphState& m) {
    m.tex_sp[1].reset();
    m.tex_ap[1].reset();

    const MorphChannel& c = m.out.morphed;
    if (!m.out.ok() || c.empty()) return;
    m.tex_sp[1] = sp_texture(c, m.db_range);
    m.tex_ap[1] = ap_texture(c);
}

void rebuild_morph_bt_textures(MorphState& m) {
    for (GlTexture& t : m.tex_sp) t.reset();
    for (GlTexture& t : m.tex_ap) t.reset();

    // sp の共通 dB レンジを base/target から算出（morphed は両者の log 補間なのでレンジ内）。
    m.db_range = {};
    bool any   = false;
    for (Side s : kSides) {
        const MorphChannel* ch = m.channel(s);
        if (ch == nullptr || ch->empty()) continue;
        const ValueRange r = power_db_range(ch->sp());
        m.db_range         = any ? ValueRange { std::min(m.db_range.min, r.min), std::max(m.db_range.max, r.max) } : r;
        any                = true;
    }

    for (Side s : kSides) {
        const MorphChannel* ch = m.channel(s);
        if (ch == nullptr || ch->empty()) continue;
        const int col = s == Side::Base ? 0 : 2;    // テクスチャの列（1 は morphed）
        m.tex_sp[col] = sp_texture(*ch, m.db_range);
        m.tex_ap[col] = ap_texture(*ch);
    }

    // レンジが変わったので morphed 側も作り直す。
    rebuild_morphed_texture(m);
}

void apply_track(Track& tr, const std::string& path, AnalyzedAudio&& audio) {
    tr.channel = std::move(audio.channel);
    tr.spec    = audio.spec;
    tr.tex     = tr.channel ? sp_texture(*tr.channel, { tr.spec.db_min, tr.spec.db_max }) : GlTexture {};
    tr.f0    = tr.channel ? make_f0_curve(*tr.channel) : F0Curve {};
    tr.y_min = 0.0;    // 周波数軸の表示範囲をリセット（ERB レート）
    tr.y_max = freqscale::hz_to_erb(tr.spec.fs / 2.0);
    // ミニマップの枠を全体表示で初期化。
    tr.view_x0 = 0.0;
    tr.view_x1 = tr.spec.duration;
    tr.view_y0 = 0.0;
    tr.view_y1 = tr.y_max;
    // フォルマントと音素セグメンテーションは前の音声のものなので捨てる。フォルマントは
    // パスが変わったことを speech_controller.cpp の ensure_formants が見て、自動で推定し直す。
    tr.formants     = {};
    tr.formants_ma  = {};
    tr.formant_path.clear();    // 同じファイルを読み直した場合も推定し直させる
    tr.segmentation = {};
    tr.path         = path;
    applog::add(tr.name + " 読み込み完了: " + path);
}
