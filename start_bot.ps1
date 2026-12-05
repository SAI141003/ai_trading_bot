$ErrorActionPreference = "Stop"

$python = Get-Command python -ErrorAction Stop
$outputLog = Join-Path $PSScriptRoot "scheduler_output.log"
$errorLog = Join-Path $PSScriptRoot "scheduler_error.log"

Start-Process `
    -FilePath $python.Source `
    -ArgumentList "`"$PSScriptRoot\auto_scheduler.py`"" `
    -WorkingDirectory $PSScriptRoot `
    -RedirectStandardOutput $outputLog `
    -RedirectStandardError $errorLog

Write-Output "Bot scheduler started. Logs: $outputLog and $errorLog"
