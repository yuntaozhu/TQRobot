# 用源码启动 BumiServer（含 /teach 示教工作台）。请先关掉旧的 BumiServer.exe。
$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)

Write-Host "== stop :9550 =="
Get-NetTCPConnection -LocalPort 9550 -ErrorAction SilentlyContinue |
  Select-Object -ExpandProperty OwningProcess -Unique |
  ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 1

$candidates = @(
  (Join-Path $PSScriptRoot "..\.venv\Scripts\python.exe"),
  "python",
  "py"
)
$py = $null
foreach ($c in $candidates) {
  if ($c -eq "python" -or $c -eq "py") { $py = $c; break }
  if (Test-Path $c) { $py = (Resolve-Path $c).Path; break }
}

Write-Host "Using: $py"
Write-Host "Then open: http://127.0.0.1:9550/teach  (Ctrl+F5)"
& $py (Join-Path $PSScriptRoot "bumi_server.py")
