#!/bin/bash
set -e
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

echo "======================================================"
echo "  DANG NHAP SHOPEE SELLER CENTER (LUU PHIEN CHROME)"
echo "======================================================"

if [ ! -d ".venv" ]; then
  echo "[LOI] Chua cai moi truong. Vui long chay 00_cai_dat_macos.command truoc."
  read -p "Nhan Enter de dong..."
  exit 1
fi

.venv/bin/python -m app.downloader --login-only
echo ""
echo "Da luu phien dang nhap! Tu gio ban chi can mo start_care_ads.command."
read -p "Nhan Enter de dong..."
