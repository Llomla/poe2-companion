param(
  [switch]$SkipTests
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# Cerrar instancia empaquetada si está corriendo (evita bloqueo de PyInstaller)
$procs = Get-Process -Name 'PoE2Companion' -ErrorAction SilentlyContinue
if ($procs) {
  $procs | ForEach-Object { $null = $_.CloseMainWindow() }
  Start-Sleep -Seconds 2
  $procs = Get-Process -Name 'PoE2Companion' -ErrorAction SilentlyContinue
  if ($procs) { $procs | Stop-Process -Force }
}

if (-not $SkipTests) {
  python -m compileall -q poe2_companion tests
  python -m unittest discover -s tests -v
}

$dist = Join-Path $root 'dist'
$app = Join-Path $dist 'PoE2Companion'
$distData = Join-Path $app 'data'
$zip = Join-Path $dist 'PoE2Companion-Windows.zip'
$readme = Join-Path $root 'LEEME-Windows.txt'
$backupData = $null

# Preservar datos locales del EXE (builds/personajes/ajustes) pero NUNCA empaquetarlos.
# Se respaldan a temp, se limpia dist/data para build+ZIP, y se restauran al final.
if (Test-Path -LiteralPath $distData) {
  $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
  $backupData = Join-Path $env:TEMP "poe2companion_data_backup_$stamp"
  Copy-Item -LiteralPath $distData -Destination $backupData -Recurse -Force
  Write-Host "DATA_BACKUP=$backupData"
  Remove-Item -LiteralPath $distData -Recurse -Force
}

try {
  python -m PyInstaller PoE2Companion.spec --noconfirm
  if ($LASTEXITCODE -ne 0) { throw "PyInstaller falló con código $LASTEXITCODE" }

  # Asegurar que no se empaquetan datos personales
  if (Test-Path -LiteralPath $distData) { Remove-Item -LiteralPath $distData -Recurse -Force }

  if (Test-Path -LiteralPath $readme) { Copy-Item -LiteralPath $readme -Destination (Join-Path $app 'LEEME-Windows.txt') -Force }

  if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
  Compress-Archive -Path $app -DestinationPath $zip -Force
} finally {
  # Restaurar datos locales del EXE después de crear el ZIP limpio.
  # El respaldo en %TEMP% contiene datos personales: solo se elimina si la
  # restauración terminó bien. Si no se pudo restaurar, se conserva para no perder nada.
  if ($backupData -and (Test-Path -LiteralPath $backupData)) {
    if (-not (Test-Path -LiteralPath $distData)) {
      New-Item -ItemType Directory -Path $app -Force | Out-Null
      Copy-Item -LiteralPath $backupData -Destination $distData -Recurse -Force
      Write-Host "DATA_RESTORED=$distData"
      Remove-Item -LiteralPath $backupData -Recurse -Force
      Write-Host "DATA_BACKUP_REMOVED=$backupData"
    } else {
      Write-Host "DATA_BACKUP_KEPT=$backupData (destino ya existía; no se sobrescribió)"
    }
  }
}

# Checksums
$exe = Join-Path $app 'PoE2Companion.exe'
$hashes = @()
$hashes += Get-FileHash -LiteralPath $exe -Algorithm SHA256
$hashes += Get-FileHash -LiteralPath $zip -Algorithm SHA256
$hashes | ForEach-Object { "$($_.Hash.ToLower())  $([System.IO.Path]::GetFileName($_.Path))" } | Set-Content -LiteralPath (Join-Path $dist 'SHA256SUMS.txt') -Encoding ASCII

# Verificación rápida de higiene ZIP
Add-Type -AssemblyName System.IO.Compression.FileSystem
$z = [System.IO.Compression.ZipFile]::OpenRead($zip)
try {
  $suspects = $z.Entries | Where-Object { $_.FullName -match '(^|/)data/|settings\.json|builds\.json|characters\.json|crafting_projects\.json|session_history\.json|filter_config\.json|economy_cache\.json|crash_error\.log|\.log$' } | Select-Object -ExpandProperty FullName
  Write-Host "ZIP_ENTRIES=$($z.Entries.Count)"
  if ($suspects) { throw "ZIP contiene archivos sensibles:`n$($suspects -join "`n")" }
  $entryNames = @($z.Entries | ForEach-Object { $_.FullName.Replace('\', '/') })
  foreach ($reqSuffix in @(
    'seed_data/poe2_tree_1_0_v3.json',
    'seed_data/assets/tree/skills.webp',
    'seed_data/assets/tree/frame.webp',
    'seed_data/assets/tree/group-background.webp'
  )) {
    $foundReq = $entryNames | Where-Object { $_.EndsWith($reqSuffix, [System.StringComparison]::OrdinalIgnoreCase) } | Select-Object -First 1
    if (-not $foundReq) { throw "ZIP incompleto: falta $reqSuffix" }
  }
  Write-Host 'HIGIENE ZIP OK (sprites del árbol verificados)'
} finally {
  $z.Dispose()
}

Write-Host "EXE=$exe"
Write-Host "ZIP=$zip"
Write-Host "SHA256=$(Join-Path $dist 'SHA256SUMS.txt')"