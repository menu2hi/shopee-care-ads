from __future__ import annotations

from datetime import datetime
from pathlib import Path
import openpyxl
import openpyxl.worksheet.views

STOCK_DIR = Path(r"D:\hx\download excel từ shopee\tồn kho hoàn hủy")

# Shopee-exported xlsx sometimes has invalid activePane in sheetViews XML
_orig_pane_init = openpyxl.worksheet.views.Pane.__init__
_orig_selection_init = openpyxl.worksheet.views.Selection.__init__


def _patched_pane_init(self, *args, **kwargs):
    if "activePane" in kwargs and kwargs["activePane"] not in {"bottomLeft", "topRight", "bottomRight", "topLeft"}:
        kwargs["activePane"] = "topLeft"
    _orig_pane_init(self, *args, **kwargs)


def _patched_selection_init(self, *args, **kwargs):
    if "activePane" in kwargs and kwargs["activePane"] not in {"bottomLeft", "topRight", "bottomRight", "topLeft", None}:
        kwargs["activePane"] = None
    _orig_selection_init(self, *args, **kwargs)


openpyxl.worksheet.views.Pane.__init__ = _patched_pane_init
openpyxl.worksheet.views.Selection.__init__ = _patched_selection_init


def _normalize_barcode(val) -> str:
    if val is None:
        return ""
    if isinstance(val, int):
        return str(val).strip()
    if isinstance(val, float):
        if val.is_integer():
            return str(int(val)).strip()
        return str(val).strip()
    s = str(val).strip()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s


def _find_latest_file(folder: Path, patterns: list[str]) -> Path | None:
    candidates: list[Path] = []
    for pat in patterns:
        candidates.extend(p for p in folder.glob(pat) if p.is_file() and not p.name.startswith("~$"))
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def _load_internal_stock(path: Path) -> tuple[dict[str, int], int]:
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    ws = wb.active
    stock_map: dict[str, int] = {}
    clamped_to_zero = 0

    for row in ws.iter_rows(min_row=4, values_only=True):
        if len(row) <= 29:
            continue
        raw_barcode = row[10]  # Col K
        raw_stock = row[29]    # Col AD

        first_cells = " ".join(str(c) for c in row[:10] if c is not None).lower()
        if "total" in first_cells:
            continue

        barcode = _normalize_barcode(raw_barcode)
        if not barcode or not barcode.isdigit():
            continue

        try:
            qty = int(round(float(raw_stock))) if raw_stock is not None else 0
        except (ValueError, TypeError):
            qty = 0

        qty = max(0, qty // 3)
        if qty == 0:
            clamped_to_zero += 1

        stock_map[barcode] = qty

    wb.close()
    return stock_map, clamped_to_zero


def run_stock_update() -> dict:
    if not STOCK_DIR.exists():
        raise FileNotFoundError(f"Không tìm thấy thư mục: {STOCK_DIR}")

    tk_path = _find_latest_file(STOCK_DIR, ["tk*.xlsx", "ton_kho*.xlsx"])
    if not tk_path:
        raise FileNotFoundError(f"Không tìm thấy file tồn kho nội bộ (tk*.xlsx) trong {STOCK_DIR}")

    shopee_path = _find_latest_file(STOCK_DIR, ["mass_update_sales_info*.xlsx"])
    if not shopee_path:
        raise FileNotFoundError(f"Không tìm thấy file mẫu Shopee (mass_update_sales_info*.xlsx) trong {STOCK_DIR}")

    stock_map, clamped_to_zero = _load_internal_stock(tk_path)

    wb = openpyxl.load_workbook(shopee_path)
    ws = wb["Sheet1"] if "Sheet1" in wb.sheetnames else wb.active

    total_data_rows = 0
    updated_rows = 0
    unchanged_same_qty = 0
    blank_sku_rows = 0
    unmatched_sku_rows = 0

    for r in range(7, ws.max_row + 1):
        sku_cell = ws.cell(row=r, column=6)    # Col F: et_title_variation_sku
        stock_cell = ws.cell(row=r, column=9)  # Col I: et_title_variation_stock

        if sku_cell.value is None and stock_cell.value is None and ws.cell(row=r, column=1).value is None:
            continue

        total_data_rows += 1
        sku = _normalize_barcode(sku_cell.value)
        if not sku:
            blank_sku_rows += 1
            continue

        if sku in stock_map:
            new_qty = stock_map[sku]
            old_qty = stock_cell.value
            try:
                old_qty_int = int(old_qty) if old_qty is not None else None
            except (ValueError, TypeError):
                old_qty_int = old_qty

            if old_qty_int != new_qty:
                stock_cell.value = new_qty
                updated_rows += 1
            else:
                unchanged_same_qty += 1
        else:
            unmatched_sku_rows += 1

    tag = datetime.now().strftime("%d%m")
    out_path = STOCK_DIR / f"shopee_stock_updated_{tag}.xlsx"
    wb.save(out_path)
    wb.close()

    return {
        "ok": True,
        "tk_file": tk_path.name,
        "shopee_file": shopee_path.name,
        "out_file": out_path.name,
        "out_path": str(out_path),
        "internal_barcodes": len(stock_map),
        "clamped_to_zero": clamped_to_zero,
        "shopee_total_rows": total_data_rows,
        "updated_rows": updated_rows,
        "unchanged_same_qty": unchanged_same_qty,
        "blank_sku_rows": blank_sku_rows,
        "unmatched_sku_rows": unmatched_sku_rows,
    }
