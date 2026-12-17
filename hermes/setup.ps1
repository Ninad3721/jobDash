# Connects the page reader on this PC to JobDash and schedules it with Hermes.
# JobDash shows you the exact command to run, under Settings, Job sources.
param(
    [Parameter(Mandatory = $true)][string]$Url,
    [Parameter(Mandatory = $true)][string]$Token
)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
function Write-Step($text) { Write-Host "`n> $text" -ForegroundColor Green }

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host 'uv is needed to set up Python. Install it with this command, open a new terminal, and run setup again:'
    Write-Host '  winget install astral-sh.uv'
    exit 1
}

Write-Step 'Saving the connection'
$config = @{ url = $Url; token = $Token } | ConvertTo-Json
[IO.File]::WriteAllText("$here\config.json", $config)

Write-Step 'Installing the reader (the first time takes a few minutes)'
$python = "$here\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { uv venv --python 3.12 "$here\.venv"; if ($LASTEXITCODE) { exit 1 } }
uv pip install --quiet --python $python -r "$here\requirements.txt"; if ($LASTEXITCODE) { exit 1 }
& $python -m playwright install chromium; if ($LASTEXITCODE) { exit 1 }

Write-Step 'Checking the connection to JobDash'
& $python "$here\reader.py" check; if ($LASTEXITCODE) { exit 1 }

if (Get-Command hermes -ErrorAction SilentlyContinue) {
    Write-Step 'Scheduling with Hermes'
    $root = if ($env:HERMES_HOME) { $env:HERMES_HOME } else { "$env:LOCALAPPDATA\hermes" }
    New-Item -ItemType Directory -Force "$root\scripts", "$root\skills\jobdash-reader" | Out-Null
    $wrapper = @"
# Written by JobDash setup. Runs the page reader and passes on its summary.
import subprocess, sys
r = subprocess.run([r"$python", r"$here\reader.py", "run"], capture_output=True, text=True, encoding="utf-8", errors="replace")
out = r.stdout.strip() or r.stderr.strip()[-500:]
if out:
    print(out)
sys.exit(r.returncode)
"@
    [IO.File]::WriteAllText("$root\scripts\jobdash.py", $wrapper)
    $skill = [IO.File]::ReadAllText("$here\SKILL.md").Replace('{READER}', "$here\reader.py").Replace('{PYTHON}', $python)
    [IO.File]::WriteAllText("$root\skills\jobdash-reader\SKILL.md", $skill)
    if ((hermes cron list | Out-String) -notmatch 'jobdash-reader') {
        # Every 30 minutes it asks JobDash whether a run is due. Sites are opened once a day.
        hermes cron create 'every 30m' --no-agent --script jobdash.py --deliver local --name jobdash-reader
        if ($LASTEXITCODE) { exit 1 }
    }
    Write-Host "`nIf Hermes isn't running in the background yet, run: hermes gateway install"
}
else {
    Write-Host "`nHermes isn't installed yet, so nothing is scheduled. Install it, open a new terminal, and run this setup again:" -ForegroundColor Yellow
    Write-Host '  iex (irm https://raw.githubusercontent.com/NousResearch/hermes-agent/main/scripts/install.ps1)'
}

Write-Host "`nNext: sign in to LinkedIn and X once by running hermes\signin.cmd" -ForegroundColor Green
