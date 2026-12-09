@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "OUT_ZIP=%~dp0Audience_Blur_Compositor_Release.zip"
echo Packing clean source release (excluding .venv, caches, and local settings)...

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$root = (Get-Location).Path; " ^
  "$zip = '%OUT_ZIP%'; " ^
  "if (Test-Path $zip) { Remove-Item $zip -Force }; " ^
  "$staging = Join-Path $env:TEMP ('abc_release_' + [guid]::NewGuid().ToString('N')); " ^
  "New-Item -ItemType Directory -Path $staging | Out-Null; " ^
  "$items = @('app', 'tests', 'pyproject.toml', 'run.py', 'install.bat', 'start.bat', 'install_mac.sh', 'start_mac.sh', 'README.md', 'LICENSE', '.gitignore'); " ^
  "foreach ($it in $items) { " ^
  "  $src = Join-Path $root $it; " ^
  "  if (Test-Path $src) { Copy-Item $src -Destination $staging -Recurse -Force } " ^
  "}; " ^
  "Get-ChildItem -Path $staging -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force; " ^
  "Compress-Archive -Path (Join-Path $staging '*') -DestinationPath $zip -CompressionLevel Optimal; " ^
  "Remove-Item $staging -Recurse -Force; " ^
  "$sizeKB = [math]::Round((Get-Item $zip).Length / 1KB, 1); " ^
  "Write-Host ('[OK] Created: ' + $zip + ' (' + $sizeKB + ' KB)')"

echo.
pause
