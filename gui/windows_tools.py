"""Per-user Explorer integration and verified, user-initiated Windows updates."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile

VERSION = "0.5.1"
REPO = "Koral-cmd/Blp1_Open"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
EXE = "BLP-Laboratory.exe"
ZIP = "BLP-Laboratory.zip"
LIMIT = 256 * 1024 * 1024
EXTENSIONS = (".blp",".dds",".tga",".png",".jpg",".jpeg",".bmp",".w3x",".w3m")


def register(executable):
    import winreg
    def put(key,name,value):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,"Software\\Classes\\"+key) as k:
            winreg.SetValueEx(k,name,0,winreg.REG_SZ,value)
    prog="BLPLaboratory.File"
    app="Applications\\"+executable.name
    for key in (app,prog):
        put(key,"FriendlyAppName","BLP Laboratory")
        put(key+r"\DefaultIcon","",f'"{executable}",0')
        put(key+r"\shell\open\command","",f'"{executable}" "%1"')
    for ext in EXTENSIONS:
        put(app+r"\SupportedTypes",ext,"")
        put(ext+r"\OpenWithProgids",prog,"")
    ctypes.windll.shell32.SHChangeNotify(0x08000000,0,None,None)


def version(value):
    if not re.fullmatch(r"\d+\.\d+\.\d+",value):
        raise ValueError("Неизвестный формат версии")
    return tuple(map(int,value.split(".")))


def latest():
    with urllib.request.urlopen(API,timeout=20) as stream:
        info=json.loads(stream.read(2*1024*1024))
    tag=info["tag_name"]
    if version(tag.removeprefix("v"))<=version(VERSION):return None
    assets={item["name"]:item for item in info["assets"]}
    url=f"https://github.com/{REPO}/releases/download/{tag}/{ZIP}"
    if ZIP not in assets or EXE not in assets or assets[ZIP]["browser_download_url"]!=url:
        raise ValueError("Архив обновления ещё недоступен")
    digests=[assets[file].get("digest") or "" for file in (ZIP,EXE)]
    if not all(re.fullmatch("sha256:[a-f0-9]{64}",d) for d in digests):
        raise ValueError("Нет проверенных контрольных сумм GitHub")
    return tag,url,digests[0][7:],digests[1][7:]


def verified_copy(source,dest,expected):
    digest=hashlib.sha256()
    with dest.open("xb") as target:
        while chunk:=source.read(1024*1024):
            if target.tell()+len(chunk)>LIMIT:raise ValueError("Превышен размер обновления")
            digest.update(chunk)
            target.write(chunk)
    if digest.hexdigest()!=expected:raise ValueError("Не совпадает SHA-256. Обновление отменено.")


def stage(folder,release):
    tag,url,archive_hash,exe_hash=release
    tmp=Path(tempfile.mkdtemp(dir=folder,prefix=".blp-update-"))
    try:
        archive=tmp/ZIP
        with urllib.request.urlopen(url,timeout=60) as stream:
            verified_copy(stream,archive,archive_hash)
        with zipfile.ZipFile(archive) as z:
            if z.namelist()!=[EXE] or z.getinfo(EXE).file_size>LIMIT:
                raise ValueError("Неожиданное содержимое ZIP")
            with z.open(EXE) as stream:verified_copy(stream,tmp/EXE,exe_hash)
        archive.unlink()
        return tmp/EXE
    except Exception:
        shutil.rmtree(tmp,ignore_errors=True)
        raise


# A frozen EXE cannot replace itself while running. Only fixed code is
# executed. File paths and the expected digest are supplied as data.
SWAP=r"""
$ErrorActionPreference='Stop'
$dst=$env:BLP_TARGET
$src=$env:BLP_STAGED
$bak=$dst+'.'+[guid]::NewGuid().ToString('N')+'.bak'
try {
    for ($i=0; $i -lt 120; $i++) {
        if (([int]$env:BLP_PID -gt 0) -and (Get-Process -Id ([int]$env:BLP_PID) -ErrorAction SilentlyContinue)) {
            Start-Sleep -Milliseconds 250
            continue
        }
        try {
            $stream=[IO.File]::OpenRead($src)
            $sha=[Security.Cryptography.SHA256]::Create()
            try { $hash=[BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','') }
            finally { $stream.Dispose(); $sha.Dispose() }
            if ($hash -ne $env:BLP_SHA) {
                throw 'SHA-256 mismatch'
            }
            [IO.File]::Replace($src,$dst,$bak)
            break
        } catch [IO.IOException] {
            Start-Sleep -Milliseconds 250
        }
    }
    if (![IO.File]::Exists($bak)) { throw 'EXE is still in use' }
    try {
        $start=[Diagnostics.ProcessStartInfo]::new()
        $start.FileName=$dst
        $start.UseShellExecute=$false
        $p=[Diagnostics.Process]::Start($start)
        if (!$p) { throw 'Launch failed' }
        if ($env:BLP_PID -eq '-1') { $p.WaitForExit() }
    } catch {
        [IO.File]::Replace($bak,$dst,$null)
        throw
    }
    try { [IO.Directory]::Delete([IO.Path]::GetDirectoryName($src)) } catch {}
} catch {
    [Console]::Error.WriteLine($_.Exception.ToString())
    [Console]::Error.WriteLine($_.ScriptStackTrace)
    if ($env:BLP_PID -ne '-1') {
        Add-Type -AssemblyName System.Windows.Forms
        [Windows.Forms.MessageBox]::Show($_.Exception.Message,'BLP Laboratory')
    }
    exit 1
}
"""


def launch_swap(target,staged,digest,pid):
    shell=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    env=dict(os.environ,BLP_TARGET=str(target),BLP_STAGED=str(staged),
             BLP_SHA=digest,BLP_PID=str(pid),PYINSTALLER_RESET_ENVIRONMENT="1")
    return subprocess.Popen([str(shell),"-NoProfile","-NonInteractive","-Command",SWAP],
                            env=env,cwd=target.parent,creationflags=subprocess.CREATE_NO_WINDOW,
                            **({"stdout":subprocess.PIPE,"stderr":subprocess.STDOUT} if pid==-1 else {}))
