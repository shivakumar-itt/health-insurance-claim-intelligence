<#
.SYNOPSIS
  Windows task runner with the same targets as the Makefile.
.EXAMPLE
  ./tasks.ps1 setup
  ./tasks.ps1 run
  ./tasks.ps1 test
  ./tasks.ps1 lint
.EXAMPLE
  ./tasks.ps1 plans-refresh                          # read changed plan documents into drafts
  ./tasks.ps1 plans-review care-supreme              # show a draft
  ./tasks.ps1 plans-approve care-supreme -StillSold  # show it to visitors
  ./tasks.ps1 plans-restore care-supreme             # go back to the earlier version
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet('help', 'setup', 'env', 'up', 'down', 'migrate', 'run', 'run-api', 'run-web',
        'test', 'test-unit', 'test-backend', 'test-frontend', 'lint', 'format',
        'plans-refresh', 'plans-review', 'plans-approve', 'plans-restore')]
    [string]$Task = 'help',
    # Plan ids from config/plans/sources.yaml (refresh and review: all plans if left out).
    [Parameter(Position = 1, ValueFromRemainingArguments)]
    [string[]]$Plan = @(),
    # plans-approve: you have checked that the insurer still sells the plan.
    [switch]$StillSold
)

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Frontend = Join-Path $Root 'frontend'

function Invoke-Native {
    param([Parameter(Mandatory)][string]$Exe, [string[]]$Arguments = @())
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed ($LASTEXITCODE): $Exe $($Arguments -join ' ')"
    }
}

function Invoke-Uv { param([string[]]$Arguments) Invoke-Native 'uv' (@('run', '--directory', $Backend) + $Arguments) }
function Invoke-Npm { param([string[]]$Arguments) Invoke-Native 'npm' (@('--prefix', $Frontend) + $Arguments) }

function Invoke-Env {
    $envFile = Join-Path $Root '.env'
    if (-not (Test-Path $envFile)) {
        Copy-Item (Join-Path $Root '.env.example') $envFile
        Write-Output 'Created .env from .env.example'
    }
}

function Invoke-Up { Invoke-Env; Push-Location $Root; try { Invoke-Native 'docker' @('compose', 'up', '-d', '--wait') } finally { Pop-Location } }
function Invoke-Migrate { Invoke-Up; Invoke-Uv @('alembic', 'upgrade', 'head') }

function Invoke-Plans { param([string[]]$Arguments) Invoke-Uv (@('python', '-m', 'app.plan_admin') + $Arguments) }

function Invoke-Run {
    Invoke-Migrate
    $api = Start-Process -FilePath 'uv' -ArgumentList @('run', '--directory', "`"$Backend`"", 'python', '-m', 'app') -NoNewWindow -PassThru
    try {
        Invoke-Npm @('run', 'dev')
    }
    finally {
        # Stop the whole tree: `uv run` starts python (and the reloader) as child processes.
        if (-not $api.HasExited) { & taskkill.exe /PID $api.Id /T /F | Out-Null }
    }
}

switch ($Task) {
    'help' { Write-Output 'Targets: setup up down migrate run test test-unit lint format plans-refresh plans-review plans-approve plans-restore' }
    'setup' {
        Invoke-Env
        Invoke-Native 'uv' @('sync', '--directory', $Backend)
        Invoke-Npm @('ci')
    }
    'env' { Invoke-Env }
    'up' { Invoke-Up }
    'down' { Push-Location $Root; try { Invoke-Native 'docker' @('compose', 'down') } finally { Pop-Location } }
    'migrate' { Invoke-Migrate }
    'run' { Invoke-Run }
    'run-api' { Invoke-Uv @('python', '-m', 'app') }
    'run-web' { Invoke-Npm @('run', 'dev') }
    'test' {
        Invoke-Up
        Invoke-Uv @('pytest')
        Invoke-Npm @('run', 'test')
    }
    'test-unit' {
        Invoke-Uv @('pytest', '-m', 'not integration')
        Invoke-Npm @('run', 'test')
    }
    'test-backend' { Invoke-Uv @('pytest') }
    'test-frontend' { Invoke-Npm @('run', 'test') }
    'lint' {
        Invoke-Uv @('ruff', 'check', '.')
        Invoke-Uv @('black', '--check', '.')
        Invoke-Uv @('mypy')
        Invoke-Npm @('run', 'typecheck')
        Invoke-Npm @('run', 'lint')
        Invoke-Npm @('run', 'format:check')
    }
    'plans-refresh' { Invoke-Plans (@('refresh') + $Plan) }
    'plans-review' { Invoke-Plans (@('review') + $Plan) }
    'plans-approve' { Invoke-Plans (@('approve') + $Plan + $(if ($StillSold) { '--still-sold' })) }
    'plans-restore' { Invoke-Plans (@('restore') + $Plan) }
    'format' {
        Invoke-Uv @('ruff', 'check', '--fix', '.')
        Invoke-Uv @('black', '.')
        Invoke-Npm @('run', 'format')
    }
}
