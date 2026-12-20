"""2D texture containers. ISPC compression with Pillow decoding."""
import struct
from io import BytesIO
from PIL import Image
import ispc_texcomp as ispc

DXT = {"DXT1": (1, 0), "DXT3": (4, 1), "DXT5": (8, 7)}


def put(buf, pos, number):
    struct.pack_into("<I", buf, pos, number)


def uint(buf, pos):
    return struct.unpack_from("<I", buf, pos)[0]


def compress(im, codec):
    # ISPC expects complete 4x4 blocks, including the smallest mip levels.
    w, h = im.size
    pw, ph = (w+3)&~3, (h+3)&~3
    if (w,h) != (pw,ph):
        padded = Image.new("RGBA", (pw,ph))
        padded.paste(im)
        if pw > w:
            padded.paste(im.crop((w-1,0,w,h)).resize((pw-w,h)), (w,0))
        if ph > h:
            padded.paste(padded.crop((0,h-1,pw,h)).resize((pw,ph-h)), (0,h))
        im = padded
    surface = ispc.RGBASurface(im.tobytes(), pw, ph)
    if codec == "DXT1":
        blocks = ispc.compress_blocks_bc1(surface)[:pw*ph//2]
    else:
        blocks = ispc.compress_blocks_bc3(surface)
    return fix_alpha(blocks, im, codec)


def fix_alpha(blocks, im, codec):
    # Supply BC1 punch-through transparency or replace BC3 alpha with BC2 nibbles.
    if codec == "DXT5" or (codec == "DXT1" and im.getextrema()[3][0] == 255):
        return blocks
    out = bytearray(blocks)
    pos = 0
    pixels = im.load()
    for y in range(0, im.height, 4):
        for x in range(0, im.width, 4):
            px = [pixels[min(x+i%4, im.width-1), min(y+i//4, im.height-1)] for i in range(16)]
            if codec == "DXT3":
                struct.pack_into("<Q", out, pos, sum(((v[3]+8)//17) << (4*i) for i,v in enumerate(px)))
            elif any(v[3] < 128 for v in px):
                a, b = sorted(struct.unpack_from("<HH", out, pos))
                colors = [(n>>11, (n>>5)&63, n&31) for n in (a,b)]
                colors.append(tuple((l+r)//2 for l,r in zip(*colors)))
                bits = 0
                for i,(r,g,bv,alpha) in enumerate(px):
                    def distance(j):
                        u,v,w = colors[j]
                        return (r-u*255/31)**2 + (g-v*255/63)**2 + (bv-w*255/31)**2
                    idx = 3 if alpha < 128 else min(range(3), key=distance)
                    bits |= idx << (2*i)
                struct.pack_into("<HHI", out, pos, a, b, bits)
            pos += 8 if codec == "DXT1" else 16
    return out


def encode_blp1(im, codec, mips, alpha):
    """Write a BLP1 mip chain with one shared palette or JPEG header."""
    w,h=im.size
    if max(w,h)>32768 or w*h>67108864:
        raise ValueError("Слишком большая текстура BLP1")
    count=max(w,h).bit_length() if mips else 1
    jpeg=codec=="JPEG"
    if not jpeg and codec!="Палитра":
        raise ValueError("Выберите Палитра или JPEG для BLP1")
    out=bytearray(156)
    struct.pack_into("<4s6I",out,0,b"BLP1",int(not jpeg),8 if alpha else 0,
                     w,h,4 if alpha else 5,int(count>1))
    if not jpeg:
        indexed=im.convert("RGB").quantize(256)
        palette=bytes(indexed.getpalette()).ljust(768,b"\0")
        for j in range(0,768,3):
            out.extend(palette[j:j+3][::-1]+b"\0")
    for level in range(count):
        if level:
            im=im.resize((max(1,w>>level),max(1,h>>level)),Image.Resampling.LANCZOS)
        if jpeg:
            # Pillow complements CMYK when writing. Store raw BGRA components.
            from PIL import ImageChops
            r,g,b,a=im.split()
            stream=BytesIO()
            Image.merge("CMYK",tuple(ImageChops.invert(ch) for ch in (b,g,r,a))).save(
                stream,"JPEG",quality=95,subsampling=0)
            data=stream.getvalue()
            if level==0:
                out.extend(struct.pack("<I",2)+data[:2])
            data=data[2:]
        else:
            if level:
                indexed=im.convert("RGB").quantize(palette=indexed,dither=Image.Dither.NONE)
            data=indexed.tobytes()
            if alpha:data+=im.getchannel("A").tobytes()
        put(out,28+4*level,len(out))
        put(out,92+4*level,len(data))
        out.extend(data)
    return bytes(out)


def resize_output(image, steps):
    if not steps:return image
    size=tuple(max(1,int(side*2**steps)) for side in image.size)
    if max(size)>16384 or size[0]*size[1]>67108864:
        raise ValueError("Слишком большой размер экспорта")
    return image.resize(size,Image.Resampling.LANCZOS)


def encode(image, fmt, codec, mips=True, alpha=True):
    im = image.convert("RGBA")
    if not alpha:
        im.putalpha(255)
    if fmt == "BLP1":
        return encode_blp1(im,codec,mips,alpha)
    if fmt == "PNG":
        buf = BytesIO()
        (im if alpha else im.convert("RGB")).save(buf, "PNG")
        return buf.getvalue()
    if fmt not in ("DDS", "BLP2"):
        raise ValueError(fmt)
    w, h = im.size
    count = min(max(w, h).bit_length(), 16) if mips else 1
    if fmt == "BLP2":
        head = bytearray(1172)
        depth, mode = DXT[codec]
        struct.pack_into("<4sI4BII", head, 0, b"BLP2", 1, 2,
                         depth if alpha else 0, mode, count > 1, w, h)
    body = bytearray()
    for i in range(count):
        block = compress(im, codec)
        if fmt == "DDS" and i == 0:
            head = bytearray(128)
            struct.pack_into("<4s7I", head, 0, b"DDS ", 124, 0x81007, h, w, len(block), 0, count)
            struct.pack_into("<II4s", head, 76, 32, 4, codec.encode())
            put(head, 108, 0x1000)
            if count > 1:
                put(head, 8, uint(head, 8) | 0x20000)
                put(head, 108, 0x401008)
        elif fmt == "BLP2":
            put(head, 20 + i * 4, len(head) + len(body))
            put(head, 84 + i * 4, len(block))
        body.extend(block)
        if i + 1 < count:
            im = im.resize((max(1, im.width//2), max(1, im.height//2)), Image.Resampling.BOX)
    return bytes(head + body)


def decode(data, level=0):
    magic = data[:4]
    if magic == b"BLP1":
        from warcraft import decode_blp
        return decode_blp(data,level)
    if magic == b"BLP2":
        if len(data) < 148 or uint(data, 4) != 1:
            raise ValueError("Некорректный заголовок BLP2")
        encoding, depth, mode, has_mips = data[8:12]
        w, h = struct.unpack_from("<II", data, 12)
        count = 1
        while has_mips and count < 16 and uint(data, 20 + count*4):
            count += 1
        fmt = "BLP2"
    elif magic == b"DDS ":
        if len(data) < 128 or uint(data, 4) != 124:
            raise ValueError("Некорректный заголовок DDS")
        h, w = struct.unpack_from("<II", data, 12)
        count = uint(data, 28) or 1
        codec = data[84:88].decode("ascii", "replace")
        fmt = "DDS"
        depth = DXT.get(codec, (8,))[0]
    else:
        raise ValueError("Неизвестный формат")
    if not (w and h and w*h <= 67108864 and 0 <= level < count <= min(16, max(w,h).bit_length())):
        raise ValueError("Недопустимый размер или уровень mipmap")
    x, y = max(1, w >> level), max(1, h >> level)
    if fmt == "BLP2":
        pos, size = uint(data, 20+4*level), uint(data, 84+4*level)
        if pos < 148 or not size or pos+size > len(data):
            raise ValueError("Повреждён mipmap BLP2")
        payload = data[pos:pos+size]
        if encoding == 2:
            bc = {0:1, 1:2, 7:3}[mode]
            if size < ((x+3)//4)*((y+3)//4)*(8 if bc==1 else 16):
                raise ValueError("Неполные блоки BLP2")
            im = Image.frombytes("RGBA", (x,y), payload, "bcn", bc)
        elif encoding == 3:
            im = Image.frombytes("RGBA", (x,y), payload, "raw", "BGRA")
        elif encoding == 1 and pos >= 1172 and depth in (0,1,4,8):
            n = x*y
            im = Image.frombytes("P", (x,y), payload[:n])
            im.putpalette(data[148:1172], "BGRX")
            im = im.convert("RGBA")
            if depth:
                mask = (1 << depth)-1
                a = payload[n:]
                values = bytes(((a[k//8] >> (k%8)) & mask)*255//mask
                               for k in range(0,n*depth,depth))
                im.putalpha(Image.frombytes("L", (x,y), values))
        else:
            raise ValueError("Неподдерживаемое кодирование BLP2")
        if not depth:
            im.putalpha(255)
    else:
        if codec in DXT:
            pos = 128
            for i in range(level+1):
                size = ((max(1,w>>i)+3)//4)*((max(1,h>>i)+3)//4)*(8 if codec=="DXT1" else 16)
                pos += size
            if pos > len(data):
                raise ValueError("Неполный mipmap DDS")
            head = bytearray(data[:128])
            struct.pack_into("<III", head, 12, y, x, size)
            put(head, 28, 1)
            data = head + data[pos-size:pos]
        else:
            if level:
                raise ValueError("Для этого DDS доступен только основной уровень")
            count = 1
        im = Image.open(BytesIO(data)).convert("RGBA")
    return im, dict(format=fmt, width=w, height=h, mips=count, alpha=depth)


def batch_convert(paths, folder, reader, fmt, codec, mips, alpha, steps=0):
    """Yield per-file results, reserving unique names even for duplicate stems."""
    suffix = {"BLP1": ".blp", "BLP2": ".blp", "DDS": ".dds", "PNG": ".png"}[fmt]
    for path in paths:
        try:
            image, _ = reader(path)
            data = encode(resize_output(image,steps), fmt, codec, mips, alpha)
            index = 1
            while True:
                stem = path.stem if index == 1 else f"{path.stem}_{index}"
                target = folder / (stem + suffix)
                try:
                    stream = target.open("xb")
                    break
                except FileExistsError:
                    index += 1
            try:
                with stream:
                    stream.write(data)
            except OSError:
                target.unlink(missing_ok=True)
                raise
            yield path, target, None
        except Exception as exc:
            yield path, None, str(exc)
