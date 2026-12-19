#!/bin/bash
set -e
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

echo "======================================================"
echo "  CAI DAT MOI TRUONG MACOS - GENEROS CARE ADS"
echo "======================================================"

if ! command -v python3 >/dev/null 2>&1; then
  echo "[LOI] May Mac chua cai Python 3."
  echo "Vui long cai Python 3 tai: https://www.python.org/downloads/macos/"
  echo "Hoac chay: brew install python"
  read -p "Nhan Enter de dong..."
  exit 1
fi

echo "-> Tao moi truong ao .venv..."
python3 -m venv .venv
echo "-> Cai dat thu vien (fastapi, uvicorn, openpyxl, playwright)..."
.venv/bin/pip install --upgrade pip >/dev/null
.venv/bin/pip install -r requirements.txt

mkdir -p "$HOME/Documents/shopee-data"
echo ""
echo "======================================================"
echo "  CAI DAT HOAN TAT!"
echo "  Buoc tiep theo: Mo file 01_dang_nhap_shopee.command"
echo "  (chi can dang nhap generos.vn 1 lan duy nhat)."
echo "======================================================"
read -p "Nhan Enter de dong..."
