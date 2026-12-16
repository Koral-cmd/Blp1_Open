/* Warcraft III 1.26a, portable x64 adapter. Input validated before any pixel reads. */
#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif
typedef unsigned char byte;
typedef unsigned int uint;
_Static_assert(sizeof(uint)==4, "Requires 32-bit unsigned int");

/* Warcraft III palette expansion tables at 0x6FAA2638 and 0x6FAA2648. */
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

#include <string.h>
#include <stddef.h>

static uint le32(const byte *p) {
    return p[0] | ((uint)p[1]<<8) | ((uint)p[2]<<16) | ((uint)p[3]<<24);
}

typedef struct {
    uint compression, alpha, width, height, expected, count;
    uint offset[16], size[16];
} BlpHeader;

/* 6F78A800, 6F78A980. Use explicit little-endian reads instead of copying
   a fixed 1180 bytes from potentially much shorter JPEG files. */
API int wc_header(const byte *data, size_t n, BlpHeader *h) {
    if (!data || !h || n<160 || le32(data)!=0x31504c42) return 1;
    h->compression=le32(data+4);
    h->alpha=le32(data+8);
    h->width=le32(data+12);
    h->height=le32(data+16);
    if (!h->width || !h->height || h->width>32768 || h->height>32768 ||
        h->width*h->height>67108864) return 2;
    /* 6F78B4F0 selects the palette only for compression == 1. */
    if (h->compression==1 && h->alpha!=0 && h->alpha!=1 &&
        h->alpha!=4 && h->alpha!=8) return 3;
    h->expected=wc_levels(h->width,h->height,le32(data+24));
    h->count=0;
    for (uint i=0;i<h->expected && i<16;i++) {
        h->offset[i]=le32(data+28+4*i);
        h->size[i]=le32(data+92+4*i);
        if (!h->offset[i] || !h->size[i]) break;
        h->count++;
    }
    return 0;
}

/* 6F78B4F0 and 6F78B2C0. Query dimensions and allocation size first.
   Write palette BGRA or the reconstructed IJL input on the second call. */
API int wc_mip(const byte *data, size_t n, uint level, uint *info,
               void *out, size_t capacity) {
    BlpHeader h;
    int err=wc_header(data,n,&h);
    if (err) return err;
    if (!info || level>=h.count) return 4;
    uint pos=h.offset[level], size=h.size[level];
    if (pos>n || size>n-pos) return 5;
    uint w=h.width>>level, height=h.height>>level;
    info[0]=w?w:1;
    info[1]=height?height:1;
    uint pixels=info[0]*info[1];
    if (h.compression==1) {
        if (pos<1180 || size<pixels+(pixels*h.alpha+7)/8) return 6;
        info[2]=pixels*4;
        if (!out) return 0;
        if (capacity<info[2]) return 7;
        return wc_palette(data+156,1024,data+pos,size,out,info[2],pixels,h.alpha)?0:6;
    }
    uint shared=le32(data+156);
    if (pos<160 || shared>pos-160) return 8;
    if (shared>268435456 || size>268435456-shared) return 7;
    info[2]=shared+size;
    if (!out) return 0;
    if (capacity<info[2]) return 7;
    memcpy(out,data+160,shared);
    memcpy((byte *)out+shared,data+pos,size);
    return 0;
}

/* Batch queries use StormLib's own MPQ lookup (Windows x64 / Linux x64).
   Only confirmed paths cross the Python boundary. */
typedef unsigned char (*HasFile)(void *, const char *);
typedef void (*Match)(const char *);
API uint wc_search_names(void *archive, HasFile has, const char *data, size_t size,
                         const char *prefix, Match match) {
    char path[260];
    size_t base=strlen(prefix);
    if (base>=sizeof(path)) return 0;
    memcpy(path,prefix,base);
    uint checked=0;
    while (size) {
        const char *end=memchr(data,'\n',size);
        size_t len=end ? (size_t)(end-data) : size;
        size_t used=len+(end!=NULL);
        if (len && data[len-1]=='\r') --len;
        if (len && len<sizeof(path)-base) {
            size_t i=0;
            for (;i<len;i++) {
                if ((byte)data[i]<32) break;
                path[base+i]=data[i]=='/'?'\\':data[i];
            }
            if (i==len) {
                path[base+len]=0;
                ++checked;
                if (has(archive,path)) match(path);
            }
        }
        data+=used;
        size-=used;
    }
    return checked;
}
