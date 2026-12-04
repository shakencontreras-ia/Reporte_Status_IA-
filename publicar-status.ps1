# Publica el status.md más reciente en GitHub para que Grok lo lea.
# Uso: en el portafolio pulsa "⤓ status.md" y luego ejecuta:
#   powershell -ExecutionPolicy Bypass -File publicar-status.ps1
$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot
$descargas = Join-Path $env:USERPROFILE "Downloads"

# El navegador puede renombrar a "status (1).md": toma el más reciente.
$ultimo = Get-ChildItem $descargas -Filter "status*.md" -File |
  Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $ultimo) { Write-Host "No hay status*.md en $descargas. Descárgalo primero desde el portafolio."; exit 1 }

$linea = Select-String -Path $ultimo.FullName -Pattern "^Generado:" | Select-Object -First 1
if (-not $linea) { Write-Host "$($ultimo.Name) no parece un status.md del portafolio (falta 'Generado:')."; exit 1 }
Write-Host "Usando $($ultimo.FullName) — $($linea.Line)"

Copy-Item $ultimo.FullName (Join-Path $repo "status.md") -Force
git -C $repo add status.md
git -C $repo diff --cached --quiet
if ($LASTEXITCODE -eq 0) { Write-Host "Sin cambios respecto a lo publicado."; exit 0 }
git -C $repo commit -q -m "Status $($linea.Line -replace '^Generado:\s*','')"
git -C $repo push -q origin main
Write-Host "Publicado: https://raw.githubusercontent.com/shakencontreras-ia/Reporte_Status_IA-/main/status.md"
