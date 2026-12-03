# forever-market setup for Windows. Run once from the repo folder:
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

# 1. Python 3.11+ (tomllib) -------------------------------------------------
$py = (Get-Command py -ErrorAction SilentlyContinue)
if ($py) { $exe = 'py'; $args0 = @('-3') } else { $exe = 'python'; $args0 = @() }
$ver = & $exe @args0 -c "import sys; print(sys.version_info >= (3, 11))" 2>$null
if ($ver -ne 'True') {
    Write-Host 'Python 3.11+ not found. Installing with winget...'
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    Write-Host 'Python installed. Open a new PowerShell window and run this script again.'
    exit 1
}
$pyw = (& $exe @args0 -c "import sys, os; print(os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'))").Trim()

# 2. Credentials file (never committed) ---------------------------------------
$local = Join-Path $repo 'config.local.toml'
if (-not (Test-Path $local)) {
    $id = Read-Host 'Blizzard API client ID'
    $secret = Read-Host 'Blizzard API client secret'
    $wow = "C:\Program Files (x86)\World of Warcraft\_forever_"
    $addon = "$wow\Interface\AddOns\ForeverMarket"
    $acct = Get-ChildItem "$wow\WTF\Account" -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -ne 'SavedVariables' } | Select-Object -First 1
    $sv = if ($acct) { "$($acct.FullName)\SavedVariables\ForeverMarket.lua" } else { '' }
    @"
addon_dir = '$addon'
saved_variables = '$sv'

[api]
client_id = '$id'
client_secret = '$secret'
region = 'us'

[git]
push = true
"@ | Set-Content -Encoding UTF8 $local
    Write-Host "Saved $local"
}

# git identity for the hourly commits (this repo only)
if (Get-Command git -ErrorAction SilentlyContinue) {
    if (-not (git config user.email)) { git config user.email "forever-market@localhost"; git config user.name "forever-market" }
}

# 3. Test the API and list houses ---------------------------------------------
& $exe @args0 -m fm check

# 4. Hourly scheduled task (runs while you're logged in, wakes the PC if allowed)
$action = New-ScheduledTaskAction -Execute $pyw -Argument '-m fm hourly' -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).Date.AddMinutes(20) -RepetitionInterval (New-TimeSpan -Hours 1)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Minutes 30) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'ForeverMarket hourly scan' -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Write-Host 'Scheduled: ForeverMarket hourly scan (every hour at :20). Running the first scan now...'
& $exe @args0 -m fm scan
Write-Host "Done. Report: $repo\reports\latest.md"
