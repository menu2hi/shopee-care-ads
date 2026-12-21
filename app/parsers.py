"""Parsers for Shopee PTBH (.xlsx), Shopee Ads Overview (.csv), and Individual Campaign (.csv)."""

from __future__ import annotations

import csv
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any
import openpyxl


def parse_vn_excel_num(val: Any) -> float:
    """Parse Vietnamese-formatted Excel numbers like '1.727.000', '431.750,00', '4,41%'."""
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s or s in ("-", "--", "N/A"):
        return 0.0
    s = s.rstrip("%").strip()
    s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def parse_csv_num(val: Any) -> float:
    """Parse Shopee Ads CSV numbers like '3250000', '58742.50', '3.39%'."""
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip()
    if not s or s in ("-", "--", "N/A"):
        return 0.0
    s = s.rstrip("%").strip().replace(",", "")
    try:
        return float(s)
    except ValueError:
        return 0.0


def parse_vn_currency(val: str) -> float:
    """Parse UI currency like '₫1.500', '₫8.100', '₫100.000', '8,57%'."""
    if not val:
        return 0.0
    s = str(val).strip().split()[0]
    s = s.replace("₫", "").replace("%", "").strip()
    if not s or s in ("-", "--"):
        return 0.0
    s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def extract_sku_hint(name: str) -> str:
    """Extract Generos SKU like 010126421MF, LD020123341MF, MF060125001, 26370MF, 26375."""
    matches = re.findall(r"\b(?:MF\d{6,}|(?:LD)?\d{6,}MF(?:CL)?|\d{5}MF|\d{5})\b", name.upper())
    return matches[0] if matches else ""


def parse_orders_returns_xlsx(path: Path) -> dict[str, Any]:
    """Parse Shopee Order.all.*.xlsx to audit cancellations and returns per SKU."""
    wb = openpyxl.load_workbook(path, read_only=False, data_only=True)
    ws = wb[wb.sheetnames[0]]
    headers = [str(ws.cell(1, c).value or "").strip() for c in range(1, ws.max_column + 1)]
    col_idx = {h: i for i, h in enumerate(headers)}

    def _get(row: tuple[Any, ...], name: str) -> Any:
        i = col_idx.get(name, -1)
        return row[i] if 0 <= i < len(row) else None

    total_orders = 0
    cancelled_orders = 0
    returned_orders = 0
    total_value = 0.0
    cancelled_value = 0.0
    by_sku: dict[str, dict[str, Any]] = {}
    cancel_reasons: dict[str, int] = {}
    seen_orders: set[str] = set()
    by_buyer: dict[str, dict[str, Any]] = {}

    for r in ws.iter_rows(min_row=2, values_only=True):
        oid = str(_get(r, "Mã đơn hàng") or "").strip()
        if not oid:
            continue
        status = str(_get(r, "Trạng Thái Đơn Hàng") or "").strip()
        reason = str(_get(r, "Lý do hủy") or "").strip()
        ret_status = str(_get(r, "Trạng thái Trả hàng/Hoàn tiền") or "").strip()
        sku_prod = str(_get(r, "SKU sản phẩm") or "").strip()
        pname = str(_get(r, "Tên sản phẩm") or "").strip()
        sku_var = str(_get(r, "Tên phân loại hàng") or _get(r, "SKU phân loại hàng") or "").strip()
        buyer_name = str(_get(r, "Người Mua") or "").strip()
        qty = parse_csv_num(_get(r, "Số lượng")) or 1.0
        ret_qty = parse_csv_num(_get(r, "Số lượng sản phẩm được hoàn trả"))
        val = parse_csv_num(_get(r, "Tổng giá trị đơn hàng (VND)"))

        is_cancel = status.lower() == "đã hủy" or status.lower().startswith("đã hủy")
        is_return = bool(ret_status and ret_status not in ("-", "Không có")) or ret_qty > 0
        sku_key = sku_prod or extract_sku_hint(pname) or pname[:35]

        if oid not in seen_orders:
            seen_orders.add(oid)
            total_orders += 1
            total_value += val
            if is_cancel:
                cancelled_orders += 1
                cancelled_value += val
                if reason:
                    cancel_reasons[reason] = cancel_reasons.get(reason, 0) + 1
            if is_return:
                returned_orders += 1
            if buyer_name and not is_cancel:
                b_low = buyer_name.lower()
                be = by_buyer.setdefault(b_low, {
                    "buyer": buyer_name,
                    "valid_order_ids": [],
                    "spent": 0.0,
                    "skus": [],
                })
                be["valid_order_ids"].append(oid)
                be["spent"] += val

        if buyer_name and not is_cancel and sku_key:
            b_low = buyer_name.lower()
            if b_low in by_buyer and sku_key not in by_buyer[b_low]["skus"]:
                by_buyer[b_low]["skus"].append(sku_key)

        entry = by_sku.setdefault(sku_key, {
            "sku": sku_key,
            "product_name": pname,
            "total_lines": 0,
            "cancel_lines": 0,
            "return_lines": 0,
            "qty_total": 0.0,
            "qty_returned": 0.0,
            "bad_variants": {},
        })
        entry["total_lines"] += 1
        entry["qty_total"] += qty
        if is_cancel:
            entry["cancel_lines"] += 1
            if sku_var:
                entry["bad_variants"][sku_var] = entry["bad_variants"].get(sku_var, 0) + 1
        if is_return:
            entry["return_lines"] += 1
            entry["qty_returned"] += ret_qty or qty
            if sku_var:
                entry["bad_variants"][sku_var] = entry["bad_variants"].get(sku_var, 0) + 1

    wb.close()

    sku_list = []
    for e in by_sku.values():
        bad = e["cancel_lines"] + e["return_lines"]
        rate = (bad / e["total_lines"] * 100.0) if e["total_lines"] else 0.0
        top_vars = sorted(e["bad_variants"].items(), key=lambda x: -x[1])[:3]
        sku_list.append({
            "sku": e["sku"],
            "product_name": e["product_name"],
            "total_lines": e["total_lines"],
            "cancel_lines": e["cancel_lines"],
            "return_lines": e["return_lines"],
            "bad_rate_pct": round(rate, 1),
            "top_bad_variants": [f"{v} ({c})" for v, c in top_vars],
        })

    sku_list.sort(key=lambda x: (x["cancel_lines"] + x["return_lines"], x["bad_rate_pct"]), reverse=True)

    # Repeat buyer KPI metrics from Order.all
    unique_buyers = len(by_buyer)
    repeat_buyer_list = [v for v in by_buyer.values() if len(v["valid_order_ids"]) >= 2]
    repeat_buyers_cnt = len(repeat_buyer_list)
    repeat_revenue = sum(v["spent"] for v in repeat_buyer_list)
    repeat_sku_counts: dict[str, int] = {}
    for v in repeat_buyer_list:
        for sk in v["skus"]:
            repeat_sku_counts[sk] = repeat_sku_counts.get(sk, 0) + 1
    top_repeat_skus = [
        {"sku": k, "repeat_buyers": cnt}
        for k, cnt in sorted(repeat_sku_counts.items(), key=lambda x: -x[1])[:5]
    ]
    buyer_history = {
        b_low: {
            "valid_order_ids": v["valid_order_ids"],
            "valid_orders": len(v["valid_order_ids"]),
            "spent": v["spent"],
            "skus": v["skus"][:5],
        }
        for b_low, v in by_buyer.items()
    }

    return {
        "file": path.name,
        "total_orders": total_orders,
        "cancelled_orders": cancelled_orders,
        "returned_orders": returned_orders,
        "cancel_rate_pct": round((cancelled_orders / total_orders * 100.0) if total_orders else 0.0, 1),
        "return_rate_pct": round((returned_orders / total_orders * 100.0) if total_orders else 0.0, 1),
        "total_value": total_value,
        "cancelled_value": cancelled_value,
        "top_reasons": [{"reason": k, "count": v} for k, v in sorted(cancel_reasons.items(), key=lambda x: -x[1])[:5]],
        "repeat_metrics": {
            "unique_buyers": unique_buyers,
            "repeat_buyers": repeat_buyers_cnt,
            "repeat_rate_pct": round((repeat_buyers_cnt / unique_buyers * 100.0) if unique_buyers else 0.0, 1),
            "repeat_revenue": repeat_revenue,
            "top_repeat_skus": top_repeat_skus,
        },
        "buyer_history": buyer_history,
        "skus": sku_list,
    }


def _find_sheet(wb: openpyxl.Workbook, prefixes: list[str]) -> str | None:
    for prefix in prefixes:
        if prefix in wb.sheetnames:
            return prefix
        for name in wb.sheetnames:
            if name.lower().startswith(prefix.lower()):
                return name
    return None


def parse_ptbh_xlsx(path: Path) -> dict[str, Any]:
    """Parse Shopee datacenter/overview export (.xlsx) into structured metrics."""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    result: dict[str, Any] = {
        "file": str(path),
        "date_range": "",
        "summary": {},
        "traffic_channels": {},
        "products_confirmed": [],
        "products_placed": [],
        "hourly_confirmed": [],
    }

    sheet_map = {
        "placed": _find_sheet(wb, ["Đơn hàng đã đặt"]),
        "confirmed": _find_sheet(wb, ["Đơn đã xác nhận"]),
        "paid": _find_sheet(wb, ["Đơn Đã Thanh Toán"]),
        "traffic_confirmed": _find_sheet(wb, ["Nguồn lưu lượng truy cập (đ"]),
        "products_confirmed": _find_sheet(wb, ["Theo sản phẩm (đơn đã xác"]),
        "products_placed": _find_sheet(wb, ["Theo sản phẩm (đơn đã đặt)"]),
    }

    for key, sname in [("placed", sheet_map["placed"]), ("confirmed", sheet_map["confirmed"]), ("paid", sheet_map["paid"])]:
        if not sname:
            continue
        ws = wb[sname]
        rows = list(ws.iter_rows(values_only=True))
        if len(rows) >= 2 and rows[1]:
            headers = [str(h or "").strip() for h in rows[0]]
            row_dict = dict(zip(headers, rows[1]))
            if not result["date_range"] and row_dict.get("Ngày"):
                result["date_range"] = str(row_dict.get("Ngày"))
            result["summary"][key] = {
                "revenue": parse_vn_excel_num(row_dict.get("Tổng doanh số (VND)")),
                "revenue_no_subsidy": parse_vn_excel_num(row_dict.get("Doanh số không bao gồm trợ giá bởi Shopee")),
                "orders": parse_vn_excel_num(row_dict.get("Tổng số đơn hàng")),
                "aov": parse_vn_excel_num(row_dict.get("Doanh số trên mỗi đơn hàng")),
                "product_clicks": parse_vn_excel_num(row_dict.get("Lượt nhấp vào sản phẩm")),
                "visitors": parse_vn_excel_num(row_dict.get("Số lượt truy cập")),
                "cr_pct": parse_vn_excel_num(row_dict.get("Tỷ lệ chuyển đổi đơn hàng")),
                "cancelled_orders": parse_vn_excel_num(row_dict.get("Đơn đã hủy")),
                "cancelled_revenue": parse_vn_excel_num(row_dict.get("Doanh số đơn hủy")),
                "returned_orders": parse_vn_excel_num(row_dict.get("Đơn đã hoàn trả / hoàn tiền")),
                "returned_revenue": parse_vn_excel_num(row_dict.get("Doanh số các đơn Trả hàng/Hoàn tiền")),
            }

        if key == "confirmed" and len(rows) > 4:
            h2 = [str(h or "").strip() for h in rows[3]]
            for r in rows[4:]:
                if not r or not r[0]:
                    continue
                rd = dict(zip(h2, r))
                result["hourly_confirmed"].append({
                    "time": str(rd.get("Thời gian") or rd.get("Ngày") or r[0] or ""),
                    "revenue": parse_vn_excel_num(rd.get("Tổng doanh số (VND)")),
                    "orders": parse_vn_excel_num(rd.get("Tổng số đơn hàng")),
                    "clicks": parse_vn_excel_num(rd.get("Lượt nhấp vào sản phẩm")),
                    "visitors": parse_vn_excel_num(rd.get("Số lượt truy cập")),
                    "cr_pct": parse_vn_excel_num(rd.get("Tỷ lệ chuyển đổi đơn hàng")),
                })

    if sheet_map["traffic_confirmed"]:
        ws = wb[sheet_map["traffic_confirmed"]]
        rows = list(ws.iter_rows(values_only=True))
        if len(rows) >= 2 and rows[1]:
            headers = [str(h or "").strip() for h in rows[0]]
            rd = dict(zip(headers, rows[1]))
            result["traffic_channels"] = {
                "total_revenue": parse_vn_excel_num(rd.get("Doanh số (VND)")),
                "product_card_revenue": parse_vn_excel_num(rd.get("Doanh thu từ thẻ sản phẩm")),
                "live_revenue": parse_vn_excel_num(rd.get("Doanh thu từ Livestream của người bán")),
                "video_revenue": parse_vn_excel_num(rd.get("Doanh thu từ Video của người bán")),
                "affiliate_revenue": parse_vn_excel_num(rd.get("Doanh thu từ đối tác liên kết")),
                "shopee_ads_attr_revenue": parse_vn_excel_num(rd.get("Doanh thu từ quảng cáo Shopee")),
            }

    for out_key, sname in [("products_confirmed", sheet_map["products_confirmed"]), ("products_placed", sheet_map["products_placed"])]:
        if not sname:
            continue
        ws = wb[sname]
        rows = list(ws.iter_rows(values_only=True))
        current_channel = "Unknown"
        headers: list[str] = []
        products_by_id: dict[str, dict[str, Any]] = {}
        for r in rows[2:]:
            if not r or all(x is None for x in r):
                continue
            first = str(r[0] or "").strip()
            non_empty = [x for x in r if x is not None]
            if len(non_empty) == 1 and first not in ("Mã sản phẩm",):
                current_channel = first
                headers = []
                continue
            if first == "Mã sản phẩm":
                headers = [str(h or "").strip() for h in r]
                continue
            if headers and first and first.isdigit():
                pid = str(r[0]).strip()
                pname = str(r[1] or "").strip()
                status = str(r[2] or "").strip() if len(r) > 2 else ""
                rev = parse_vn_excel_num(r[4]) if len(r) > 4 else 0.0
                impr = parse_vn_excel_num(r[5]) if len(r) > 5 else 0.0
                clicks = parse_vn_excel_num(r[6]) if len(r) > 6 else 0.0
                orders = parse_vn_excel_num(r[7]) if len(r) > 7 else 0.0
                units = parse_vn_excel_num(r[8]) if len(r) > 8 else 0.0
                buyers = parse_vn_excel_num(r[12]) if len(r) > 12 else 0.0

                entry = products_by_id.setdefault(pid, {
                    "product_id": pid,
                    "product_name": pname,
                    "sku_hint": extract_sku_hint(pname),
                    "status": status,
                    "total_revenue": 0.0,
                    "total_impressions": 0.0,
                    "total_clicks": 0.0,
                    "total_orders": 0.0,
                    "total_units": 0.0,
                    "total_buyers": 0.0,
                    "channels": {},
                })
                entry["total_revenue"] += rev
                entry["total_impressions"] += impr
                entry["total_clicks"] += clicks
                entry["total_orders"] += orders
                entry["total_units"] += units
                entry["total_buyers"] += buyers
                entry["channels"][current_channel] = {
                    "revenue": rev,
                    "impressions": impr,
                    "clicks": clicks,
                    "orders": orders,
                    "units": units,
                    "ctr_pct": (clicks / impr * 100.0) if impr else 0.0,
                    "cr_pct": (orders / clicks * 100.0) if clicks else 0.0,
                }
        for entry in products_by_id.values():
            impr = entry["total_impressions"]
            clicks = entry["total_clicks"]
            orders = entry["total_orders"]
            entry["ctr_pct"] = (clicks / impr * 100.0) if impr else 0.0
            entry["cr_pct"] = (orders / clicks * 100.0) if clicks else 0.0
        result[out_key] = sorted(
            products_by_id.values(),
            key=lambda x: (x["total_revenue"], x["total_clicks"]),
            reverse=True,
        )

    wb.close()
    return result


def parse_ads_overview_csv(path: Path) -> dict[str, Any]:
    """Parse Shopee Ads overview CSV (Cấp độ Từ khóa/Vị trí) with 3-bucket breakdown."""
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        rows = list(csv.reader(f))

    meta: dict[str, str] = {}
    header_idx = -1
    for i, r in enumerate(rows[:20]):
        if len(r) >= 2 and r[0].strip() in ("Tên đăng nhập", "Tên gian hàng", "Mã Người bán", "Thời gian tạo báo cáo", "Khoảng thời gian"):
            meta[r[0].strip()] = r[1].strip()
        if r and r[0].strip() == "Thứ tự":
            header_idx = i
            break

    if header_idx < 0:
        return {"file": str(path), "meta": meta, "rows": [], "campaigns": []}

    headers = [h.strip() for h in rows[header_idx]]
    parsed_rows: list[dict[str, Any]] = []
    campaigns: dict[str, dict[str, Any]] = {}

    for r in rows[header_idx + 1:]:
        if not r or not any(x.strip() for x in r):
            continue
        rd = dict(zip(headers, r))
        camp_name = rd.get("Tên Dịch vụ Hiển thị", rd.get("Chiến dịch / Tên sản phẩm", "")).strip()
        if not camp_name:
            continue
        status = rd.get("Trạng thái", "").strip()
        bid_method = rd.get("Phương thức đấu thầu", "").strip()
        prod_id = rd.get("Mã sản phẩm", "").strip()
        placement = rd.get("Vị trí", "").strip()
        kw = rd.get("Từ khóa / Vị trí", rd.get("Từ khóa", "")).strip()
        kw_type = rd.get("Loại từ khóa", "").strip()

        item = {
            "campaign_name": camp_name,
            "status": status,
            "ad_type": rd.get("Loại Dịch vụ Hiển thị", "").strip(),
            "product_id": "" if prod_id == "-" else prod_id,
            "bid_method": bid_method,
            "placement": placement,
            "keyword_or_placement": kw,
            "keyword_type": kw_type,
            "impressions": parse_csv_num(rd.get("Số lượt xem")),
            "clicks": parse_csv_num(rd.get("Số lượt click")),
            "conversions": parse_csv_num(rd.get("Lượt chuyển đổi")),
            "direct_conversions": parse_csv_num(rd.get("Lượt chuyển đổi trực tiếp")),
            "units_sold": parse_csv_num(rd.get("Sản phẩm đã bán")),
            "revenue": parse_csv_num(rd.get("Doanh số")),
            "direct_revenue": parse_csv_num(rd.get("Doanh số trực tiếp")),
            "cost": parse_csv_num(rd.get("Chi phí")),
            "roas": parse_csv_num(rd.get("ROAS")),
            "acos_pct": parse_csv_num(rd.get("ACOS")),
        }
        parsed_rows.append(item)

        if status and status != "-":
            c = campaigns.setdefault(camp_name, {
                "campaign_name": camp_name,
                "sku_hint": extract_sku_hint(camp_name),
                "status": status,
                "bid_method": bid_method,
                "product_id": item["product_id"],
                "impressions": 0.0,
                "clicks": 0.0,
                "conversions": 0.0,
                "direct_conversions": 0.0,
                "units_sold": 0.0,
                "revenue": 0.0,
                "direct_revenue": 0.0,
                "cost": 0.0,
                "buckets": {
                    "discovery": {"impressions": 0.0, "clicks": 0.0, "conversions": 0.0, "revenue": 0.0, "cost": 0.0},
                    "broad": {"impressions": 0.0, "clicks": 0.0, "conversions": 0.0, "revenue": 0.0, "cost": 0.0},
                    "exact": {"impressions": 0.0, "clicks": 0.0, "conversions": 0.0, "revenue": 0.0, "cost": 0.0},
                },
            })
            c["impressions"] += item["impressions"]
            c["clicks"] += item["clicks"]
            c["conversions"] += item["conversions"]
            c["direct_conversions"] += item["direct_conversions"]
            c["units_sold"] += item["units_sold"]
            c["revenue"] += item["revenue"]
            c["direct_revenue"] += item["direct_revenue"]
            c["cost"] += item["cost"]
            if item["product_id"] and not c["product_id"]:
                c["product_id"] = item["product_id"]

            # Populate 3 buckets for manual keyword campaigns
            bkey = None
            if placement.lower() == "khám phá":
                bkey = "discovery"
            elif "mở rộng" in kw_type.lower():
                bkey = "broad"
            elif "chính xác" in kw_type.lower():
                bkey = "exact"
            if bkey:
                b = c["buckets"][bkey]
                b["impressions"] += item["impressions"]
                b["clicks"] += item["clicks"]
                b["conversions"] += item["conversions"]
                b["revenue"] += item["revenue"]
                b["cost"] += item["cost"]

    for c in campaigns.values():
        c["ctr_pct"] = (c["clicks"] / c["impressions"] * 100.0) if c["impressions"] else 0.0
        c["cr_pct"] = (c["conversions"] / c["clicks"] * 100.0) if c["clicks"] else 0.0
        c["cpc"] = (c["cost"] / c["clicks"]) if c["clicks"] else 0.0
        c["roas"] = (c["revenue"] / c["cost"]) if c["cost"] else 0.0
        c["direct_roas"] = (c["direct_revenue"] / c["cost"]) if c["cost"] else 0.0
        c["acos_pct"] = (c["cost"] / c["revenue"] * 100.0) if c["revenue"] else 0.0
        for b in c["buckets"].values():
            b["roas"] = (b["revenue"] / b["cost"]) if b["cost"] else 0.0
            b["cpc"] = (b["cost"] / b["clicks"]) if b["clicks"] else 0.0
            b["ctr_pct"] = (b["clicks"] / b["impressions"] * 100.0) if b["impressions"] else 0.0
            b["cr_pct"] = (b["conversions"] / b["clicks"] * 100.0) if b["clicks"] else 0.0

    return {
        "file": str(path),
        "meta": meta,
        "rows": parsed_rows,
        "campaigns": sorted(campaigns.values(), key=lambda x: x["cost"], reverse=True),
    }


def parse_campaign_csv(path: Path) -> dict[str, Any]:
    """Parse Manual Product Ads CSV ('Báo cáo Sản phẩm') or Ad Group ROAS CSV ('Ad Group - ...')."""
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        rows = list(csv.reader(f))

    if not rows:
        return {"file": str(path), "kind": "unknown"}

    title = rows[0][0].strip() if rows[0] else ""
    meta: dict[str, str] = {}
    for r in rows[:12]:
        if len(r) >= 2 and r[0].strip():
            k = r[0].strip()
            if k not in ("Tìm kiếm", "Khám phá", "Đối tượng mục tiêu", "Thứ tự"):
                meta[k] = r[1].strip()

    # Case 1: Ad Group ROAS report
    if "Ad Group" in title or "Chiến dịch nhóm" in title:
        header_idx = next((i for i, r in enumerate(rows) if r and r[0].strip() == "Thứ tự"), -1)
        if header_idx < 0:
            return {"file": str(path), "kind": "group_roas", "meta": meta, "summary": {}, "products": []}
        headers = [h.strip() for h in rows[header_idx]]
        summary = {}
        products = []
        for r in rows[header_idx + 1:]:
            if not r or not any(x.strip() for x in r):
                continue
            rd = dict(zip(headers, r))
            name = rd.get("Chiến dịch / Tên sản phẩm", "").strip()
            pid = rd.get("Mã sản phẩm", "").strip()
            status = rd.get("Trạng thái chiến dịch", rd.get("Trạng thái", "")).strip()
            rec = {
                "name": name,
                "sku_hint": extract_sku_hint(name),
                "product_id": "" if pid == "-" else pid,
                "status": status,
                "impressions": parse_csv_num(rd.get("Số lượt xem")),
                "clicks": parse_csv_num(rd.get("Số lượt click")),
                "ctr_pct": parse_csv_num(rd.get("Tỷ Lệ Click")),
                "conversions": parse_csv_num(rd.get("Lượt chuyển đổi")),
                "cr_pct": parse_csv_num(rd.get("Tỷ lệ chuyển đổi")),
                "units_sold": parse_csv_num(rd.get("Sản phẩm đã bán")),
                "revenue": parse_csv_num(rd.get("Doanh số")),
                "direct_revenue": parse_csv_num(rd.get("Doanh số trực tiếp")),
                "cost": parse_csv_num(rd.get("Chi phí")),
                "roas": parse_csv_num(rd.get("ROAS")),
                "acos_pct": parse_csv_num(rd.get("ACOS")),
            }
            rec["cpc"] = (rec["cost"] / rec["clicks"]) if rec["clicks"] else 0.0
            if pid in ("-", "") and not summary:
                summary = rec
            else:
                products.append(rec)
        if not summary and products:
            summary = {
                "name": title.replace("Ad Group - ", "").replace(" Report - Shopee Việt Nam", "").strip(),
                "product_id": "",
                "status": "ongoing",
                "impressions": sum(p["impressions"] for p in products),
                "clicks": sum(p["clicks"] for p in products),
                "conversions": sum(p["conversions"] for p in products),
                "units_sold": sum(p["units_sold"] for p in products),
                "revenue": sum(p["revenue"] for p in products),
                "direct_revenue": sum(p["direct_revenue"] for p in products),
                "cost": sum(p["cost"] for p in products),
            }
            summary["ctr_pct"] = (summary["clicks"] / summary["impressions"] * 100.0) if summary["impressions"] else 0.0
            summary["cr_pct"] = (summary["conversions"] / summary["clicks"] * 100.0) if summary["clicks"] else 0.0
            summary["cpc"] = (summary["cost"] / summary["clicks"]) if summary["clicks"] else 0.0
            summary["roas"] = (summary["revenue"] / summary["cost"]) if summary["cost"] else 0.0
            summary["acos_pct"] = (summary["cost"] / summary["revenue"] * 100.0) if summary["revenue"] else 0.0

        return {
            "file": str(path),
            "kind": "group_roas",
            "meta": meta,
            "campaign_name": summary.get("name") or path.stem,
            "date_range": meta.get("Khoảng thời gian", ""),
            "summary": summary,
            "products": sorted(products, key=lambda x: x["cost"], reverse=True),
        }

    # Case 2: Manual Product Ads CSV ('Báo cáo Sản phẩm - Shopee Việt Nam')
    sections: dict[str, list[dict[str, Any]]] = {"search": [], "discovery": [], "audience": []}
    section_key = None
    headers = []
    for r in rows:
        if not r or not any(x.strip() for x in r):
            continue
        first = r[0].strip()
        if first == "Tìm kiếm":
            section_key = "search"
            headers = []
            continue
        if first == "Khám phá":
            section_key = "discovery"
            headers = []
            continue
        if first == "Đối tượng mục tiêu":
            section_key = "audience"
            headers = []
            continue
        if section_key and first == "Thứ tự":
            headers = [h.strip() for h in r]
            continue
        if section_key and headers and first.isdigit():
            rd = dict(zip(headers, r))
            sections[section_key].append(rd)

    search_total = None
    keyword_rows = []
    for rd in sections["search"]:
        kw = rd.get("Từ khóa", "").strip()
        kw_type = rd.get("Loại từ khóa", "").strip()
        query = rd.get("Lệnh tìm kiếm", "").strip()
        rec = {
            "keyword": kw,
            "keyword_type": kw_type,
            "search_query": query,
            "bid_method": rd.get("Phương thức đấu thầu", "").strip(),
            "impressions": parse_csv_num(rd.get("Số lượt xem")),
            "clicks": parse_csv_num(rd.get("Số lượt click")),
            "add_to_cart": parse_csv_num(rd.get("Thêm vào giỏ hàng")),
            "conversions": parse_csv_num(rd.get("Lượt chuyển đổi")),
            "units_sold": parse_csv_num(rd.get("Sản phẩm đã bán")),
            "revenue": parse_csv_num(rd.get("Doanh số")),
            "direct_revenue": parse_csv_num(rd.get("Doanh số trực tiếp")),
            "cost": parse_csv_num(rd.get("Chi phí")),
            "avg_rank": parse_csv_num(rd.get("Thứ hạng trung bình")),
            "roas": parse_csv_num(rd.get("ROAS")),
        }
        if kw == "Chọn Thủ Công" and kw_type == "-":
            search_total = rec
        else:
            keyword_rows.append(rec)

    discovery_rows = []
    for rd in sections["discovery"]:
        impr = parse_csv_num(rd.get("Số lượt xem"))
        clicks = parse_csv_num(rd.get("Số lượt click"))
        conv = parse_csv_num(rd.get("Lượt chuyển đổi"))
        rev = parse_csv_num(rd.get("Doanh số"))
        cost = parse_csv_num(rd.get("Chi phí"))
        discovery_rows.append({
            "placement": rd.get("Vị trí Khám phá", "").strip(),
            "impressions": impr,
            "clicks": clicks,
            "ctr_pct": (clicks / impr * 100.0) if impr else 0.0,
            "conversions": conv,
            "cr_pct": (conv / clicks * 100.0) if clicks else 0.0,
            "units_sold": parse_csv_num(rd.get("Sản phẩm đã bán")),
            "revenue": rev,
            "cost": cost,
            "cpc": (cost / clicks) if clicks else 0.0,
            "avg_rank": parse_csv_num(rd.get("Thứ hạng trung bình")),
            "roas": (rev / cost) if cost else 0.0,
        })

    if search_total is None:
        search_total = {
            "impressions": sum(x["impressions"] for x in keyword_rows),
            "clicks": sum(x["clicks"] for x in keyword_rows),
            "conversions": sum(x["conversions"] for x in keyword_rows),
            "units_sold": sum(x["units_sold"] for x in keyword_rows),
            "revenue": sum(x["revenue"] for x in keyword_rows),
            "cost": sum(x["cost"] for x in keyword_rows),
        }

    search_cost = search_total["cost"]
    search_rev = search_total["revenue"]
    disc_cost = sum(x["cost"] for x in discovery_rows)
    disc_rev = sum(x["revenue"] for x in discovery_rows)
    total_cost = search_cost + disc_cost
    total_rev = search_rev + disc_rev
    total_clicks = search_total["clicks"] + sum(x["clicks"] for x in discovery_rows)
    total_impr = search_total["impressions"] + sum(x["impressions"] for x in discovery_rows)
    total_conv = search_total["conversions"] + sum(x["conversions"] for x in discovery_rows)

    return {
        "file": str(path),
        "kind": "manual_keyword",
        "meta": meta,
        "campaign_name": meta.get("Tên Dịch vụ Hiển thị", path.stem),
        "sku_hint": extract_sku_hint(meta.get("Tên Dịch vụ Hiển thị", path.stem)),
        "product_id": meta.get("Mã sản phẩm", ""),
        "date_range": meta.get("Khoảng thời gian", ""),
        "search_total": search_total,
        "keyword_rows": keyword_rows,
        "discovery_rows": discovery_rows,
        "totals": {
            "impressions": total_impr,
            "clicks": total_clicks,
            "conversions": total_conv,
            "revenue": total_rev,
            "cost": total_cost,
            "search_cost": search_cost,
            "search_revenue": search_rev,
            "discovery_cost": disc_cost,
            "discovery_revenue": disc_rev,
            "roas": (total_rev / total_cost) if total_cost else 0.0,
            "acos_pct": (total_cost / total_rev * 100.0) if total_rev else 0.0,
            "ctr_pct": (total_clicks / total_impr * 100.0) if total_impr else 0.0,
            "cr_pct": (total_conv / total_clicks * 100.0) if total_clicks else 0.0,
            "cpc": (total_cost / total_clicks) if total_clicks else 0.0,
        },
    }


def _read_xlsx_rows_xml(path: Path) -> list[list[str]]:
    """Read first worksheet of an .xlsx file via stdlib zipfile+XML (immune to Shopee invalid sheetViews)."""
    ns_uri = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ns = {"s": ns_uri}
    t_tag = f"{{{ns_uri}}}t"
    with zipfile.ZipFile(path, "r") as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sroot.findall("s:si", ns):
                shared.append("".join(el.text or "" for el in si.iter(t_tag)))
        sheet_xml = next(
            (n for n in sorted(zf.namelist()) if re.match(r"xl/worksheets/sheet\d+\.xml$", n)),
            None,
        )
        if not sheet_xml:
            return []
        wroot = ET.fromstring(zf.read(sheet_xml))
        rows: list[list[str]] = []
        for row_el in wroot.findall(".//s:sheetData/s:row", ns):
            vals: dict[int, str] = {}
            max_col = -1
            for c in row_el.findall("s:c", ns):
                ref = c.attrib.get("r", "")
                m = re.match(r"([A-Z]+)", ref)
                if not m:
                    continue
                col_idx = 0
                for ch in m.group(1):
                    col_idx = col_idx * 26 + (ord(ch) - ord("A") + 1)
                col_idx -= 1
                if col_idx > max_col:
                    max_col = col_idx
                ct = c.attrib.get("t", "")
                if ct == "s":
                    v = c.find("s:v", ns)
                    idx = int(v.text) if v is not None and v.text is not None else -1
                    val = shared[idx] if 0 <= idx < len(shared) else ""
                elif ct == "inlineStr":
                    val = "".join(el.text or "" for el in c.iter(t_tag))
                else:
                    v = c.find("s:v", ns)
                    val = v.text if v is not None and v.text is not None else ""
                vals[col_idx] = val
            if max_col >= 0:
                rows.append([vals.get(i, "") for i in range(max_col + 1)])
        return rows


_SIZE_ORDER = {
    "XXS": 1, "XS": 2, "S": 3, "M": 4, "L": 5, "XL": 6,
    "XXL": 7, "2XL": 7, "XXXL": 8, "3XL": 8, "4XL": 9,
}


def _size_sort_key(size: str) -> tuple[int, int, str]:
    s = size.strip().upper()
    if s in _SIZE_ORDER:
        return (0, _SIZE_ORDER[s], s)
    m = re.match(r"^(\d+)", s)
    if m:
        return (1, int(m.group(1)), s)
    return (2, 999, s)


def parse_inventory_sales_xlsx(path: Path) -> dict[str, Any]:
    """Parse Shopee Mass Update 'Thông tin Bán hàng' (.xlsx) into per-product & per-color/size stock health."""
    rows = _read_xlsx_rows_xml(path)
    if not rows:
        return {"file": path.name, "updated_at": "", "total_products": 0, "by_pid": {}, "by_sku": {}}

    # Locate column indices from row 0 (et_title_*) or row 2 (Vietnamese headers)
    col_pid, col_name, col_var, col_psku, col_vsku, col_price, col_stock = 0, 1, 3, 4, 5, 6, 8
    header_end = 5
    for idx, r in enumerate(rows[:10]):
        joined = " ".join(x.lower() for x in r)
        if "et_title_product_id" in joined:
            for ci, cell in enumerate(r):
                cl = cell.strip().lower()
                if cl == "et_title_product_id":
                    col_pid = ci
                elif cl == "et_title_product_name":
                    col_name = ci
                elif cl == "et_title_variation_name":
                    col_var = ci
                elif cl == "et_title_parent_sku":
                    col_psku = ci
                elif cl == "et_title_variation_sku":
                    col_vsku = ci
                elif cl == "et_title_variation_price":
                    col_price = ci
                elif cl == "et_title_variation_stock":
                    col_stock = ci
        if "mã sản phẩm" in joined:
            header_end = max(header_end, idx + 3)

    grouped: dict[str, dict[str, Any]] = {}
    for r in rows[header_end:]:
        if len(r) <= col_stock:
            continue
        pid = r[col_pid].strip()
        if not pid or not pid.isdigit():
            continue
        pname = r[col_name].strip() if col_name < len(r) else ""
        vname = r[col_var].strip() if col_var < len(r) else ""
        psku = r[col_psku].strip() if col_psku < len(r) else ""
        vsku = r[col_vsku].strip() if col_vsku < len(r) else ""
        price_raw = r[col_price].strip() if col_price < len(r) else ""
        stock_raw = r[col_stock].strip() if col_stock < len(r) else ""
        try:
            stock = max(0, int(round(float(stock_raw)))) if stock_raw else 0
        except ValueError:
            stock = 0
        try:
            price = float(price_raw) if price_raw else 0.0
        except ValueError:
            price = 0.0

        prod = grouped.setdefault(pid, {
            "product_id": pid,
            "product_name": pname,
            "parent_sku": psku,
            "sku_hint": extract_sku_hint(f"{psku} {pname}"),
            "variants": [],
        })
        if psku and not prod["parent_sku"]:
            prod["parent_sku"] = psku
        if pname and not prod["product_name"]:
            prod["product_name"] = pname

        parts = [p.strip() for p in vname.split(",") if p.strip()]
        if len(parts) >= 2:
            color, size = parts[0], ",".join(parts[1:])
        elif len(parts) == 1:
            color, size = "Mặc định", parts[0]
        else:
            color, size = "Mặc định", "Free"

        prod["variants"].append({
            "variation_name": vname,
            "color": color,
            "size": size,
            "sku": vsku,
            "price": price,
            "stock": stock,
        })

    by_pid: dict[str, dict[str, Any]] = {}
    by_sku: dict[str, dict[str, Any]] = {}
    status_counts = {"OUT_OF_STOCK": 0, "BROKEN_SIZE": 0, "PARTIAL_SIZE": 0, "HEALTHY": 0}

    for pid, prod in grouped.items():
        variants = prod["variants"]
        total_v = len(variants)
        in_stock_v = sum(1 for v in variants if v["stock"] > 0)
        total_stock = sum(v["stock"] for v in variants)
        in_stock_pct = round((in_stock_v / total_v * 100.0) if total_v else 0.0, 1)

        # Group by color and sort sizes naturally
        by_color_raw: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for v in variants:
            by_color_raw[v["color"]].append(v)

        colors_out: list[dict[str, Any]] = []
        broken_color_notes: list[str] = []
        for col_name, clist in by_color_raw.items():
            clist.sort(key=lambda x: _size_sort_key(x["size"]))
            c_tot = len(clist)
            c_in = [x for x in clist if x["stock"] > 0]
            c_oos = [x for x in clist if x["stock"] == 0]
            c_low = [x for x in clist if 0 < x["stock"] <= 3]
            c_stock = sum(x["stock"] for x in clist)
            c_pct = round((len(c_in) / c_tot * 100.0) if c_tot else 0.0, 1)
            is_broken = (c_tot >= 2 and c_pct <= 50.0) or (c_stock == 0)
            colors_out.append({
                "color": col_name,
                "total_stock": c_stock,
                "in_stock_count": len(c_in),
                "total_count": c_tot,
                "in_stock_pct": c_pct,
                "is_broken": is_broken,
                "sizes": [{"size": x["size"], "stock": x["stock"]} for x in clist],
                "in_stock_sizes": [x["size"] for x in c_in],
                "oos_sizes": [x["size"] for x in c_oos],
                "low_sizes": [f"{x['size']}({x['stock']})" for x in c_low],
            })
            if c_stock == 0:
                broken_color_notes.append(f"{col_name}: hết sạch")
            elif is_broken:
                rem = ", ".join(f"{x['size']}({x['stock']})" for x in c_in)
                broken_color_notes.append(f"{col_name}: còn {rem}")

        # Sort colors: healthiest first or keep clean order with most-stock first
        colors_out.sort(key=lambda c: (-c["total_stock"], c["color"]))

        if total_stock == 0:
            st, tone = "OUT_OF_STOCK", "danger"
            badge = "🔴 Hết hàng (0)"
            summary = "Hết sạch tồn kho (0 sản phẩm) — TẮT ADS NGAY!"
        elif in_stock_pct < 50.0 or total_stock <= 10:
            st, tone = "BROKEN_SIZE", "danger"
            badge = f"🔴 Lẻ size nặng ({in_stock_v}/{total_v})"
            detail_txt = "; ".join(broken_color_notes[:3])
            summary = f"Lẻ size nặng: chỉ còn {in_stock_v}/{total_v} phân loại ({int(round(in_stock_pct))}%, tồn {total_stock})" + (f" — {detail_txt}." if detail_txt else ".")
        elif broken_color_notes and in_stock_pct < 85.0:
            st, tone = "PARTIAL_SIZE", "warning"
            badge = f"🟡 Thiếu size ({in_stock_v}/{total_v})"
            detail_txt = "; ".join(broken_color_notes[:3])
            summary = f"Còn {in_stock_v}/{total_v} phân loại (tồn {total_stock}), lẻ size ở: {detail_txt}."
        else:
            st, tone = "HEALTHY", "success"
            badge = f"🟢 Tồn {total_stock} ({in_stock_v}/{total_v})"
            summary = f"Tồn kho tốt: {total_stock} sp ({in_stock_v}/{total_v} phân loại có hàng)."

        status_counts[st] += 1
        non_zero_prices = [v["price"] for v in variants if v["price"] > 0]
        list_price = Counter(non_zero_prices).most_common(1)[0][0] if non_zero_prices else 0.0
        rec = {
            "product_id": pid,
            "product_name": prod["product_name"],
            "parent_sku": prod["parent_sku"],
            "sku_hint": prod["sku_hint"],
            "list_price": list_price,
            "total_stock": total_stock,
            "in_stock_variants": in_stock_v,
            "total_variants": total_v,
            "in_stock_pct": in_stock_pct,
            "status": st,
            "tone": tone,
            "badge": badge,
            "summary": summary,
            "is_severe": st in ("OUT_OF_STOCK", "BROKEN_SIZE"),
            "is_warning": st in ("OUT_OF_STOCK", "BROKEN_SIZE", "PARTIAL_SIZE"),
            "broken_color_notes": broken_color_notes,
            "colors": colors_out,
        }
        by_pid[pid] = rec
        if prod["sku_hint"]:
            by_sku[prod["sku_hint"].upper()] = rec
        for tok in re.split(r"[\s,/]+", prod["parent_sku"] or ""):
            if len(tok) >= 5:
                by_sku[tok.upper()] = rec

    mtime = datetime.fromtimestamp(path.stat().st_mtime).strftime("%H:%M %d/%m/%Y")
    return {
        "file": path.name,
        "updated_at": mtime,
        "total_products": len(by_pid),
        "status_counts": status_counts,
        "by_pid": by_pid,
        "by_sku": by_sku,
    }
