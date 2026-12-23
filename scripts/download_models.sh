#!/bin/sh
# Download the OCR model weights once, with resumable curl (Linux and the Docker image).
# The Windows version is scripts/download_models.ps1. Run from the repository root.
set -eu

get() {  # url file: retry a dropped download where it stopped
    i=0
    until curl -L -C - --connect-timeout 30 --speed-limit 1000 --speed-time 60 -sS -o "$2" "$1"; do
        i=$((i + 1))
        [ "$i" -ge 20 ] && { echo "Download failed: $1" >&2; exit 1; }
        sleep 10
    done
}

easy="$HOME/.EasyOCR/model"
mkdir -p "$easy" /tmp/easyocr_dl
gh="https://github.com/JaidedAI/EasyOCR/releases/download"
[ -f "$easy/craft_mlt_25k.pth" ] || { get "$gh/pre-v1.1.6/craft_mlt_25k.zip" /tmp/easyocr_dl/craft.zip; unzip -o -q /tmp/easyocr_dl/craft.zip -d "$easy"; }
[ -f "$easy/english_g2.pth" ] || { get "$gh/v1.3/english_g2.zip" /tmp/easyocr_dl/english_g2.zip; unzip -o -q /tmp/easyocr_dl/english_g2.zip -d "$easy"; }
rm -rf /tmp/easyocr_dl

trocr="models/trocr-base-handwritten"
mkdir -p "$trocr"
hf="https://huggingface.co/microsoft/trocr-base-handwritten/resolve/main"
for f in config.json generation_config.json preprocessor_config.json tokenizer_config.json vocab.json merges.txt \
         special_tokens_map.json model.safetensors; do
    get "$hf/$f" "$trocr/$f"
done
# A download can stop early and still look complete: check the weights against the published hash
echo "25a40cddc7e6120140a3d5b9e3dd3878a92ada7b4f312953ab22edc19c2a5acc  $trocr/model.safetensors" | sha256sum -c - >/dev/null     || { echo "TrOCR weights are incomplete or damaged: delete $trocr/model.safetensors and run again." >&2; exit 1; }
echo "Models ready."
