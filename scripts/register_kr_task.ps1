# Windows 작업 스케줄러에 'VentureNews-KR-Collectors' 작업을 등록한다(원클릭).
# - 현재 로그인 사용자 권한(관리자 권한 불필요)으로, 매 1시간마다 scripts\run_kr_collectors.ps1 을 숨김 창으로 실행
# - 로그온 중일 때만 실행(Interactive). PC 가 꺼져 있다가 켜지면 -StartWhenAvailable 로 한 번 따라잡는다.
# 사용법(PowerShell):  powershell -ExecutionPolicy Bypass -File scripts\register_kr_task.ps1
# 해제:              Unregister-ScheduledTask -TaskName VentureNews-KR-Collectors -Confirm:$false

$TaskName = "VentureNews-KR-Collectors"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$RunScript = Join-Path $PSScriptRoot "run_kr_collectors.ps1"
$LogPath = Join-Path $RepoRoot "logs\kr_collectors.log"

if (-not (Test-Path $RunScript)) {
    Write-Error "실행 스크립트를 찾지 못했다: $RunScript"
    exit 1
}

$PowerShellExe = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
$Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$RunScript`""

$Action = New-ScheduledTaskAction -Execute $PowerShellExe -Argument $Arguments -WorkingDirectory $RepoRoot
# 지금부터 1분 뒤 첫 실행, 그 뒤 1시간마다(10년간) 반복
$Trigger = New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(1)) -RepetitionInterval (New-TimeSpan -Hours 1) -RepetitionDuration (New-TimeSpan -Days 3650)
$Principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 50)

try {
    Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Principal $Principal -Settings $Settings -Description "venture-news 한국 IP 수집기(신한자산운용·신한벤처투자·군인공제회) 매시간 실행" -Force -ErrorAction Stop | Out-Null
} catch {
    Write-Error "작업 등록에 실패했다: $($_.Exception.Message)"
    exit 1
}

Write-Host "등록 완료: $TaskName (매시간 실행, 창 숨김)"
$Info = Get-ScheduledTaskInfo -TaskName $TaskName
Write-Host ("다음 실행 예정: {0}" -f $Info.NextRunTime)
Write-Host "지금 바로 한 번 돌려 보려면: Start-ScheduledTask -TaskName $TaskName"
Write-Host "결과 로그: $LogPath"
Write-Host "상태 확인: Get-ScheduledTaskInfo -TaskName $TaskName"
