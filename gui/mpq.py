"""MPQ access via StormLib. Archive names stay as raw bytes for round trips."""
import ctypes as c
import sqlite3
import listfiles as lf
import os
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
PSEUDO = lf.PSEUDO
SOURCES += (b'.ini',b'.toc',b'.jx',b'.wct',b'.wtg',b'.w3s')
KNOWN += [b'war3mapMisc.txt',b'war3mapSkin.txt',b'war3mapExtra.txt',b'war3mapPath.tga',
          b'war3map.bin',b'war3map.jx',b'war3map.w3s',b'conf.wct',b'luahelper.tga',b'Tiara.blp']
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

    def discover(self, extra=None, deep=False, progress=None):
        self.warning=''
        initial=self.names()
        found={n.lower():n for n in initial if lf.clean(n)}
        previous=set(found)
        hits,base=lf.search(self,extra,deep,progress)
        for key,name in hits.items():found.setdefault(key,name)
        def confirm(name):
            name=lf.clean(name)
            if name and name.lower() not in found and self.lib.SFileHasFile(self.handle,name):
                found[name.lower()]=name
        for n in KNOWN:confirm(n)
        scanned=set()
        budget=128*1024*1024
        for _ in range(5):
            if progress:progress(len(lf.PREFIXES))
            sources=[n for n in found.values() if n not in scanned and n.lower().endswith(SOURCES)]
            if not sources or not budget:break
            for n in sources:
                scanned.add(n)
                try:data=self.read(n,min(budget,16*1024*1024))
                except (ValueError,OSError):continue
                budget-=len(data)
                seen=set()
                for field in lf.references(data):
                    field=lf.clean(field)
                    if not field or field in seen:continue
                    seen.add(field)
                    if len(seen)>50000:break
                    for prefix in lf.PREFIXES if deep else lf.PREFIXES[:2]:
                        confirm(prefix+field)
                    if field.lower().endswith(b'.mdl'):confirm(field[:-4]+b'.mdx')
        if found:
            with tempfile.TemporaryDirectory() as tmp:
                listing = Path(tmp)/'names.txt'
                listing.write_bytes(b'\r\n'.join(found.values())+b'\r\n')
                if self.lib.SFileAddListFile(self.handle,native(listing)):
                    raise OSError("StormLib не смогла подключить найденные имена")
        entries = self.names()
        textures = {}
        for n in entries:
            if lf.clean(n):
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
        self.unknown=sum(bool(PSEUDO.fullmatch(n)) for n in entries)
        self.recovered=len(found.keys()-previous)
        new=[name for key,name in found.items() if key not in base and
             not key.startswith(b'(') and self.lib.SFileHasFile(self.handle,name)]
        self.learned=0
        if new:
            try:self.learned=lf.history(new)
            except (OSError,sqlite3.Error) as exc:self.warning=str(exc)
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
