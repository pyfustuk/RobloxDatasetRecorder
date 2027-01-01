# Roblox Video Studio - Self-healing Windows bootstrapper
# Auto-detects/installs official Python 3.12 (ignores Windows Store stub),
# creates local .venv, installs opencv/customtkinter/pillow/numpy/imageio-ffmpeg/mss,
# logs everything to setup_log.txt, and launches recorder_app.py automatically.
param(
    [switch]$CheckOnly
)
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$AppDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $AppDir
$LogPath = Join-Path $AppDir "setup_log.txt"
try { Start-Transcript -Path $LogPath -Append | Out-Null } catch {}

function Write-Step($msg, $col = "Cyan") {
    Write-Host "[REC] $msg" -ForegroundColor $col
}

function Find-RealPython {
    $cands = @()
    foreach ($p in @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python313\python.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Python\Python311\python.exe"),
        "C:\Program Files\Python312\python.exe",
        "C:\Program Files\Python311\python.exe"
    )) {
        if ($p -and (Test-Path -LiteralPath $p)) { $cands += $p }
    }
    try {
        $found = & where.exe python 2>$null
        if ($found) {
            foreach ($f in $found) {
                if ($f -and ($f -notmatch "WindowsApps") -and (Test-Path -LiteralPath $f)) {
                    $cands += $f.Trim()
                }
            }
        }
    } catch {}
    foreach ($exe in ($cands | Select-Object -Unique)) {
        try {
            $ver = & $exe -c "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')" 2>$null
            if ($LASTEXITCODE -eq 0 -and $ver -match "^3\.(10|11|12|13)$") {
                return $exe
            }
        } catch {}
    }
    return $null
}

function Download-VerifiedExe($url, $outPath, $publisherMatch) {
    Write-Step "Downloading: $url" "Yellow"
    Invoke-WebRequest -Uri $url -OutFile $outPath -UseBasicParsing -MaximumRedirection 5 -TimeoutSec 300
    $bytes = [System.IO.File]::ReadAllBytes($outPath)
    if ($bytes.Length -lt 1000000 -or $bytes[0] -ne 0x4D -or $bytes[1] -ne 0x5A) {
        Remove-Item -LiteralPath $outPath -Force -ErrorAction SilentlyContinue
        throw "Invalid executable downloaded from $url"
    }
    $sig = Get-AuthenticodeSignature -LiteralPath $outPath
    if ($sig.Status -ne "Valid" -or ($sig.SignerCertificate.Subject -notmatch $publisherMatch)) {
        Remove-Item -LiteralPath $outPath -Force -ErrorAction SilentlyContinue
        throw "Signature verification failed ($($sig.Status)) for $url"
    }
    Write-Step "Verified signature: $($sig.SignerCertificate.Subject)" "Green"
}

$exitCode = 0
try {
    Write-Step "=== Roblox Video Studio Bootstrap (log: setup_log.txt) ===" "Green"
    Write-Step "Folder: $AppDir"
    $realPy = Find-RealPython
    Write-Step "Detected Python: $(if ($realPy) { $realPy } else { 'MISSING' })"
    if ($CheckOnly) {
        Write-Step "CheckOnly mode finished cleanly." "Green"
        exit 0
    }

    $TmpDir = Join-Path $AppDir "_tmp"
    $CacheDir = Join-Path $AppDir "_pip_cache"
    New-Item -ItemType Directory -Path $TmpDir, $CacheDir -Force | Out-Null
    $env:TMP = $TmpDir
    $env:TEMP = $TmpDir
    $env:PIP_CACHE_DIR = $CacheDir

    if (-not $realPy) {
        Write-Step "Python 3.12 not found - installing official Python 3.12.9 (no admin needed)..." "Yellow"
        $pyExe = Join-Path $TmpDir "python-3.12.9-amd64.exe"
        Download-VerifiedExe "https://www.python.org/ftp/python/3.12.9/python-3.12.9-amd64.exe" $pyExe "Python Software Foundation"
        $proc = Start-Process -FilePath $pyExe -ArgumentList "/quiet","InstallAllUsers=0","PrependPath=1","Include_test=0","Include_pip=1","Include_tcltk=1" -Wait -PassThru
        if ($proc.ExitCode -ne 0) { throw "Python installer exited with code $($proc.ExitCode)" }
        $realPy = Find-RealPython
        if (-not $realPy) {
            $fb = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
            if (Test-Path -LiteralPath $fb) { $realPy = $fb }
        }
        if (-not $realPy) { throw "Python 3.12 installed but python.exe not found!" }
        Write-Step "Python ready: $realPy" "Green"
    }

    $VenvDir = Join-Path $AppDir ".venv"
    $VenvPy = Join-Path $VenvDir "Scripts\python.exe"
    $VenvPyw = Join-Path $VenvDir "Scripts\pythonw.exe"
    if (-not (Test-Path -LiteralPath $VenvPy)) {
        Write-Step "Creating virtual environment (.venv)..." "Cyan"
        & $realPy -m venv $VenvDir
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $VenvPy)) {
            throw "Failed to create .venv"
        }
    }

    Write-Step "Upgrading pip..." "Cyan"
    & $VenvPy -m pip install --upgrade pip --no-warn-script-location
    Write-Step "Installing recorder packages (opencv, customtkinter, pillow, numpy, ffmpeg, mss)..." "Cyan"
    & $VenvPy -m pip install opencv-python customtkinter pillow numpy imageio-ffmpeg mss --no-warn-script-location
    if ($LASTEXITCODE -ne 0) { throw "Failed to install recorder packages!" }

    Write-Step "Verifying imports..." "Cyan"
    & $VenvPy -c "import cv2, customtkinter, PIL, numpy, imageio_ffmpeg, mss; print('REC_IMPORTS_OK')"
    if ($LASTEXITCODE -ne 0) { throw "Import check failed!" }

    Remove-Item -LiteralPath $CacheDir, $TmpDir -Recurse -Force -ErrorAction SilentlyContinue
    Write-Step "=== SETUP COMPLETE! Launching Roblox Video Studio... ===" "Green"
    if (Test-Path -LiteralPath $VenvPyw) {
        Start-Process -FilePath $VenvPyw -ArgumentList "recorder_app.py" -WorkingDirectory $AppDir
    } else {
        Start-Process -FilePath $VenvPy -ArgumentList "recorder_app.py" -WorkingDirectory $AppDir
    }
    Start-Sleep -Seconds 2
}
catch {
    $exitCode = 1
    Write-Host ""
    Write-Host "[ERROR] $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "Full log saved to: $LogPath" -ForegroundColor Yellow
}
finally {
    try { Stop-Transcript | Out-Null } catch {}
}
if ($exitCode -ne 0) {
    Read-Host "Press Enter to close"
}
exit $exitCode
