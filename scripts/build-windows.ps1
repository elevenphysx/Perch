param([switch]$UpdateEngine, [string]$Python = 'python')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    & $Python -m venv (Join-Path $projectRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.10 or newer is required.' }
}
& $pythonPath -m pip install -r 'Code\requirements.txt'
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
if ($UpdateEngine) {
    & $pythonPath -m pip install --upgrade yt-dlp
    if ($LASTEXITCODE -ne 0) { throw 'Engine update failed.' }
}
$codec = & $pythonPath -c 'import imageio_ffmpeg, pathlib; print(next((pathlib.Path(imageio_ffmpeg.__file__).parent / "binaries").glob("ffmpeg*.exe")))'
if ($LASTEXITCODE -ne 0) { throw 'GIF codec not found.' }
& $pythonPath -m unittest discover -s 'Code\tests' -t 'Code'
if ($LASTEXITCODE -ne 0) { throw 'Tests failed. The app was not rebuilt.' }
$iconPath = Join-Path $projectRoot 'Code\Assets\Perch App Icon.ico'
$versionPath = Join-Path $projectRoot 'Code\Version Info.txt'
# Resolve DLLs from Python, Qt and Windows, not unrelated tools on the host PATH.
# In particular, Poppler's ICU is incompatible with Windows' ICU used by Qt.
$originalPath = $env:PATH
$basePython = & $pythonPath -c 'import sys; print(sys.base_prefix)'
try {
    $env:PATH = "$(Split-Path $pythonPath);$basePython;$env:SystemRoot\System32;$env:SystemRoot"
    & $pythonPath -m PyInstaller --noconfirm --clean --onefile --windowed --name Perch --icon $iconPath --version-file $versionPath --add-data "$iconPath;Assets" --distpath App --workpath Build --specpath Build --collect-submodules yt_dlp 'Code\app.py'
    if ($LASTEXITCODE -ne 0) { throw 'App packaging failed. Review the output above; close Perch if the executable is locked.' }
} finally {
    $env:PATH = $originalPath
}
New-Item -ItemType Directory -Force -Path 'App\Tools' | Out-Null
Copy-Item -LiteralPath $codec -Destination 'App\Tools\ffmpeg.exe'
& $pythonPath 'scripts\collect_notices.py'
if ($LASTEXITCODE -ne 0) { throw 'Could not collect dependency notices.' }
$iconFolder = Join-Path $projectRoot 'App\Icons'
New-Item -ItemType Directory -Path $iconFolder -Force | Out-Null
Copy-Item -LiteralPath $iconPath -Destination $iconFolder
Copy-Item -LiteralPath (Join-Path $projectRoot 'Code\Assets\Perch App Icon.png') -Destination $iconFolder
Copy-Item -LiteralPath 'LICENSE','THIRD_PARTY.md' -Destination 'App'
Copy-Item -LiteralPath (Join-Path $projectRoot 'scripts\create-shortcut.vbs') -Destination (Join-Path $projectRoot 'App\Create Desktop Shortcut.vbs')
$releaseFolder = Join-Path $projectRoot 'Release'
New-Item -ItemType Directory -Path $releaseFolder -Force | Out-Null
Compress-Archive -LiteralPath (Join-Path $projectRoot 'App') -DestinationPath (Join-Path $releaseFolder 'Perch Windows.zip') -Force
Write-Host 'Ready: App\Perch.exe'
Write-Host 'Portable package: Release\Perch Windows.zip'
