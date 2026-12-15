# Run from a Windows x64 Python environment with gui/requirements.txt and PyInstaller installed.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
python native/build.py
if ($LASTEXITCODE) { exit $LASTEXITCODE }
python -m unittest discover -s tests
if ($LASTEXITCODE) { exit $LASTEXITCODE }
python -m PyInstaller --noconfirm --clean --collect-binaries onnxruntime --onefile --windowed --name BLP-Laboratory --icon assets/BLP-Laboratory.ico --add-data "assets;assets" --add-binary "native/war3.dll;native" --add-binary "vendor/StormLib.dll;vendor" --add-data "vendor/StormLib-LICENSE.txt;vendor" --exclude-module pkg_resources --exclude-module setuptools gui/blp_laboratory.pyw
exit $LASTEXITCODE
