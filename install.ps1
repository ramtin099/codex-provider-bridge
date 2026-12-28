& {
    $ErrorActionPreference = 'Stop'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $url = 'https://github.com/ramtin099/codex-provider-bridge/releases/latest/download'
    $folder = New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString()))
    $exe = Join-Path $folder.FullName 'AbanCodex.exe'
    $checksums = Join-Path $folder.FullName 'SHA256SUMS.txt'
    Invoke-WebRequest "$url/SHA256SUMS.txt" -OutFile $checksums -UseBasicParsing
    if ((Get-Content $checksums -Raw) -notmatch '(?m)^([a-fA-F0-9]{64})  AbanCodex\.exe\r?$') { throw 'Missing release checksum' }
    $expected = $Matches[1]
    Invoke-WebRequest "$url/AbanCodex.exe" -OutFile $exe -UseBasicParsing
    if ((Get-FileHash $exe -Algorithm SHA256).Hash -ne $expected) { throw 'Checksum mismatch' }
    Write-Host "Verified download: $exe"
    Start-Process -FilePath $exe
}
