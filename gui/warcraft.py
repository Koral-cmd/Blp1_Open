"""Warcraft III 1.26a BLP1 loader and CSimpleTexture UI preview."""
import ctypes as c
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import struct
import sys
from PIL import Image, ImageChops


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
    return lib


def header(data):
    # FUN_6f78a800 and FUN_6f78a980. Avoid copying beyond a short JPEG header.
    if len(data)<160 or data[:4]!=b"BLP1":
        raise ValueError("Ожидается заголовок BLP1")
    comp,depth,w,h,_,flags = struct.unpack_from("<6I",data,4)
    if not w or not h or w*h>67108864 or max(w,h)>32768:
        raise ValueError("Размер текстуры вне безопасных пределов просмотра")
    # Some BLP1 JPEG writers use flag 6. The fourth JPEG component
    # stores byte samples, not a packed 6-bit palette alpha plane.
    if comp == 0 and depth == 6:
        depth = 8
    if comp not in (0,1) or depth not in (0,1,4,8):
        raise ValueError("Неизвестный тип сжатия или Alpha BLP1")
    expected = core().wc_levels(w,h,flags)
    offsets = struct.unpack_from("<16I",data,28)
    sizes = struct.unpack_from("<16I",data,92)
    levels = []
    for pos,size in zip(offsets[:expected],sizes):
        if not pos or not size:
            break
        levels.append((pos,size))
    meta = dict(format="BLP1",width=w,height=h,alpha=depth,mips=len(levels),
                expected=expected,codec="Палитра 1.26a" if comp else "JPEG • Pillow")
    return meta,levels,comp


def decode_blp(source,mip=0):
    data = source if isinstance(source,bytes) else Path(source).read_bytes()
    meta,levels,comp = header(data)
    if not 0<=mip<len(levels):
        raise ValueError(f"Отсутствует mipmap {mip}")
    w,h = max(1,meta["width"]>>mip),max(1,meta["height"]>>mip)
    pos,size = levels[mip]
    if pos+size>len(data):
        raise ValueError(f"Mipmap {mip} выходит за границы файла")
    depth = meta["alpha"]
    if comp == 1:
        if pos<1180 or size<w*h+(w*h*depth+7)//8:
            raise ValueError(f"Неполная палитра или Alpha на уровне {mip}")
        out = (c.c_uint32*(w*h))()
        if not core().wc_palette(data[156:1180],1024,data[pos:pos+size],size,
                                 out,c.sizeof(out),w*h,depth):
            raise ValueError("Ошибка декодирования BLP1")
        image = Image.frombytes("RGBA",(w,h),bytes(out),"raw","BGRA")
    else:
        # FUN_6f78b2c0 joins the shared JPEG header to exactly one scan.
        end = 160+struct.unpack_from("<I",data,156)[0]
        if end>pos:
            raise ValueError("Заголовок JPEG пересекает mipmap")
        with Image.open(BytesIO(data[160:end]+data[pos:pos+size]),formats=["JPEG"]) as jpeg:
            if jpeg.size!=(w,h):
                raise ValueError(f"Размер JPEG не совпадает с mipmap {mip}")
            if jpeg.mode=="CMYK":
                # Pillow exposes inverted CMYK for a four-component JPEG.
                # Warcraft stores raw B,G,R,A samples instead of printing inks.
                b,g,r,a = (ImageChops.invert(channel) for channel in jpeg.split())
                image = Image.merge("RGBA",(r,g,b,a))
            else:
                image = jpeg.convert("RGBA")
            if not depth:
                image.putalpha(255)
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
            meta,levels,_ = header(data)
            first = core().wc_first_level(meta["width"],meta["height"],limit)
            if len(levels)!=meta["expected"]:
                raise ValueError(f'Неполная цепочка mipmap ({len(levels)} из {meta["expected"]})')
            if first>=len(levels):
                raise ValueError("Нет уровня под выбранный предел размера")
            # FUN_6f78b560 loads every remaining level, including the last 1×1.
            images = [decode_blp(data,i)[0] for i in range(first,len(levels))]
            notes.append(f'{meta["codec"]} • Alpha {meta["alpha"]} бит')
            if not data[4]:
                notes.append("JPEG декодирован без IJL15. Возможны отличия пикселей.")
            return images,first,name,notes
        except (OSError,ValueError,KeyError,Image.DecompressionBombError) as exc:
            notes.append(f"{name} — {exc}")
    return [Image.new("RGBA",(1,1),(0,255,0,255))],0,None,notes
