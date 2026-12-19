"""Cross-platform path helpers so shopee-care-ads runs identically on Windows and macOS."""

from __future__ import annotations

import platform
from pathlib import Path
from typing import Any

IS_WINDOWS = platform.system() == "Windows"


def get_download_root(root_dir: Path, cfg: dict[str, Any]) -> Path:
    """Resolve Shopee report root folder cleanly for Windows or macOS/Linux."""
    if IS_WINDOWS:
        raw = cfg.get("download_root") or str(root_dir / "shopee-data")
        return Path(raw)
    raw_mac = cfg.get("download_root_macos") or "~/Documents/shopee-data"
    p = Path(raw_mac).expanduser()
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_chrome_profile_dir(root_dir: Path, cfg: dict[str, Any]) -> Path:
    """Resolve persistent Chrome profile dir (never use Windows C:\\ paths on macOS)."""
    if IS_WINDOWS:
        raw = cfg.get("chrome_profile_dir", ".chrome-profile")
        p = Path(raw)
        return p if p.is_absolute() else (root_dir / p)
    raw_mac = cfg.get("chrome_profile_dir_macos", ".chrome-profile")
    p = Path(raw_mac).expanduser()
    return p if p.is_absolute() else (root_dir / p)


def get_size_mapping_path(root_dir: Path, cfg: dict[str, Any]) -> Path:
    """Prefer workspace size-mapping.md on Windows; fall back to bundled data/size-mapping.md."""
    if IS_WINDOWS:
        win_path = Path(cfg.get("size_mapping_path", r"C:\Users\Admin\.gemini\antigravity\scratch\shopee-chat-cskh\size-mapping.md"))
        if win_path.exists():
            return win_path
    bundled = root_dir / "data" / "size-mapping.md"
    return bundled


def get_size_image_dir(cfg: dict[str, Any]) -> str:
    if IS_WINDOWS:
        return cfg.get("size_image_dir", r"D:\hx\bảng size gửi khách")
    return cfg.get("size_image_dir_macos", "~/Documents/shopee-data/bảng size gửi khách")


def get_chrome_launch_kwargs(profile_dir: Path, accept_downloads: bool = False, downloads_path: Path | None = None) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "user_data_dir": str(profile_dir),
        "channel": "chrome",
        "headless": False,
        "args": ["--start-maximized", "--disable-blink-features=AutomationControlled"]
        if IS_WINDOWS
        else ["--disable-blink-features=AutomationControlled"],
    }
    if IS_WINDOWS:
        kwargs["no_viewport"] = True
    else:
        kwargs["viewport"] = {"width": 1440, "height": 900}
    if accept_downloads:
        kwargs["accept_downloads"] = True
    if downloads_path is not None:
        kwargs["downloads_path"] = str(downloads_path)
    return kwargs
