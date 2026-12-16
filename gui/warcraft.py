"""Warcraft III 1.26a BLP1 loader and CSimpleTexture UI preview."""
import ctypes as c
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import sys
from PIL import Image, ImageChops


class BlpHeader(c.Structure):
    _fields_ = [(name,c.c_uint32) for name in
                ("compression","alpha","width","height","expected","count")] + [
                ("offset",c.c_uint32*16),("size",c.c_uint32*16)]


@lru_cache(maxsize=1)
def core():
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    name = "war3.dll" if sys.platform == "win32" else "libwar3.so"
    try:
        lib = c.CDLL(str(root / "native" / name))
    except OSError as exc:
        raise RuntimeError("Соберите модуль Warcraft III командой python native/build.py") from exc
    u = c.c_uint32
    lib.wc_levels.argtypes = lib.wc_first_level.argtypes = [u,u,u]
    lib.wc_kind.argtypes = [c.c_char_p]
    lib.wc_palette.argtypes = [c.c_char_p,u,c.c_char_p,u,c.c_void_p,u,u,u]
    lib.wc_header.argtypes = [c.c_char_p,c.c_size_t,c.POINTER(BlpHeader)]
    lib.wc_mip.argtypes = [c.c_char_p,c.c_size_t,u,c.POINTER(u),c.c_void_p,c.c_size_t]
    return lib


def check(code):
    if code:
        raise ValueError(("", "Ожидается заголовок BLP1",
            "Размер текстуры вне безопасных пределов просмотра",
            "Неизвестная глубина Alpha в палитровом BLP1",
            "Отсутствует mipmap", "Mipmap выходит за границы файла",
            "Неполная палитра или Alpha", "Недопустимый размер буфера BLP1",
            "Заголовок JPEG пересекает mipmap")[code])


def header(data):
    h = BlpHeader()
    check(core().wc_header(data,len(data),c.byref(h)))
    levels = [(h.offset[i],h.size[i]) for i in range(h.count)]
    palette = h.compression == 1
    meta = dict(format="BLP1",width=h.width,height=h.height,
                alpha=h.alpha if palette else 8,raw_alpha=h.alpha,
                mips=h.count,expected=h.expected,
                codec="Палитра 1.26a" if palette else "JPEG • Pillow")
    return meta,levels,h.compression


def decode_blp(source,mip=0):
    data = source if isinstance(source,bytes) else Path(source).read_bytes()
    meta,levels,comp = header(data)
    if not 0<=mip<len(levels):
        raise ValueError(f"Отсутствует mipmap {mip}")
    info = (c.c_uint32*3)()
    read = core().wc_mip
    check(read(data,len(data),mip,info,None,0))
    w,h,size = info
    buf = (c.c_uint32*((size+3)//4))()
    check(read(data,len(data),mip,info,buf,size))
    if comp == 1:
        image = Image.frombytes("RGBA",(w,h),bytes(buf),"raw","BGRA")
    else:
        with Image.open(BytesIO(memoryview(buf).cast("B")[:size]),formats=["JPEG"]) as jpeg:
            if jpeg.size!=(w,h):
                raise ValueError(f"Размер JPEG не совпадает с mipmap {mip}")
            if jpeg.mode=="CMYK":
                # Pillow exposes inverted CMYK for a four-component JPEG.
                # Warcraft stores raw B,G,R,A samples instead of printing inks.
                b,g,r,a = (ImageChops.invert(channel) for channel in jpeg.split())
                image = Image.merge("RGBA",(r,g,b,a))
            else:
                image = jpeg.convert("RGBA")
                meta["alpha"] = 0
    return image,meta


def candidates(path):
    # CSimpleTexture_SetFile, not a general rule for every model material.
    first = path if path[-4:-3]=="." else path+".blp"
    yield first
    yield first[:-4]+(".blp" if core().wc_kind(first.encode())==0 else ".tga")


def inspect_texture(path,read,limit=0):
    notes = []
    for name in candidates(path):
        try:
            kind = core().wc_kind(name.encode())
            if kind==3:
                raise ValueError("Загрузчик интерфейса принимает BLP1 или TGA")
            data = read(name)
            if kind==0:
                with Image.open(BytesIO(data),formats=["TGA"]) as img:
                    return [img.convert("RGBA")],0,name,notes+["TGA • Pillow"]
            meta,levels,comp = header(data)
            first = core().wc_first_level(meta["width"],meta["height"],limit)
            if len(levels)!=meta["expected"]:
                raise ValueError(f'Неполная цепочка mipmap ({len(levels)} из {meta["expected"]})')
            if first>=len(levels):
                raise ValueError("Нет уровня под выбранный предел размера")
            # FUN_6f78b560 loads every remaining level, including the last 1×1.
            image,meta = decode_blp(data,first)
            images = [image]+[decode_blp(data,i)[0] for i in range(first+1,len(levels))]
            notes.append(f'{meta["codec"]} • Alpha {meta["alpha"]} бит')
            if comp!=1:
                notes.append("JPEG декодирован без IJL15. Возможны отличия пикселей.")
            return images,first,name,notes
        except (OSError,ValueError,KeyError,Image.DecompressionBombError) as exc:
            notes.append(f"{name} — {exc}")
    return [Image.new("RGBA",(1,1),(0,255,0,255))],0,None,notes
