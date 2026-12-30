param(
    [string]$Sdk = "$env:LOCALAPPDATA\Android\Sdk",
    [string]$Python = '',
    [switch]$Test
)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$android = Join-Path $projectRoot 'Android'
Set-Location -LiteralPath $android
if (-not (Test-Path -LiteralPath $Sdk)) { throw 'Install Android SDK 35 and Build Tools 35, then pass -Sdk.' }
if (-not $Python) { $Python = Join-Path $projectRoot '.venv\Scripts\python.exe' }
if (-not (Test-Path -LiteralPath $Python)) { throw 'Pass -Python with a Python 3.12 executable.' }
$sdkValue = (Resolve-Path -LiteralPath $Sdk).Path.Replace('\', '/')
$pythonValue = (Resolve-Path -LiteralPath $Python).Path.Replace('\', '/')
[IO.File]::WriteAllText((Join-Path $android 'local.properties'), "sdk.dir=$sdkValue`npython.executable=$pythonValue`n")

# This private signing identity is retained for compatible future APK updates.
$signingFolder = Join-Path $android 'Signing'
$signingConfig = Join-Path $signingFolder 'signing.properties'
$keyFile = Join-Path $signingFolder 'Perch.jks'
if (-not (Test-Path -LiteralPath $keyFile)) {
    if (Test-Path -LiteralPath $signingConfig) { throw 'Signing settings exist without a keystore. Restore the original key before building.' }
    New-Item -ItemType Directory -Path $signingFolder -Force | Out-Null
    $randomBytes = New-Object byte[] 32
    $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
    $generator.GetBytes($randomBytes)
    $generator.Dispose()
    $password = [Convert]::ToBase64String($randomBytes)
    $env:PERCH_KEY_PASSWORD = $password
    try {
        & keytool -genkeypair -keystore $keyFile -alias perch -keyalg RSA -keysize 3072 -validity 10000 -dname 'CN=Perch, O=Perch' -storepass:env PERCH_KEY_PASSWORD -keypass:env PERCH_KEY_PASSWORD -noprompt
        if ($LASTEXITCODE -ne 0) { throw 'Signing key generation failed.' }
        [IO.File]::WriteAllText($signingConfig, "storePassword=$password`nkeyPassword=$password`n")
    } finally { Remove-Item Env:PERCH_KEY_PASSWORD -ErrorAction SilentlyContinue }
}
if (-not (Test-Path -LiteralPath $signingConfig)) { throw 'Restore Signing/signing.properties for the existing keystore.' }
& '.\gradlew.bat' lintRelease assembleRelease --console=plain
if ($LASTEXITCODE -ne 0) { throw 'Android build failed.' }
if ($Test) {
    & '.\gradlew.bat' -PtestRelease connectedReleaseAndroidTest --console=plain
    if ($LASTEXITCODE -ne 0) { throw 'Android device tests failed.' }
}
$output = Join-Path $projectRoot 'Release'
New-Item -ItemType Directory -Path $output -Force | Out-Null
$apk = Join-Path $output 'Perch Android.apk'
Copy-Item -LiteralPath 'app\build\outputs\apk\release\app-release.apk' -Destination $apk
$signTool = Join-Path $Sdk 'build-tools\35.0.0\apksigner.bat'
& $signTool verify --verbose $apk
if ($LASTEXITCODE -ne 0) { throw 'APK signature verification failed.' }
$hash = (Get-FileHash -LiteralPath $apk -Algorithm SHA256).Hash.ToLowerInvariant()
[IO.File]::WriteAllText((Join-Path $output 'Perch Android.sha256'), "$hash  Perch Android.apk`n")
Copy-Item -LiteralPath (Join-Path $projectRoot 'LICENSE'), (Join-Path $projectRoot 'THIRD_PARTY.md') -Destination $output
Write-Host "Ready: $apk"
