"""Build the portable Warcraft III subset with a host C11 compiler."""
import os
from pathlib import Path
import subprocess
import sys

folder = Path(__file__).resolve().parent
windows = sys.platform == "win32"
subprocess.run([os.environ.get("CC","clang" if windows else "cc"),"-std=c11",
                "-O2","-shared",*([] if windows else ["-fPIC"]),"war3.c","-o",
                "war3.dll" if windows else "libwar3.so"],cwd=folder,check=True)
