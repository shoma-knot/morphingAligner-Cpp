#include "gl_texture.hpp"

#include <SDL3/SDL_opengl.h>

void GlTexture::reset() {
    if (id_) {
        glDeleteTextures(1, &id_);
        id_ = 0;
    }
}
