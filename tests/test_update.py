import os
import hashlib
from io import BytesIO
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"gui"))
import windows_tools as win


class Updates(unittest.TestCase):
    def test_stage(self):
        def digest(data):return hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            for extra,bad_zip,bad_exe in [(True,False,False),(False,True,False),
                                          (False,False,True),(False,False,False)]:
                buf=BytesIO()
                with zipfile.ZipFile(buf,"w") as archive:
                    archive.writestr(win.EXE,b"release")
                    if extra:archive.writestr("../bad.txt",b"bad")
                data=buf.getvalue()
                release=("v9.0.0","https://github.com/",digest(b"" if bad_zip else data),
                         digest(b"" if bad_exe else b"release"))
                with patch("urllib.request.urlopen",return_value=BytesIO(data)):
                    if extra or bad_zip or bad_exe:
                        with self.assertRaises(ValueError):win.stage(folder,release)
                        self.assertEqual(list(folder.iterdir()),[])
                    else:self.assertEqual(win.stage(folder,release).read_bytes(),b"release")

    def test_no_downgrade(self):
        with patch("urllib.request.urlopen",return_value=BytesIO(b'{"tag_name":"v0.5.0"}')):
            self.assertIsNone(win.latest())

    @unittest.skipUnless(os.name=="nt" and os.environ.get("GITHUB_ACTIONS"),"Windows runner")
    def test_windows_replace_and_restart(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/"test files"
            root.mkdir()
            staged=root/"update"/win.EXE
            staged.parent.mkdir()
            target=root/"test.exe"
            target.write_bytes(b"old")
            shutil.copyfile(Path(os.environ["SystemRoot"])/"System32/whoami.exe",staged)
            digest=hashlib.sha256(staged.read_bytes()).hexdigest()
            proc=win.launch_swap(target,staged,digest,-1)
            log=proc.communicate(timeout=45)[0]
            self.assertEqual(proc.returncode,0,log)
            self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(),digest)
            self.assertEqual(next(root.glob("*.bak")).read_bytes(),b"old")
            self.assertFalse(staged.parent.exists())
