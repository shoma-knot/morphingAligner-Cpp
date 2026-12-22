#include "app_icon.hpp"

#include <SDL3/SDL.h>

// 複数サイズの RGBA を埋め込む。ファイルとして持つと起動ディレクトリ次第で読めなく
// なるうえ、PNG デコーダも要る。アイコンは小さいので実行ファイルに焼き込む。
#include "app_icon_data.inc"

void set_window_icon(SDL_Window* window) {
    constexpr int kCount = static_cast<int>(sizeof kIconSizes / sizeof kIconSizes[0]);

    // いちばん大きいものを本体、残りを「別の大きさの同じ画像」として渡す。SDL 3.4.12 では、X11 は本体だけを使う
    // （Wayland は全部を渡す）ので、縮小して使われる前提で大きいものを本体にする。
    SDL_Surface* icon = nullptr;
    for (int i = kCount - 1; i >= 0; --i) {
        // 引数は非 const だが、読み取り専用の面として使うだけで書き換えない。
        SDL_Surface* s = SDL_CreateSurfaceFrom(kIconSizes[i], kIconSizes[i], SDL_PIXELFORMAT_RGBA32,
                                               const_cast<unsigned char*>(kIconPixels[i]), kIconSizes[i] * 4);
        if (!s) continue;
        if (!icon) {
            icon = s;
        } else {
            SDL_AddSurfaceAlternateImage(icon, s);
            SDL_DestroySurface(s);    // icon が参照を持つので、こちらの分は手放す
        }
    }
    if (!icon) return;
    // Wayland では、コンポジタが対応していないと失敗する（GNOME はデスクトップエントリのアイコンを使う）。
    SDL_SetWindowIcon(window, icon);
    SDL_DestroySurface(icon);
}
