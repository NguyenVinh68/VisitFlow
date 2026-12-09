param(
    [switch]$Kiosk
)

$ErrorActionPreference = "Stop"
$projectPath = Split-Path -Parent $MyInvocation.MyCommand.Path
$venvPath = Join-Path $projectPath ".venv"
$pythonPath = Join-Path $venvPath "Scripts\python.exe"
$apiPort = 8765
$needsInstall = $false

if (-not (Test-Path -LiteralPath $pythonPath)) {
    python -m venv $venvPath
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $pythonPath)) {
        throw "Không tạo được môi trường Python. Hãy cài Python và kiểm tra PATH rồi chạy lại."
    }
    $needsInstall = $true
} else {
    & $pythonPath -c "import fastapi, uvicorn, jwt, qrcode, requests, PIL, cv2" 2>$null
    if ($LASTEXITCODE -ne 0) {
        $needsInstall = $true
    }
}

if ($needsInstall) {
    & $pythonPath -m pip install --disable-pip-version-check -r (Join-Path $projectPath "requirements.txt")
    if ($LASTEXITCODE -ne 0) {
        throw "Không cài được thư viện Python. Kiểm tra kết nối mạng rồi chạy lại run.ps1."
    }
}

$apiHealthy = $false
$wrongService = $false
try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:$apiPort/health" -TimeoutSec 2
    if ($health.ok) {
        if ($health.service -ne "VisitFlow") {
            $wrongService = $true
        } else {
            $apiHealthy = $true
        }
    }
} catch {
    $apiHealthy = $false
}
if ($wrongService) {
    throw "Cổng $apiPort đang được một dịch vụ khác hoặc phiên bản VisitFlow cũ sử dụng. Hãy đóng dịch vụ đó rồi chạy lại run.ps1."
}

if (-not $apiHealthy) {
    Start-Process -FilePath $pythonPath `
        -ArgumentList @("-m", "uvicorn", "visitflow.backend:app", "--host", "127.0.0.1", "--port", "$apiPort") `
        -WorkingDirectory $projectPath `
        -WindowStyle Hidden | Out-Null

    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        Start-Sleep -Seconds 1
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:$apiPort/health" -TimeoutSec 2
            if ($health.ok) {
                if ($health.service -ne "VisitFlow") {
                    $wrongService = $true
                    break
                }
                $apiHealthy = $true
                break
            }
        } catch {
            $apiHealthy = $false
        }
    }
}

if ($wrongService) {
    throw "Cổng $apiPort đang được một dịch vụ khác hoặc phiên bản VisitFlow cũ sử dụng. Hãy đóng dịch vụ đó rồi chạy lại run.ps1."
}
if (-not $apiHealthy) {
    throw "VisitFlow API không khởi động được trên cổng $apiPort."
}

$env:VISITFLOW_API_URL = "http://127.0.0.1:$apiPort"
if ($Kiosk) {
    & $pythonPath -m visitflow.desktop --kiosk
} else {
    & $pythonPath -m visitflow.desktop
}
