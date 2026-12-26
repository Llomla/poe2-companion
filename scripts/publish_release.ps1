param(
    [string]$Repo = "Llomla/poe2-companion",
    [string]$BumpVersion = "",
    [switch]$SkipBuild,
    [string]$Notes = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

# 1. Localizar gh CLI del plugin de GitHub o PATH
$PluginGh = "C:\Users\itach\.gemini\config\plugins\github\skills\github\scripts\gh.cmd"
if (Test-Path $PluginGh) {
    $GhExe = $PluginGh
} else {
    $GhCmd = Get-Command gh -ErrorAction SilentlyContinue
    if (-not $GhCmd) { throw "No se encontró 'gh'. Conecta el plugin de GitHub primero." }
    $GhExe = $GhCmd.Source
}

# 2. Bump opcional de versión
if ($BumpVersion) {
    if ($BumpVersion -notmatch '^\d+\.\d+\.\d+$') {
        throw "Formato inválido para -BumpVersion (usa ej: 2.0.1)"
    }
    $InitFile = Join-Path $ProjectRoot "poe2_companion\__init__.py"
    $InitTxt = Get-Content $InitFile -Raw -Encoding UTF8
    $InitTxt = $InitTxt -replace '__version__\s*=\s*"[^"]+"', "__version__ = `"$BumpVersion`""
    Set-Content -Path $InitFile -Value $InitTxt -Encoding UTF8 -NoNewline

    $VerParts = $BumpVersion.Split(".")
    $VerTuple = "($($VerParts[0]), $($VerParts[1]), $($VerParts[2]), 0)"
    $ViFile = Join-Path $ProjectRoot "version_info.txt"
    if (Test-Path $ViFile) {
        $ViTxt = Get-Content $ViFile -Raw -Encoding UTF8
        $ViTxt = $ViTxt -replace 'filevers=\([^)]+\)', "filevers=$VerTuple"
        $ViTxt = $ViTxt -replace 'prodvers=\([^)]+\)', "prodvers=$VerTuple"
        $ViTxt = $ViTxt -replace "StringStruct\('FileVersion', '[^']+'\)", "StringStruct('FileVersion', '$BumpVersion')"
        $ViTxt = $ViTxt -replace "StringStruct\('ProductVersion', '[^']+'\)", "StringStruct('ProductVersion', '$BumpVersion')"
        Set-Content -Path $ViFile -Value $ViTxt -Encoding UTF8 -NoNewline
    }
    Write-Host "VERSION_BUMPED=$BumpVersion"
}

# 3. Leer versión actual
$InitContent = Get-Content (Join-Path $ProjectRoot "poe2_companion\__init__.py") -Raw -Encoding UTF8
if ($InitContent -notmatch '__version__\s*=\s*"([^"]+)"') {
    throw "No se pudo leer __version__ en poe2_companion/__init__.py"
}
$Version = $Matches[1]
$Tag = "v$Version"
Write-Host "PUBLISHING=$Repo TAG=$Tag"

# 4. Compilar y testear (salvo -SkipBuild)
if (-not $SkipBuild) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "build_release.ps1")
    if ($LASTEXITCODE -ne 0) { throw "Falló build_release.ps1" }
}

$ZipPath = Join-Path $ProjectRoot "dist\PoE2Companion-Windows.zip"
$ShaPath = Join-Path $ProjectRoot "dist\SHA256SUMS.txt"
if (-not (Test-Path $ZipPath)) { throw "Falta $ZipPath" }
if (-not (Test-Path $ShaPath)) { throw "Falta $ShaPath" }

# 5. Subir código fuente open-source limpio a GitHub
& python (Join-Path $PSScriptRoot "sync_github_source.py") --repo $Repo --branch main --message "Release $Tag"
if ($LASTEXITCODE -ne 0) { throw "Falló sync_github_source.py" }

# 6. Crear o actualizar Release en GitHub con .zip + SHA256SUMS.txt
if (-not $Notes) {
    $Notes = "PoE 2 Companion $Tag`n`n- Código 100% abierto y verificable (ToS-compliant, sin cheats ni lectura de memoria).`n- Auto-actualización en 1 clic preservando tu carpeta data/."
}

$Exists = $true
try {
    & $GhExe release view $Tag --repo $Repo *> $null
    if ($LASTEXITCODE -ne 0) { $Exists = $false }
} catch {
    $Exists = $false
}

if ($Exists) {
    & $GhExe release upload $Tag $ZipPath $ShaPath --repo $Repo --clobber
    if ($LASTEXITCODE -ne 0) { throw "Falló gh release upload" }
    Write-Host "RELEASE_UPDATED=$Tag"
} else {
    & $GhExe release create $Tag $ZipPath $ShaPath --repo $Repo --title "PoE 2 Companion $Tag" --notes $Notes --latest
    if ($LASTEXITCODE -ne 0) { throw "Falló gh release create" }
    Write-Host "RELEASE_CREATED=$Tag"
}
