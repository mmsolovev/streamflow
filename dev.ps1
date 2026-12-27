[CmdletBinding()]
param(
    [switch]$Reset,
    [switch]$Empty,
    [switch]$Large,
    [switch]$Stop,
    [string]$PgBin
)
$ErrorActionPreference = 'Stop'
if ($Empty -and $Large) { throw 'Choose either -Empty or -Large.' }
if ($Stop -and ($Reset -or $Empty -or $Large)) { throw 'Use -Stop separately.' }
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$options = @()
if ($Stop) { $options += '--stop' }
if ($Reset) { $options += '--reset' }
if ($Empty) { $options += '--empty' }
if ($Large) { $options += '--large' }
if ($PgBin) { $options += @('--pg-bin', $PgBin) }
& $python -I (Join-Path $PSScriptRoot 'sandbox\launch.py') @options
if ($LASTEXITCODE -ne 0) { throw "Sandbox exit code: $LASTEXITCODE" }
