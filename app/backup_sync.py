"""Portable zip packaging & Google Drive synchronization (includes care_state.json + live inventory)."""

from __future__ import annotations

import datetime as dt
import glob
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Any

from app.paths import get_download_root

GMT7 = dt.timezone(dt.timedelta(hours=7))
EXCLUDE_DIRS = {".venv", ".chrome-profile", ".tmp_downloads", "__pycache__", ".git", ".pytest_cache"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".log"}


def _load_cfg(root_dir: Path) -> dict[str, Any]:
    return json.loads((root_dir / "config.json").read_text(encoding="utf-8"))


def _find_gdrive_cli() -> str | None:
    found = shutil.which("gdrive")
    if found:
        return found
    # Check Antigravity plugin temp CLI dirs on Windows if spawned outside shell PATH
    tmp = os.environ.get("TEMP") or os.environ.get("TMP") or ""
    if tmp:
        matches = sorted(glob.glob(os.path.join(tmp, "agy-plugin-cli-*", "gdrive.cmd")), reverse=True)
        if matches:
            return matches[0]
    return None


def build_portable_zip(root_dir: Path) -> dict[str, Any]:
    """Package shopee-care-ads (including data/care_state.json & latest snapshots) into portable zip."""
    cfg = _load_cfg(root_dir)
    dl_root = get_download_root(root_dir, cfg)
    out_scratch = root_dir.parent / "shopee-care-ads-portable.zip"
    out_dl = dl_root / "shopee-care-ads-portable.zip"

    file_count = 0
    with zipfile.ZipFile(out_scratch, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for walk_root, dirs, files in os.walk(root_dir):
            dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
            for fname in sorted(files):
                fpath = Path(walk_root) / fname
                if fpath.suffix.lower() in EXCLUDE_SUFFIXES:
                    continue
                rel = fpath.relative_to(root_dir)
                arcname = f"shopee-care-ads/{rel.as_posix()}"
                zi = zipfile.ZipInfo(arcname)
                zi.date_time = zipfile.ZipInfo.from_file(fpath, arcname).date_time
                zi.compress_type = zipfile.ZIP_DEFLATED
                if fpath.suffix.lower() in (".command", ".sh"):
                    zi.external_attr = 0o100755 << 16
                else:
                    zi.external_attr = 0o100644 << 16
                zf.writestr(zi, fpath.read_bytes())
                file_count += 1

    copied_dl = False
    try:
        out_dl.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(out_scratch, out_dl)
        copied_dl = True
        state_src = root_dir / "data" / "care_state.json"
        if state_src.exists():
            shutil.copy2(state_src, out_dl.parent / "care_state_backup.json")
    except Exception:
        pass

    return {
        "zip_path": str(out_scratch),
        "dl_zip_path": str(out_dl) if copied_dl else "",
        "file_count": file_count,
        "size_kb": round(out_scratch.stat().st_size / 1024.0, 1),
        "includes_care_state": (root_dir / "data" / "care_state.json").exists(),
    }


def sync_portable_zip_to_drive(root_dir: Path) -> dict[str, Any]:
    """Repackage portable zip (with care_state.json) and update in-place on Google Drive if CLI is available."""
    cfg = _load_cfg(root_dir)
    file_id = cfg.get("gdrive_zip_file_id", "1CVrYbt8idagJwx8tzlF4piPewpMo597k")
    folder_id = cfg.get("gdrive_folder_id", "1IAM0wJOraiT2vGQ59sUkzUgy2VwC1YuO")
    folder_url = f"https://drive.google.com/drive/u/0/folders/{folder_id}"
    drive_file_url = f"https://drive.google.com/file/d/{file_id}/view"

    pkg = build_portable_zip(root_dir)
    now_str = dt.datetime.now(GMT7).strftime("%H:%M %d/%m/%Y")

    gdrive_bin = _find_gdrive_cli()
    if not gdrive_bin:
        return {
            "ok": True,
            "drive_synced": False,
            "synced_at": now_str,
            "drive_url": folder_url,
            "file_url": drive_file_url,
            **pkg,
            "message": (
                f"Đã đóng gói xong bản zip mới ({pkg['size_kb']} KB, kèm đầy đủ care_state.json) tại ổ D, "
                "nhưng không tìm thấy lệnh gdrive CLI trên máy này — bạn có thể kéo file zip lên thư mục Drive hoặc dùng nút Xuất lịch sử (.json)."
            ),
        }

    try:
        proc = subprocess.run(
            [gdrive_bin, "mutate", "update", file_id, pkg["zip_path"]],
            capture_output=True,
            text=True,
            timeout=60,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode == 0:
            return {
                "ok": True,
                "drive_synced": True,
                "synced_at": now_str,
                "drive_url": folder_url,
                "file_url": drive_file_url,
                **pkg,
                "message": f"Đã đóng gói ({pkg['size_kb']} KB, kèm care_state.json + tồn kho) và đồng bộ lên Google Drive lúc {now_str}!",
            }
        err_txt = (proc.stderr or proc.stdout or "Lỗi không rõ").strip()
        return {
            "ok": False,
            "drive_synced": False,
            "synced_at": now_str,
            "drive_url": folder_url,
            "file_url": drive_file_url,
            **pkg,
            "message": f"Đã tạo xong zip cục bộ ({pkg['size_kb']} KB) nhưng Google Drive báo lỗi: {err_txt[:220]}",
        }
    except Exception as exc:
        return {
            "ok": False,
            "drive_synced": False,
            "synced_at": now_str,
            "drive_url": folder_url,
            "file_url": drive_file_url,
            **pkg,
            "message": f"Đã tạo xong zip cục bộ ({pkg['size_kb']} KB) nhưng lỗi khi gọi Drive: {exc}",
        }
