"""ListFile Tool by XeSHTeG: adapted reference extraction and prefix search."""
import ctypes as c
import gzip
import os
from pathlib import Path
import re
import sqlite3
import sys
from contextlib import closing
from functools import lru_cache

from warcraft import core

BUNDLE = Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[1]))/'assets'/'ListFile.txt.gz'
PREFIXES = (b'', b'war3mapImported\\', b'ReplaceableTextures\\CommandButtons\\',
            b'ReplaceableTextures\\CommandButtonsDisabled\\DIS', b'Units\\',
            b'Abilities\\', b'Doodads\\', b'Buildings\\', b'Textures\\',
            b'UI\\', b'Sound\\', b'Scripts\\')
EXTENSIONS = rb'blp|mdx|mdl|mp3|wav|tga|dds|flac|ogg|toc|slk|fdf|wts|w3[utabdhq]|txt|ini|mmp|lua|j|xxx|bin|jx|png|bmp|jpe?g'
TOKEN = re.compile(rb'(?<![a-z0-9_./\\-])[a-z0-9_./\\-]{1,250}\.(?:'+EXTENSIONS+rb')\b',re.I)
CONCAT = re.compile(rb'"[^"\r\n]{1,255}"(?:\s*(?:\+|\.\.)\s*"[^"\r\n]{1,255}"){1,8}')
PSEUDO = re.compile(rb'File[0-9]{8}\..+', re.I)
MATCH = c.CFUNCTYPE(None,c.c_char_p)


def clean(name):
    name=name.strip().replace(b'/',b'\\')
    if 0<len(name)<260 and not PSEUDO.fullmatch(name) and not re.search(rb'[\x00-\x1f]',name):
        return name
    return b''


def references(data):
    # JASS and Lua literal concatenations, quoted paths, SLK and MDX fields.
    for group in CONCAT.finditer(data):
        parts=group.group().split(b'"')[1::2]
        if parts[-1].lower().lstrip(b'.') in EXTENSIONS.split(b'|'):
            parts[-1]=b'.'+parts[-1].lstrip(b'.')
            for stem in parts[:-1]:
                yield stem+parts[-1]
        yield b''.join(parts).replace(b'\\\\',b'\\')
    for field in re.finditer(rb'[^\x00-\x1f"=,]+',data):
        value=field.group()
        if b'.' not in value or len(value)>65536:continue
        value=value.strip().replace(b'\\\\',b'\\')
        if len(value)<260:yield value
        for match in TOKEN.finditer(value):yield match.group()


@lru_cache(maxsize=1)
def bundled():
    with gzip.open(BUNDLE,'rb') as f:
        return f.read()


def history_path():
    root=os.environ.get('LOCALAPPDATA') or os.environ.get('XDG_DATA_HOME') or Path.home()/'.local/share'
    return Path(root)/'BLP Laboratory'/'listfile.sqlite3'


def history(add=()):
    path=history_path()
    path.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS names (key BLOB PRIMARY KEY, name BLOB NOT NULL)')
        if add:
            db.executemany('INSERT OR IGNORE INTO names VALUES (?,?)',((n.lower(),n) for n in add))
            return db.total_changes
        return b'\n'.join(row[0] for row in db.execute('SELECT name FROM names'))


def search(arc,extra,deep,progress):
    lookup=core().wc_search_names
    lookup.argtypes=[c.c_void_p,c.c_void_p,c.c_char_p,c.c_size_t,c.c_char_p,MATCH]
    lookup.restype=c.c_uint32
    hits={}
    @MATCH
    def accept(name):
        if clean(name):hits.setdefault(name.lower(),name)
    pools=[bundled()]
    try:pools.append(history())
    except (OSError,sqlite3.Error) as exc:arc.warning=str(exc)
    if extra:
        if extra.stat().st_size>256*1024*1024:raise ValueError("Список больше 256 МБ")
        pools.append(extra.read_bytes().removeprefix(b'\xef\xbb\xbf'))
    if deep:
        pools.append(b'\n'.join(str(i).encode()+b'.'+ext for i in range(2000)
                                for ext in (b'blp',b'mdx',b'mdl',b'tga',b'mp3',b'wav')))
    checked=0
    for i,prefix in enumerate(PREFIXES if deep else PREFIXES[:1]):
        if progress:progress(i)
        for j,data in enumerate(pools):
            checked+=lookup(arc.handle,arc.lib.SFileHasFile,data,len(data),prefix,accept)
            if not i and not j:base=set(hits)
    arc.checked=checked
    return hits,base
