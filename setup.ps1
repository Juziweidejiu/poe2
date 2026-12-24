<#
.SYNOPSIS
  One-click setup for PoE2 local toolchain (friends & multi-machine friendly).
.DESCRIPTION
  Downloads external runtimes listed in README.md without committing large binaries to Git.
  Uses .NET HttpClient (supports redirects and system proxy, avoids curl TLS reset issues on Windows).
.PARAMETER Component
  Choose what to install: pob2 | poe2brain | pob4agents | all
#>
param(
    [ValidateSet("pob2", "poe2brain", "pob4agents", "all")]
    [string]$Component = "pob2",
    [string]$PoBVersion = "v0.28.0",
    [ValidateSet("international", "cn")]
    [string]$Region = "international"
)

$ErrorActionPreference = "Stop"
$RepoRoot = $PSScriptRoot
Add-Type -AssemblyName System.Net.Http
Add-Type -AssemblyName System.IO.Compression.FileSystem

function Download-FileRobust {
    param([string]$Url, [string]$OutPath)
    Write-Host "Downloading: $Url" -ForegroundColor Cyan
    $handler = New-Object System.Net.Http.HttpClientHandler
    $handler.AllowAutoRedirect = $true
    $client = New-Object System.Net.Http.HttpClient($handler)
    $client.Timeout = [TimeSpan]::FromMinutes(15)
    $client.DefaultRequestHeaders.UserAgent.ParseAdd("Mozilla/5.0")
    try {
        $resp = $client.GetAsync($Url, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).Result
        $resp.EnsureSuccessStatusCode() | Out-Null
        $total = $resp.Content.Headers.ContentLength
        $inStream = $resp.Content.ReadAsStreamAsync().Result
        $outStream = [System.IO.File]::Create($OutPath)
        $buffer = New-Object byte[] (1MB)
        $done = 0L
        $lastPct = -1
        try {
            while (($read = $inStream.Read($buffer, 0, $buffer.Length)) -gt 0) {
                $outStream.Write($buffer, 0, $read)
                $done += $read
                if ($total -gt 0) {
                    $pct = [int](($done * 100) / $total)
                    if ($pct -ge $lastPct + 10) {
                        Write-Host ("  {0}% ({1:N1}/{2:N1} MB)" -f $pct, ($done/1MB), ($total/1MB))
                        $lastPct = $pct
                    }
                }
            }
        } finally {
            $outStream.Close()
            $inStream.Close()
        }
    } finally {
        $client.Dispose()
    }
}

function Install-PoB2 {
    $pobDir = Join-Path $RepoRoot "PathOfBuilding-PoE2"
    if (Test-Path (Join-Path $pobDir "lua51.dll")) {
        Write-Host "PathOfBuilding-PoE2 already exists, skipping." -ForegroundColor Green
        return
    }
    New-Item -ItemType Directory -Force -Path $pobDir | Out-Null
    $zip = Join-Path $RepoRoot "pob2_tmp.zip"
    $url = "https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/releases/download/$PoBVersion/PathOfBuildingCommunity-PoE2-Portable.zip"
    Download-FileRobust -Url $url -OutPath $zip
    Write-Host "Extracting PoB2 Portable..." -ForegroundColor Cyan
    [System.IO.Compression.ZipFile]::ExtractToDirectory($zip, $pobDir)
    Remove-Item $zip -Force

    $rawBase = "https://raw.githubusercontent.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/$PoBVersion/src"
    foreach ($f in @("HeadlessWrapper.lua", "_SimpleGraphic.def.lua")) {
        $content = Invoke-RestMethod -Uri "$rawBase/$f" -Headers @{"User-Agent"="Mozilla/5.0"}
        [System.IO.File]::WriteAllText((Join-Path $pobDir $f), $content, (New-Object System.Text.UTF8Encoding($false)))
    }
    Write-Host "PoB2 installed to $pobDir" -ForegroundColor Green
}

function Install-Poe2Brain {
    $dir = Join-Path $RepoRoot "poe2brain"
    if (-not (Test-Path $dir)) {
        git clone --depth 1 https://github.com/lifan-builds/poe2brain.git $dir
    }
    python -m venv (Join-Path $dir ".venv")
    & (Join-Path $dir ".venv\Scripts\python.exe") -m pip install -e $dir
    & (Join-Path $dir ".venv\Scripts\poe2.exe") bootstrap pob2
    & (Join-Path $dir ".venv\Scripts\poe2.exe") init $Region
    Write-Host "poe2brain ready ($Region)." -ForegroundColor Green
}

function Install-Pob4Agents {
    $dir = Join-Path $RepoRoot "pob4agents2"
    if (Test-Path (Join-Path $dir "pob2.exe")) {
        Write-Host "pob4agents2 already exists, skipping." -ForegroundColor Green
        return
    }
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $zip = Join-Path $RepoRoot "p4a2_tmp.zip"
    $url = "https://github.com/Path-of-Agents/pob4agents/releases/download/poe2-v0.2.22/pob4agents2-0.2.22-windows-x64.zip"
    Download-FileRobust -Url $url -OutPath $zip
    [System.IO.Compression.ZipFile]::ExtractToDirectory($zip, $dir)
    Remove-Item $zip -Force
    & (Join-Path $dir "pob2.exe") bootstrap
    & (Join-Path $dir "pob2.exe") setup --workspace $RepoRoot
    Write-Host "pob4agents2 ready." -ForegroundColor Green
}

if ($Component -in @("pob2", "all")) { Install-PoB2 }
if ($Component -in @("poe2brain", "all")) { Install-Poe2Brain }
if ($Component -in @("pob4agents", "all")) { Install-Pob4Agents }

Write-Host "`nOptional Python packages for passive tree visual guides:" -ForegroundColor Yellow
Write-Host "  pip install pillow numpy"
