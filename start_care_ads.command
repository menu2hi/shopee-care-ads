#!/bin/bash
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

echo "======================================================"
echo "  GENEROS - SHOPEE CARE ADS WORKBENCH (READ-ONLY)"
echo "  http://127.0.0.1:8787"
echo "======================================================"

if [ ! -d ".venv" ]; then
  echo "[LOI] Chua cai moi truong. Vui long chay 00_cai_dat_macos.command truoc."
  read -p "Nhan Enter de dong..."
  exit 1
fi

(sleep 2 && open "http://127.0.0.1:8787") &
.venv/bin/python -m uvicorn app.server:app --host 127.0.0.1 --port 8787
