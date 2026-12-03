# One-command setup for JobRadar on Windows (macOS / Linux: scripts/setup.sh).
#
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
#
# 1. Checks Docker Desktop is installed and running.
# 2. Creates config\config.yaml and .env from the examples (kept if they already exist).
# 3. Asks for a password and the optional keys. They are written to .env only, never shown
#    on screen and never sent anywhere. Press Enter to skip or keep the current value.
# 4. Builds and starts JobRadar, waits until it answers, and prints the address.
# Safe to run again: it keeps your settings and data, and rebuilds after a `git pull`.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

function Write-Step($text) { Write-Host $text -ForegroundColor Cyan }
function Exit-Setup($text) { Write-Host $text -ForegroundColor Red; exit 1 }

# ---- 1. Docker -------------------------------------------------------------------------
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Exit-Setup "Docker isn't installed. Get Docker Desktop: https://docs.docker.com/desktop/install/windows-install/"
}
docker compose version *> $null
if ($LASTEXITCODE -ne 0) { Exit-Setup "Docker Compose v2 is missing ('docker compose'). Update Docker Desktop, then run this again." }
docker info *> $null
if ($LASTEXITCODE -ne 0) { Exit-Setup "Docker Desktop isn't running. Start it, wait for 'Engine running', then run this again." }

# ---- 2. Config files -------------------------------------------------------------------
if (-not (Test-Path config\config.yaml)) {
    Copy-Item config\config.example.yaml config\config.yaml
    Write-Step "Created config\config.yaml (defaults; you'll set your preferences in the app)."
}
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Step "Created .env" }
New-Item -ItemType Directory -Force data | Out-Null
$EnvPath = (Resolve-Path .env).Path
$Utf8 = New-Object System.Text.UTF8Encoding($false)  # no BOM

function Get-EnvValue($key) {
    $line = [IO.File]::ReadAllLines($EnvPath) | Where-Object { $_.StartsWith("$key=") } | Select-Object -Last 1
    if (-not $line) { return "" }
    $v = $line.Substring($key.Length + 1)
    if ($v.Length -ge 2 -and $v.StartsWith("'") -and $v.EndsWith("'")) { $v = $v.Substring(1, $v.Length - 2) }
    return $v
}

# Single quotes stop Docker Compose from reading $ or # inside the value.
function Write-EnvValue($key, $value) {
    $lines = [Collections.Generic.List[string]]::new()
    $done = $false
    foreach ($l in [IO.File]::ReadAllLines($EnvPath)) {
        if ($l.StartsWith("$key=")) { $lines.Add("$key='$value'"); $done = $true } else { $lines.Add($l) }
    }
    if (-not $done) { $lines.Add("$key='$value'") }
    [IO.File]::WriteAllText($EnvPath, ($lines -join "`n") + "`n", $Utf8)  # LF, no BOM
}

function Read-Secret($key, $prompt) {
    if (Get-EnvValue $key) { $prompt += " [set; Enter keeps it]" } else { $prompt += " [Enter to skip]" }
    $secure = Read-Host -Prompt $prompt -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { $value = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
    if ($value.Contains("'")) { Exit-Setup "$key can't contain a single quote ('). Run this again." }
    if ($value) { Write-EnvValue $key $value }
}

function Read-Answer($prompt, $default) {
    $v = Read-Host -Prompt "$prompt [$default]"
    if ($v) { return $v } else { return $default }
}

# ---- 3. Where it runs, password and keys -------------------------------------------------
Write-Host ""
Write-Step "Where will JobRadar run?"
Write-Host "  1) This computer only (default)"
Write-Host "  2) This computer, and other devices on my home network (phone, laptop)"
Write-Host "  3) A server with a domain name, over HTTPS"
$mode = Read-Answer "Choose 1, 2 or 3" "1"
if ($mode -notin @("1", "2", "3")) { Exit-Setup "Please choose 1, 2 or 3." }

Write-Host ""
Write-Step "Password (you type it in the browser; any user name works)"
if ($mode -eq "1") { Write-Host "Optional when only this computer can reach JobRadar." }
else { Write-Host "Required: other devices can reach JobRadar." }
Read-Secret "JOBRADAR_PASSWORD" "Password"
if ($mode -ne "1" -and -not (Get-EnvValue "JOBRADAR_PASSWORD")) {
    Exit-Setup "A password is required for options 2 and 3. Run this again and set one."
}

$composeArgs = @()
switch ($mode) {
    "1" { Write-EnvValue "JOBRADAR_WEB_BIND" "127.0.0.1"; Write-EnvValue "JOBRADAR_PUBLIC_URL" "http://localhost:3000" }
    "2" { Write-EnvValue "JOBRADAR_WEB_BIND" "0.0.0.0"; Write-EnvValue "JOBRADAR_PUBLIC_URL" "http://localhost:3000" }
    "3" {
        Write-EnvValue "JOBRADAR_WEB_BIND" "127.0.0.1"
        $domain = Read-Answer "Domain name (its DNS must point to this server)" (Get-EnvValue "JOBRADAR_DOMAIN")
        if (-not $domain) { Exit-Setup "A domain name is needed for HTTPS." }
        Write-EnvValue "JOBRADAR_DOMAIN" $domain
        Write-EnvValue "JOBRADAR_PUBLIC_URL" "https://$domain"
        $composeArgs = @("--profile", "https")
    }
}

Write-Host ""
Write-Step "Optional keys (you can add them later in .env)"
Write-Host "Anthropic API key: tailored resumes, cover letters, web search, interview prep."
Read-Secret "ANTHROPIC_API_KEY" "ANTHROPIC_API_KEY"
Write-Host "Gmail app password: reads job-alert and recruiter emails (read-only)."
Write-Host "  Create one at Google Account > Security > 2-Step Verification > App passwords;"
Write-Host "  enter your Gmail address later in the app under Settings > Email."
Read-Secret "JOBRADAR_IMAP_PASSWORD" "JOBRADAR_IMAP_PASSWORD"

# ---- 4. Build and start ----------------------------------------------------------------
Write-Host ""
Write-Step "Building and starting JobRadar (the first build takes a few minutes)..."
docker compose @composeArgs up -d --build
if ($LASTEXITCODE -ne 0) { Exit-Setup "docker compose failed; see the messages above." }

Write-Host -NoNewline "Waiting for JobRadar to start"
$ok = $false
for ($i = 0; $i -lt 90; $i++) {
    docker compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=2)" *> $null
    if ($LASTEXITCODE -eq 0) { $ok = $true; break }
    Write-Host -NoNewline "."
    Start-Sleep -Seconds 2
}
Write-Host ""
if (-not $ok) { Exit-Setup "JobRadar didn't start. See what went wrong with: docker compose logs api" }

switch ($mode) {
    "1" { $url = "http://localhost:3000" }
    "2" {
        $ip = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" -and $_.PrefixOrigin -ne "WellKnown" } |
            Select-Object -First 1).IPAddress
        if (-not $ip) { $ip = "this-computer-ip" }
        $url = "http://localhost:3000 (other devices: http://${ip}:3000; allow Docker through Windows Firewall if asked)"
    }
    "3" { $url = "https://" + (Get-EnvValue "JOBRADAR_DOMAIN") }
}

Write-Host ""
Write-Step "JobRadar is running: $url"
Write-Host "Next: upload your resume, choose titles and preferences; the first crawl starts when you finish."
Write-Host "The weekly crawl runs while Docker Desktop is running. Stop: docker compose stop  |  Update: git pull, then run this again"
