$ErrorActionPreference='Stop'
$python=Join-Path $PSScriptRoot 'runtime\python.exe'
if (!(Test-Path -LiteralPath $python)) { $python=Join-Path $PSScriptRoot '.venv\Scripts\python.exe' }
if (!(Test-Path -LiteralPath $python)) { $python=(Get-Command python.exe).Source }
$proc=Start-Process -FilePath $python -WorkingDirectory $PSScriptRoot -WindowStyle Hidden -ArgumentList '-I -B wechat_cli.py watch' -PassThru
Start-Sleep -Milliseconds 800
if ($proc.HasExited) { throw 'Watcher exited. Check wechat-cli status or run watch in foreground.' }
& $python -I -B (Join-Path $PSScriptRoot 'wechat_cli.py') status
