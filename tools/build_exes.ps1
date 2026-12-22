<#
.SYNOPSIS
    Builda o BulletHell.exe standalone (Windows).

.DESCRIPTION
    Cria um venv LIMPO em .build_venv (nunca reusa o venv de dev -- e
    exatamente o venv de dev que tem o problema de editable
    install/sys.path hack que confunde o PyInstaller, ver
    requirements-build.txt e packaging/ecs.spec), instala as
    dependencias pinadas + a engine pela tag de requirements-engine.txt
    (instalacao normal, do GitHub), e roda o PyInstaller com
    packaging/ecs.spec.
#>

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

Write-Host "== Recriando .build_venv =="
$venvDir = Join-Path $repoRoot ".build_venv"
if (Test-Path $venvDir) { Remove-Item -Recurse -Force $venvDir }
python -m venv $venvDir
if ($LASTEXITCODE -ne 0) { throw "venv falhou" }

$venvPy = Join-Path $venvDir "Scripts\python.exe"
& $venvPy -m pip install --quiet --upgrade pip
& $venvPy -m pip install --quiet -r (Join-Path $repoRoot "requirements-build.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install falhou (exit $LASTEXITCODE)" }

Write-Host "== PyInstaller =="
& $venvPy -m PyInstaller (Join-Path $repoRoot "packaging\ecs.spec") `
    --noconfirm --distpath (Join-Path $repoRoot "dist") `
    --workpath (Join-Path $repoRoot "build_pyinstaller")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falhou" }

Write-Host ""
Write-Host "OK -- dist\BulletHell.exe (autocontido: bullethell/data/*.json vao dentro do bundle)"
