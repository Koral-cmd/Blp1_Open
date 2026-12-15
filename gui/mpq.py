"""MPQ access via StormLib. Archive names stay as raw bytes for round trips."""
import ctypes as c
import os
import re
import shutil
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

EXT = (b'.blp', b'.dds', b'.tga', b'.png', b'.jpg', b'.jpeg', b'.bmp')
SOURCES = (b'.imp', b'.j', b'.lua', b'.wts', b'.w3u', b'.w3t', b'.w3a', b'.w3b',
           b'.w3d', b'.w3q', b'.w3h', b'.w3i', b'.mdx', b'.mdl', b'.txt', b'.slk', b'.fdf')
KNOWN = [b'war3map'+s for s in SOURCES + (b'.w3e', b'.doo', b'.wpm', b'.shd', b'.wtg', b'.wct', b'.mmp', b'.w3r', b'.w3c')] + [
    b'war3mapUnits.doo', b'war3mapMap.blp', b'war3mapPreview.tga', b'war3mapMap.tga',
    b'Scripts\\war3map.j', b'Scripts\\war3map.lua', b'(listfile)', b'(attributes)', b'(signature)']
PSEUDO = re.compile(rb'File[0-9]{8}\..+', re.I)
HANDLE, DWORD = c.c_void_p, c.c_uint32
PATH = c.c_wchar_p if os.name == 'nt' else c.c_char_p


def native(path):
    return str(path) if os.name == 'nt' else os.fsencode(path)


@lru_cache(maxsize=1)
def library():
    if os.name == 'nt':
        root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1]))
        lib = c.WinDLL(str(root/'vendor'/'StormLib.dll'))
    else:
        lib = c.CDLL('libstorm.so.9')
    pointer = c.POINTER
    name = c.c_char_p
    for func, result, *args in [
        ('OpenArchive',bool,PATH,DWORD,DWORD,pointer(HANDLE)),
        ('CreateArchive',bool,PATH,DWORD,DWORD,pointer(HANDLE)),
        ('CloseArchive',bool,HANDLE), ('HasFile',bool,HANDLE,name),
        ('OpenFileEx',bool,HANDLE,name,DWORD,pointer(HANDLE)),
        ('GetFileSize',DWORD,HANDLE,pointer(DWORD)),
        ('ReadFile',bool,HANDLE,HANDLE,DWORD,pointer(DWORD),HANDLE),
        ('CloseFile',bool,HANDLE), ('FindFirstFile',HANDLE,HANDLE,name,HANDLE,PATH),
        ('FindNextFile',bool,HANDLE,HANDLE), ('FindClose',bool,HANDLE),
        ('AddFileEx',bool,HANDLE,PATH,name,DWORD,DWORD,DWORD),
        ('AddListFile',DWORD,HANDLE,PATH)]:
        f = getattr(lib, 'SFile'+func)
        f.argtypes = args
        f.restype = c.c_bool if result is bool else result
    return lib


def display(raw):
    try:
        return raw.decode('utf8')
    except UnicodeError:
        return raw.decode('cp1251', 'replace')


def texture_type(data):
    for magic, ext in [(b'BLP1',b'.blp'),(b'BLP2',b'.blp'),(b'DDS ',b'.dds'),
                       (b'\x89PNG',b'.png'),(b'\xff\xd8\xff',b'.jpg'),(b'BM',b'.bmp')]:
        if data.startswith(magic):
            return ext
    return None


class Archive:
    def __init__(self, path, write=False, create=False):
        self.lib = library()
        self.handle = HANDLE()
        self.path = Path(path)
        fn = self.lib.SFileCreateArchive if create else self.lib.SFileOpenArchive
        if not fn(native(self.path), 0, 128 if create else (0 if write else 0x100), c.byref(self.handle)):
            raise OSError("Не удалось открыть MPQ карты")

    def __enter__(self):
        return self

    def close(self):
        if self.handle:
            handle, self.handle = self.handle, None
            if not self.lib.SFileCloseArchive(handle):
                raise OSError("Не удалось закрыть MPQ")

    def __exit__(self, *args):
        self.close()

    def read(self, name, limit=128*1024*1024, prefix=False):
        handle = HANDLE()
        if not self.lib.SFileOpenFileEx(self.handle, name, 0, c.byref(handle)):
            raise OSError("Нет доступа к "+display(name))
        try:
            high, got = DWORD(), DWORD()
            size = self.lib.SFileGetFileSize(handle, c.byref(high))
            if high.value or size == 0xffffffff or (not prefix and size > limit):
                raise ValueError("Слишком большой файл внутри карты")
            size = min(size,limit)
            buf = c.create_string_buffer(size)
            if size and (not self.lib.SFileReadFile(handle, buf, size, c.byref(got), None) or got.value != size):
                raise OSError("Ошибка чтения "+display(name))
            return buf.raw
        finally:
            self.lib.SFileCloseFile(handle)

    def names(self):
        # cFileName is the first field of SFILE_FIND_DATA on both platforms.
        buf = c.create_string_buffer(4096)
        find = self.lib.SFileFindFirstFile(self.handle,b'*',buf,None)
        names = []
        if find:
            try:
                while True:
                    names.append(buf.value)
                    if not self.lib.SFileFindNextFile(find,buf):
                        break
            finally:
                self.lib.SFileFindClose(find)
        return names

    def discover(self, extra=None):
        candidates = set(KNOWN)
        if extra:
            if extra.stat().st_size > 32*1024*1024:
                raise ValueError("Список больше 32 МБ")
            candidates.update(extra.read_bytes().removeprefix(b'\xef\xbb\xbf').splitlines())
        found = {n.lower():n for n in self.names() if not PSEUDO.fullmatch(n)}
        scanned = set()
        for _ in range(5):
            for name in candidates:
                name = name.strip().replace(b'/',b'\\')
                if 0 < len(name) < 260 and b'\0' not in name and self.lib.SFileHasFile(self.handle,name):
                    found.setdefault(name.lower(),name)
            candidates.clear()
            for n in list(found.values()):
                if n in scanned or not n.lower().endswith(SOURCES):
                    continue
                scanned.add(n)
                try:
                    data = self.read(n,16*1024*1024)
                except (ValueError,OSError):
                    continue
                # Imported paths, quoted script strings and zero-terminated MDX fields.
                for field in re.split(rb'[\x00-\x1f"=,]', data):
                    field = field.strip().replace(b'\\\\',b'\\')
                    if 0 < len(field) < 260 and b'.' in field:
                        candidates.add(field)
                        candidates.add(b'war3mapImported\\'+field)
            if not candidates:
                break
        if found:
            with tempfile.TemporaryDirectory() as tmp:
                listing = Path(tmp)/'names.txt'
                listing.write_bytes(b'\r\n'.join(found.values())+b'\r\n')
                self.lib.SFileAddListFile(self.handle,native(listing))
        entries = self.names()
        textures = {}
        for n in entries:
            if not PSEUDO.fullmatch(n):
                found.setdefault(n.lower(),n)
            if n.lower().endswith(EXT):
                textures[n] = b'.'+n.lower().split(b'.')[-1]
            elif PSEUDO.fullmatch(n):
                try:
                    ext = texture_type(self.read(n,32,True))
                    if ext:
                        textures[n] = ext
                except (OSError,ValueError):
                    pass
        for n in found.values():
            if n.lower().endswith(EXT):
                textures[n] = b'.'+n.lower().split(b'.')[-1]
        return sorted(found.values(),key=bytes.lower), textures

    def add(self, source, name):
        if not self.lib.SFileAddFileEx(self.handle,native(source),name,0x80000200,2,2):
            raise OSError("StormLib не смогла записать файл")


def import_copy(original, destination, source, name):
    if PSEUDO.fullmatch(name):
        raise ValueError("Сначала восстановите имя через listfile")
    with original.open('rb') as src, destination.open('xb') as dst:
        try:
            shutil.copyfileobj(src,dst)
        except Exception:
            dst.close()
            destination.unlink(missing_ok=True)
            raise
    try:
        with Archive(destination,write=True) as arc:
            arc.add(source,name)
        with Archive(destination) as arc:
            if arc.read(name) != source.read_bytes():
                raise OSError("Проверка записи не пройдена")
    except Exception:
        destination.unlink(missing_ok=True)
        raise
