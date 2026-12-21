$ErrorActionPreference = "SilentlyContinue"
$Root = "c:\Users\Admin\.gemini\antigravity\scratch\shopee-care-ads"
Set-Location $Root

$Py = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) {
    $Py = "python"
}

while ($true) {
    $listening = Get-NetTCPConnection -LocalPort 8787 -State Listen -ErrorAction SilentlyContinue
    if (-not $listening) {
        $proc = Start-Process -FilePath $Py -ArgumentList "-m uvicorn app.server:app --host 127.0.0.1 --port 8787" -WorkingDirectory $Root -WindowStyle Hidden -PassThru
        if ($proc) {
            $proc.WaitForExit()
        }
    }
    Start-Sleep -Seconds 3
}
