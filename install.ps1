$ErrorActionPreference = 'Stop'
$venv = Join-Path $PSScriptRoot '.venv'
python -m venv --without-pip $venv
if ($LASTEXITCODE -ne 0) { throw 'Python 3.10+ required' }
& (Join-Path $venv 'Scripts\python.exe') -I -B (Join-Path $PSScriptRoot 'test_cli.py')
if ($LASTEXITCODE -ne 0) { throw 'CLI tests failed' }
$old = [Environment]::GetEnvironmentVariable('Path','User')
if ($old -split ';' -notcontains $PSScriptRoot) {
    [Environment]::SetEnvironmentVariable('Path',($old.TrimEnd(';') + ';' + $PSScriptRoot).TrimStart(';'),'User')
}
Write-Output 'Open a new terminal and run wechat-cli doctor.'
