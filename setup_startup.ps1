# Đăng ký mở tự động Generos Care Ads Workbench mỗi lần bật máy Windows
$proj = Split-Path -Parent $MyInvocation.MyCommand.Path
$bat = Join-Path $proj "start_care_ads.bat"
$startupDir = [Environment]::GetFolderPath("Startup")
$lnkPath = Join-Path $startupDir "Generos Shopee Care Ads.lnk"

$wsh = New-Object -ComObject WScript.Shell
$sc = $wsh.CreateShortcut($lnkPath)
$sc.TargetPath = $bat
$sc.WorkingDirectory = $proj
$sc.Description = "Khởi động Generos Shopee Care Ads Workbench & tự tải báo cáo ngày mới nếu chưa có"
$sc.Save()

Write-Host "Đã tạo shortcut khởi động cùng Windows tại: $lnkPath" -ForegroundColor Green
