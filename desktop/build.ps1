param([Parameter(Mandatory)][string]$Build, [string]$Python='python')
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot
$null=New-Item -ItemType Directory -Force -Path $Build
& g++ -std=c++17 -O3 -static -shared -s "$PSScriptRoot\capture.cpp" -o "$Build\capture.dll" -ld3d11 -ldxgi -ldxguid -ld3dcompiler
if($LASTEXITCODE){throw 'Building the Direct3D capture module failed'}
& $Python -m PyInstaller --add-binary "$Build\capture.dll;." --noconfirm --windowed --onedir --name EasyDesk --icon "$PSScriptRoot\EasyDesk.ico" --add-data "$PSScriptRoot\EasyDesk.ico;." --hidden-import pystray._win32 --add-data "$root\ui;ui" --specpath $Build --workpath "$Build\temp" --distpath "$Build\dist" --collect-data soundcard --collect-all av --collect-submodules dxcam --exclude-module cv2 --exclude-module playwright "$PSScriptRoot\main.py"
if($LASTEXITCODE){throw 'Packaging failed'}
