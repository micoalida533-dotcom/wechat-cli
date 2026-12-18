$ErrorActionPreference = 'Stop'
$cli=Join-Path $PSScriptRoot 'wechat-cli.cmd'
$homePath=Join-Path ([IO.Path]::GetTempPath()) ('wechat-demo-'+[guid]::NewGuid().ToString('N'))
$sample=Join-Path $PSScriptRoot 'demo.jsonl'
function Invoke-DemoCheck([string[]]$Options) {
    $output=& $cli --home $homePath @Options
    if ($LASTEXITCODE -ne 0) {throw ($output -join ' ')}
    $result=($output | ConvertFrom-Json)
    if (!$result.ok) {throw $result.error}
    return $result.data
}
$first=Invoke-DemoCheck @('sync','--source',$sample)
$second=Invoke-DemoCheck @('sync','--source',$sample)
$groups=Invoke-DemoCheck @('groups','--account','demo')
$messages=Invoke-DemoCheck @('history','--account','demo','--chat','main')
$status=Invoke-DemoCheck @('doctor')
if ($first.inserted -ne 3 -or $second.duplicates -ne 3 -or $second.inserted -ne 0 -or $groups.items.Count -ne 2 -or $messages.items.Count -ne 2 -or $status.integrity -ne 'ok' -or $status.live_capture -ne $false) {throw 'Unexpected data'}
Write-Output 'PASS: 3 messages, 2 chats, 0 duplicate inserts, integrity OK. Offline only.'
Write-Output "Synthetic test data: $homePath"
