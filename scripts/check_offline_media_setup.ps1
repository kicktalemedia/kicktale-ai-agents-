param(
    [switch]$SmokeTest
)

$ErrorActionPreference = "Stop"

function Require-Command([string]$Name) {
    $command = Get-Command $Name -ErrorAction SilentlyContinue
    if (-not $command) {
        throw "Required command '$Name' was not found on PATH. Install it and open a new PowerShell window."
    }
    return $command.Source
}

Write-Host "Checking offline KICKTALE media tools..." -ForegroundColor Cyan

$ffmpeg = Require-Command "ffmpeg"
$ffprobe = Require-Command "ffprobe"

$ffmpegVersion = & $ffmpeg -version 2>&1 | Select-Object -First 1
$ffprobeVersion = & $ffprobe -version 2>&1 | Select-Object -First 1
Write-Host "FFmpeg:  $ffmpegVersion"
Write-Host "FFprobe: $ffprobeVersion"

$piperName = if ($env:PIPER_EXECUTABLE) { $env:PIPER_EXECUTABLE } else { "piper" }
if ([System.IO.Path]::IsPathRooted($piperName)) {
    if (-not (Test-Path -LiteralPath $piperName -PathType Leaf)) {
        throw "Piper executable does not exist: $piperName"
    }
    $piper = (Resolve-Path -LiteralPath $piperName).Path
} else {
    $piper = Require-Command $piperName
}

if (-not $env:PIPER_MODEL_PATH) {
    throw "Set PIPER_MODEL_PATH to the full path of your Piper .onnx voice model."
}
$model = (Resolve-Path -LiteralPath $env:PIPER_MODEL_PATH -ErrorAction Stop).Path
if (-not (Test-Path -LiteralPath $model -PathType Leaf)) {
    throw "Piper model file does not exist: $model"
}
$config = "$model.json"
if (-not (Test-Path -LiteralPath $config -PathType Leaf)) {
    throw "Matching Piper config file is missing: $config"
}

Write-Host "Piper:   $piper"
Write-Host "Model:   $model"
Write-Host "Config:  $config"

$help = & $piper --help 2>&1 | Out-String
foreach ($flag in @("--model", "--output_file", "--length_scale")) {
    if ($help -notmatch [regex]::Escape($flag)) {
        throw "This Piper CLI does not advertise '$flag'. The current KICKTALE adapter expects this flag; use a compatible CLI or update the adapter."
    }
}
Write-Host "Piper CLI flags match the current KICKTALE adapter."

if ($SmokeTest) {
    $env:VOICE_PROVIDER = "piper"
    $tempWav = Join-Path ([System.IO.Path]::GetTempPath()) ("kicktale-piper-check-" + [guid]::NewGuid().ToString("N") + ".wav")
    try {
        $testText = "This is a local KICKTALE narration test. No cloud service is being used."
        $testText | & $piper --model $model --output_file $tempWav --length_scale 1.0
        if ($LASTEXITCODE -ne 0) {
            throw "Piper returned exit code $LASTEXITCODE during the smoke test."
        }
        if (-not (Test-Path -LiteralPath $tempWav -PathType Leaf) -or (Get-Item -LiteralPath $tempWav).Length -le 44) {
            throw "Piper did not create a valid non-empty WAV file."
        }
        $duration = & $ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 $tempWav
        $durationSeconds = 0.0
        if ($LASTEXITCODE -ne 0 -or -not [double]::TryParse(($duration | Out-String).Trim(), [ref]$durationSeconds) -or $durationSeconds -le 0) {
            throw "FFprobe could not read a positive duration from the generated test WAV."
        }
        Write-Host "Piper smoke test passed. WAV duration: $($duration.Trim()) seconds." -ForegroundColor Green
    }
    finally {
        if (Test-Path -LiteralPath $tempWav) {
            Remove-Item -LiteralPath $tempWav -Force
        }
    }
}

Write-Host "Offline media setup checks passed." -ForegroundColor Green
if (-not $SmokeTest) {
    Write-Host "Run again with -SmokeTest to synthesize and inspect a temporary WAV."
}
