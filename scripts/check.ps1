<#
.SYNOPSIS
  The single "is everything green?" gate (AGENTS.md §4). Run before every commit.
.DESCRIPTION
  Engine: ruff lint, ruff format check, mypy (strict), fast pytest suite.
  Desktop: eslint, prettier check, generated API types up to date, tsc, vitest.
  Stops at the first failing step and exits non-zero.
.PARAMETER E2E
  Also build the desktop app and run the Playwright E2E suite.
.PARAMETER All
  Include pytest tests marked `models` and `slow`.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts/check.ps1 -E2E
#>
param([switch]$E2E, [switch]$All)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
# Agent shells inherit this from the VS Code extension host; it breaks Electron (AGENTS.md §8).
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue
$env:PYTHONUTF8 = '1'

function Invoke-Step([string]$Name, [string]$Dir, [scriptblock]$Command) {
  Write-Host "==> $Name" -ForegroundColor Cyan
  Push-Location (Join-Path $root $Dir)
  try {
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "step '$Name' failed with exit code $LASTEXITCODE" }
  } finally {
    Pop-Location
  }
}

$pytestArgs = @('-q')
if (-not $All) { $pytestArgs += @('-m', 'not models and not slow') }

try {
  Invoke-Step 'engine: ruff check'    'engine' { uv run ruff check . }
  Invoke-Step 'engine: ruff format'   'engine' { uv run ruff format --check . }
  Invoke-Step 'engine: mypy'          'engine' { uv run mypy }
  Invoke-Step 'engine: pytest'        'engine' { uv run pytest @pytestArgs }
  Invoke-Step 'desktop: eslint'       'apps/desktop' { pnpm lint }
  Invoke-Step 'desktop: prettier'     'apps/desktop' { pnpm format:check }
  Invoke-Step 'desktop: api types'    'apps/desktop' { pnpm gen:api:check }
  Invoke-Step 'desktop: typecheck'    'apps/desktop' { pnpm typecheck }
  Invoke-Step 'desktop: vitest'       'apps/desktop' { pnpm test }
  if ($E2E) {
    Invoke-Step 'desktop: build'      'apps/desktop' { pnpm build }
    Invoke-Step 'desktop: e2e'        'apps/desktop' { pnpm e2e }
  }
} catch {
  Write-Host "FAILED: $_" -ForegroundColor Red
  exit 1
}
Write-Host 'All checks passed.' -ForegroundColor Green
exit 0
