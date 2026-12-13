# Daily GitHub push: commits any code changes in this folder and pushes them to GitHub.
# Run by the Windows task "SolanaMemecoinGitPush" once a day; you can also run it by hand.
# Only files git tracks or that aren't ignored are pushed: the database, logs, old reports, .env
# and the Python environment stay on this PC (see .gitignore).
# Before committing it checks the changes for things that look like secrets (API keys, tokens)
# and stops without pushing if it finds one.

$ErrorActionPreference = "Continue"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here
New-Item -ItemType Directory -Force "$here\logs" | Out-Null
$log = "$here\logs\git_push.log"

function Write-Log([string]$msg) {
    $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $msg"
    $line | Out-File -Append -Encoding utf8 $log
    Write-Host $line
}

# Patterns for secrets that must never reach a public repo.
$SecretPatterns = @(
    'sk-ant-[A-Za-z0-9_-]{20,}',          # Anthropic API key
    'gh[pousr]_[A-Za-z0-9]{30,}',         # GitHub tokens
    'github_pat_[A-Za-z0-9_]{30,}',       # GitHub fine-grained token
    '\b\d{8,10}:[A-Za-z0-9_-]{35}\b',     # Telegram bot token
    'AKIA[0-9A-Z]{16}',                   # AWS access key
    '-----BEGIN [A-Z ]*PRIVATE KEY-----'  # private keys
)

function Test-Secrets([string]$text) {
    foreach ($p in $SecretPatterns) { if ($text -cmatch $p) { return $true } }
    return $false
}

try {
    git add -A 2>$null
    $files = git diff --cached --name-only
    if (-not $files) {
        Write-Log "No code changes today; nothing to push."
        git push --quiet 2>$null   # still send any earlier commit that failed to push
        exit 0
    }

    # Only added lines matter: removing a secret is fine.
    $added = (git diff --cached -U0 | Where-Object { $_ -match '^\+' -and $_ -notmatch '^\+\+\+' }) -join "`n"
    if (Test-Secrets $added) {
        git reset --quiet
        Write-Log "STOPPED: the changes contain something that looks like a secret (API key or token). Nothing was committed or pushed. Remove it and run push_daily.ps1 again."
        exit 2
    }

    $count = @($files).Count
    git commit --quiet -m "Daily update $(Get-Date -Format 'yyyy-MM-dd')" -m "Files: $(@($files) -join ', ')"
    git pull --rebase --quiet 2>$null
    git push --quiet 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Log "Committed $count file(s) but the push failed (network or sign-in). The next run will push it."
        exit 3
    }
    Write-Log "Pushed $count changed file(s): $(@($files) -join ', ')"
    exit 0
}
finally {
    $lines = Get-Content $log -Tail 500 -ErrorAction SilentlyContinue
    if ($lines) { $lines | Set-Content -Encoding utf8 $log }
}
