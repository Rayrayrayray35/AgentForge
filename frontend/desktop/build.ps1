$ErrorActionPreference = 'Stop'
$frontend = Split-Path $PSScriptRoot
$repo = Split-Path $frontend
$python = Join-Path $repo 'backend\.venv\Scripts\python.exe'
Push-Location $frontend
try {
    npm run build
    if ($LASTEXITCODE) { throw 'Studio build failed' }
    & $python -m PyInstaller --noconfirm --onefile --windowed --hidden-import pystray._win32 --name AgentForge --paths ../backend --add-data "dist:dist" --workpath node_modules/.pack/build --specpath . --distpath node_modules/.pack/release desktop/launcher.py
    if ($LASTEXITCODE) { throw 'Packaging failed' }
} finally { Pop-Location }
