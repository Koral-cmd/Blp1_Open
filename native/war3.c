/* Warcraft III 1.26a, portable x64 adapter. Input validated before any pixel reads. */
#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif
typedef unsigned char byte;
typedef unsigned int uint;
_Static_assert(sizeof(uint)==4, "Requires 32-bit unsigned int");

/* Game.dll palette expansion tables at 0x6FAA2638 and 0x6FAA2648. */
static const byte DAT_6faa2638[] = {0,17,34,51,68,85,102,119,136,153,170,187,204,221,238,255};
static const byte DAT_6faa2648[] = {0,255};
#include "game126.inc"

API int wc_levels(uint w,uint h,uint enabled) {
    return enabled ? FUN_6f7b40b0(w,h) : 1;
}

/* FUN_6f4ddfb0: local_50[3] is supplied by the device at runtime. */
API uint wc_first_level(uint w,uint h,uint limit) {
    uint i=0;
    while (limit && (w>limit || h>limit)) {
        w >>= 1; h >>= 1; ++i;
        if (!w) w=1;
        if (!h) h=1;
    }
    return i;
}

API int wc_palette(const byte *pal, uint pal_size, const byte *src, uint size,
                   uint *out, uint capacity, uint pixels, uint depth) {
    if (!pal || !src || !out || pal_size!=1024 || !pixels || pixels>67108864 ||
        capacity < pixels*4 || (depth!=0 && depth!=1 && depth!=4 && depth!=8) ||
        size < pixels + (pixels*depth+7)/8) return 0;
    uint table[256];
    for (uint i=0; i<256; ++i) {
        const byte *p=pal+4*i;
        table[i]=(uint)p[0] | ((uint)p[1]<<8) | ((uint)p[2]<<16);
    }
    FUN_6f78aaa0(table,src,out,pixels,depth);
    return 1;
}

/* Storm #509 delegates to _strnicmp; only the ASCII suffix is needed. */
static int suffix_is(const char *s, const char *ext) {
    for (; *ext; ++s, ++ext) {
        char c = *s;
        if (c >= 'A' && c <= 'Z') c += 'a'-'A';
        if (c != *ext) return 0;
    }
    return *s == 0;
}

/* FUN_6f4dde80, called by FUN_6f4e3be0. */
API int wc_kind(const char *path) {
    const char *ext = path ? SStrChrR(path, '.') : 0;
    if (ext && suffix_is(ext,".tga")) return 0;
    if (ext && suffix_is(ext,".blp")) return 1;
    return 3;
}
