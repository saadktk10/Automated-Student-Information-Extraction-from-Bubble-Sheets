# Download the OCR model weights once, with resumable curl (works on unstable connections).
# EasyOCR: ~90 MB into %USERPROFILE%\.EasyOCR\model\. TrOCR: ~1.3 GB into models\trocr-base-handwritten\.
# Run from the repository root:  powershell -ExecutionPolicy Bypass -File scripts\download_models.ps1

$ErrorActionPreference = "Stop"

function Get-Resumable($Url, $OutFile) {
    for ($i = 1; $i -le 40; $i++) {
        curl.exe -L -C - --connect-timeout 30 --speed-limit 1000 --speed-time 60 -sS -o $OutFile $Url
        if ($LASTEXITCODE -eq 0) { return }
        Write-Host "retry $i for $OutFile"
        Start-Sleep 10
    }
    throw "Download failed: $Url"
}

$easy = Join-Path $env:USERPROFILE ".EasyOCR\model"
New-Item -ItemType Directory -Force $easy | Out-Null
$tmp = Join-Path $env:TEMP "easyocr_dl"
New-Item -ItemType Directory -Force $tmp | Out-Null
$gh = "https://github.com/JaidedAI/EasyOCR/releases/download"
if (-not (Test-Path "$easy\craft_mlt_25k.pth")) {
    Get-Resumable "$gh/pre-v1.1.6/craft_mlt_25k.zip" "$tmp\craft.zip"
    Expand-Archive "$tmp\craft.zip" -DestinationPath $easy -Force
}
if (-not (Test-Path "$easy\english_g2.pth")) {
    Get-Resumable "$gh/v1.3/english_g2.zip" "$tmp\english_g2.zip"
    Expand-Archive "$tmp\english_g2.zip" -DestinationPath $easy -Force
}

$trocr = "models\trocr-base-handwritten"
New-Item -ItemType Directory -Force $trocr | Out-Null
$hf = "https://huggingface.co/microsoft/trocr-base-handwritten/resolve/main"
foreach ($f in "config.json", "generation_config.json", "preprocessor_config.json", "tokenizer_config.json",
               "vocab.json", "merges.txt", "special_tokens_map.json", "model.safetensors") {
    Get-Resumable "$hf/$f" "$trocr\$f"
}
# A download can stop early and still look complete: check the weights against the published hash
$expected = "25a40cddc7e6120140a3d5b9e3dd3878a92ada7b4f312953ab22edc19c2a5acc"
$actual = (Get-FileHash "$trocr\model.safetensors" -Algorithm SHA256).Hash.ToLower()
if ($actual -ne $expected) {
    throw "TrOCR weights are incomplete or damaged: delete $trocr\model.safetensors and run make models again."
}
Write-Host "Models ready."
