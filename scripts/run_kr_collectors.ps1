# 한국 IP 가 필요한 수집기(신한자산운용·신한벤처투자·군인공제회)를 Windows PC 에서 실행한다.
# - GitHub Actions(해외 서버)에서는 신한자산운용·신한벤처투자는 IP 차단으로 실패하고 군인공제회도 접속이 불안정하다.
# - Windows 작업 스케줄러(VentureNews-KR-Collectors)가 매시간 실행하며, 직접 실행해도 된다.
#   1) origin/main 최신 상태로 맞춤(git pull --rebase)
#   2) 수집기 3종을 차례로 실행(하나가 실패해도 나머지 계속)
#   3) data/ 가 바뀌면 커밋해서 origin/main 으로 푸시(봇 커밋과 충돌하면 rebase 후 최대 3회 재시도)
# 로그: logs\kr_collectors.log

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$LogDir = Join-Path $RepoRoot "logs"
if (-not (Test-Path $LogDir)) { New-Item -ItemType Directory -Path $LogDir -Force | Out-Null }
$LogPath = Join-Path $LogDir "kr_collectors.log"

# 로그가 2MB 를 넘으면 한 번 비운다(직전 내용은 .old 로 남김)
if ((Test-Path $LogPath) -and ((Get-Item $LogPath).Length -gt 2MB)) {
    Move-Item -Path $LogPath -Destination ($LogPath + ".old") -Force
}

function Write-Log {
    param([string]$Message)
    $line = "{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message
    Add-Content -Path $LogPath -Value $line -Encoding UTF8
    Write-Host $line
}

# 파이썬 출력이 콘솔/파일 인코딩 때문에 깨지지 않도록 UTF-8 로 맞춘다.
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

Write-Log "===== 시작 (repo: $RepoRoot) ====="

# 1) 최신 main 으로 맞춘다.
& git pull --rebase -X theirs origin main *>> $LogPath
if ($LASTEXITCODE -ne 0) {
    Write-Log "git pull 실패 (exit=$LASTEXITCODE) — 이번 실행을 건너뛴다"
    exit 1
}

# 2) 수집기 3종을 차례로 실행한다. 실패해도 다음 수집기는 계속 진행.
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    Write-Log "py 런처를 찾지 못했다 — Python 설치(py --version)와 'py -m pip install -r requirements.txt'를 확인해 달라"
    exit 1
}

$Collectors = @(
    "scripts/collect_shinhanam.py",
    "scripts/collect_shinhanvc.py",
    "scripts/collect_mmaa.py"
)
$Failed = @()
foreach ($Script in $Collectors) {
    Write-Log "--- 실행: py $Script ---"
    & py $Script *>> $LogPath
    $Code = $LASTEXITCODE
    if ($Code -eq 0) {
        Write-Log "성공: $Script"
    } else {
        Write-Log "실패: $Script (exit=$Code)"
        $Failed += $Script
    }
}

# 3) data/ 에 변경이 있으면 커밋하고 푸시한다.
$Changes = (& git status --porcelain -- data/) -join "`n"
if ($Changes.Trim().Length -eq 0) {
    Write-Log "data/ 변경 없음 — 커밋 생략"
} else {
    & git add data/ *>> $LogPath
    & git commit -m "data: 한국 IP 수집기 갱신" *>> $LogPath
    if ($LASTEXITCODE -ne 0) {
        Write-Log "git commit 실패 (exit=$LASTEXITCODE)"
        exit 1
    }
    $Pushed = $false
    for ($Attempt = 1; $Attempt -le 3; $Attempt++) {
        & git push origin main *>> $LogPath
        if ($LASTEXITCODE -eq 0) { $Pushed = $true; break }
        Write-Log "git push 거절됨 (시도 $Attempt/3) — rebase 후 재시도"
        Start-Sleep -Seconds 5
        & git pull --rebase -X theirs origin main *>> $LogPath
    }
    if (-not $Pushed) {
        Write-Log "git push 3회 실패 — 다음 실행에서 다시 시도한다"
        exit 1
    }
    Write-Log "커밋·푸시 완료"
}

if ($Failed.Count -gt 0) {
    Write-Log "===== 끝: 실패한 수집기 $($Failed -join ', ') ====="
    exit 1
}
Write-Log "===== 끝: 모두 성공 ====="
exit 0
