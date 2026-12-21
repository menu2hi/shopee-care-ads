"""Care Ads Intelligence Engine — strictly read-only analysis tailored for Generos Shopee Ads."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from app.cskh_engine import enrich_cskh_orders, get_abandoned_cart_templates
from app.parsers import (
    extract_sku_hint,
    parse_ads_overview_csv,
    parse_campaign_csv,
    parse_inventory_sales_xlsx,
    parse_orders_returns_xlsx,
    parse_ptbh_xlsx,
    parse_vn_currency,
)
from app.paths import get_download_root

ROOT_DIR = Path(__file__).resolve().parent.parent


def _norm_kw(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def fmt_vnd(val: float) -> str:
    return f"{int(round(val)):,}đ".replace(",", ".")


def load_config(root_dir: Path) -> dict[str, Any]:
    return json.loads((root_dir / "config.json").read_text(encoding="utf-8"))


def discover_available_tags(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Find all DDMM date tags available in download_root (Windows or macOS)."""
    dl_root = get_download_root(ROOT_DIR, cfg)
    tags: dict[str, dict[str, Any]] = {}
    if not dl_root.exists():
        return []

    for month_dir in sorted(dl_root.glob("ads tháng *")):
        if not month_dir.is_dir():
            continue
        m_match = re.search(r"(\d+)$", month_dir.name.strip())
        if not m_match:
            continue
        month_num = int(m_match.group(1))
        for p in month_dir.glob("tổng quan *.csv"):
            t_match = re.search(r"tổng quan\s+(\d{4})$", p.stem.lower())
            if not t_match:
                continue
            tag = t_match.group(1)
            day = int(tag[:2])
            month = int(tag[2:4])
            ptbh_dir = dl_root / cfg["ptbh_folder_template"].format(month=month)
            ptbh_exists = (ptbh_dir / f"{tag}.xlsx").exists()
            camp_count = sum(
                1
                for c in month_dir.glob("*.csv")
                if c.resolve() != p.resolve()
                and re.search(rf"(?:^|[\s_\-]){re.escape(tag)}$", c.stem.lower())
            )
            tags[tag] = {
                "tag": tag,
                "label": f"{day:02d}/{month:02d}",
                "day": day,
                "month": month_num,
                "has_overview": True,
                "has_ptbh": ptbh_exists,
                "campaign_file_count": camp_count,
                "sort_key": (month, day),
            }

    return sorted(tags.values(), key=lambda x: x["sort_key"], reverse=True)


def locate_files(cfg: dict[str, Any], tag: str) -> dict[str, Any]:
    day = int(tag[:2])
    month = int(tag[2:4])
    dl_root = get_download_root(ROOT_DIR, cfg)
    ptbh_dir = dl_root / cfg["ptbh_folder_template"].format(month=month)
    ads_dir = dl_root / cfg["ads_folder_template"].format(month=month)

    ptbh_file = ptbh_dir / f"{tag}.xlsx"
    if not ptbh_file.exists():
        ptbh_file = None

    overview_file = ads_dir / f"tổng quan {tag}.csv"
    if not overview_file.exists():
        overview_file = None

    campaign_files: list[Path] = []
    if ads_dir.exists():
        for p in sorted(ads_dir.glob("*.csv")):
            stem_lower = p.stem.lower()
            if overview_file and p.resolve() == overview_file.resolve():
                continue
            if stem_lower == f"tổng quan {tag}".lower():
                continue
            if stem_lower.startswith("báo+cáo+dịch+vụ+hiển+thị+shopee") or stem_lower.startswith("dữ+liệu+dvht+shopee"):
                continue
            if re.search(rf"(?:^|[\s_\-]){re.escape(tag)}$", stem_lower):
                campaign_files.append(p)

    return {
        "tag": tag,
        "day": day,
        "month": month,
        "ptbh_file": ptbh_file,
        "overview_file": overview_file,
        "campaign_files": campaign_files,
    }


def is_brand_keyword(keyword: str, ignore_list: list[str]) -> bool:
    kw_low = keyword.lower().strip()
    return any(term.lower() in kw_low for term in ignore_list)


def classify_campaign_kpi(cost: float, roas: float, conversions: float, rules: dict[str, Any]) -> dict[str, str]:
    min_test = float(rules.get("min_test_spend_vnd", 200000))
    roas_scale = float(rules.get("roas_scale", 12.0))
    roas_keep = float(rules.get("roas_keep", 9.0))
    roas_opt_min = float(rules.get("roas_optimize_min", 5.0))

    if cost <= min_test:
        return {
            "tier": "WAIT",
            "badge": "Chưa đủ test ≤200k",
            "tone": "slate",
            "summary": f"Mới chi {fmt_vnd(cost)} (chưa vượt ngưỡng {fmt_vnd(min_test)}). Tiếp tục theo dõi trước khi chốt giữ/bỏ.",
        }
    if conversions == 0 or roas < roas_opt_min:
        return {
            "tier": "DROP",
            "badge": "Báo động (< 5.0)",
            "tone": "danger",
            "summary": f"Đã vượt 200k test ({fmt_vnd(cost)}) nhưng ROAS chỉ {roas:.2f} (ACOS {(cost / max(1.0, roas * cost) * 100) if roas > 0 else 999:.0f}%). Đề xuất tắt hoặc đổi cấu trúc.",
        }
    if roas < roas_keep:
        return {
            "tier": "OPTIMIZE",
            "badge": "Vùng 5–8.9 (Dưới KPI)",
            "tone": "warning",
            "summary": f"ROAS {roas:.2f} (chưa đạt KPI ≥ {roas_keep:.1f} / ACOS ≤ 11%). Cần cắt rổ kéo tụt hoặc ép CPC về sàn 720đ.",
        }
    if roas < roas_scale:
        return {
            "tier": "KEEP",
            "badge": "Đạt KPI (≥ 9.0)",
            "tone": "success",
            "summary": f"Đạt KPI mục tiêu (ROAS {roas:.2f} ≥ {roas_keep:.1f}, ACOS ≤ 11%). Giữ ổn định và loại bỏ phần chi phí rò rỉ.",
        }
    return {
        "tier": "SCALE",
        "badge": "Đẩy mạnh (≥ 12.0)",
        "tone": "emerald",
        "summary": f"Hiệu quả xuất sắc (ROAS {roas:.2f}). Giữ ổn định hoặc mở rộng ngân sách nếu chạm trần.",
    }


def diagnose_manual_buckets(
    buckets: dict[str, dict[str, Any]],
    total_cost: float,
    total_rev: float,
    total_clicks: float,
    total_conv: float,
    rules: dict[str, Any],
    camp_note: dict[str, Any] | None = None,
    inventory: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Diagnose why a manual campaign is below KPI ROAS 9.0 and compute CPC/CR levers."""
    target_roas = float(rules.get("target_roas", 9.0))
    min_bid = float(rules.get("min_bid_product_vnd", 720))
    cn = camp_note or {}
    inv = inventory or {}
    disabled_search = bool(cn.get("disabled_search"))
    disabled_discovery = bool(cn.get("disabled_discovery"))
    low_stock = bool(cn.get("low_stock")) or inv.get("status") in ("OUT_OF_STOCK", "BROKEN_SIZE")

    roas = (total_rev / total_cost) if total_cost else 0.0
    cpc = (total_cost / total_clicks) if total_clicks else 0.0
    cr = (total_conv / total_clicks * 100.0) if total_clicks else 0.0
    aov = (total_rev / total_conv) if total_conv else 0.0

    disc = buckets["discovery"]
    broad = buckets["broad"]
    exact = buckets["exact"]

    causes: list[dict[str, str]] = []
    steps: list[str] = []

    if inv.get("status") == "OUT_OF_STOCK":
        causes.append({
            "bucket": "stock",
            "severity": "high",
            "text": "🔴 HẾT SẠCH TỒN KHO (0 sản phẩm) theo file tồn kho live -> không thể ra đơn.",
        })
        steps.append("TẮT CAMP NGAY vì sản phẩm đã hết sạch tồn kho!")
    elif inv.get("status") == "BROKEN_SIZE":
        causes.append({
            "bucket": "stock",
            "severity": "high",
            "text": f"🔴 {inv.get('summary', 'Lẻ size nặng')} -> nguyên nhân chính kéo tụt tỷ lệ chuyển đổi (CR).",
        })
        steps.append("Đang lẻ size nặng theo tồn kho thực tế: TUYỆT ĐỐI KHÔNG scale; cân nhắc tắt kênh đốt tiền (Tìm kiếm/Khám phá) hoặc tạm dừng để tránh lãng phí.")
    elif low_stock:
        note_txt = f" ({cn.get('note')})" if cn.get("note") else ""
        causes.append({
            "bucket": "stock",
            "severity": "high",
            "text": f"⚠️ Sản phẩm đang bị lẻ size / thiếu tồn kho{note_txt} -> tỷ lệ chuyển đổi dễ sụt mạnh dù tổng tháng từng cao.",
        })
        steps.append("Đang lẻ size: tuyệt đối KHÔNG scale ngân sách; chỉ giữ kênh còn ra đơn ở bid thấp hoặc tạm dừng nếu 2–3 ngày tới vẫn 0 đơn.")
    elif inv.get("status") == "PARTIAL_SIZE":
        causes.append({
            "bucket": "stock",
            "severity": "medium",
            "text": f"🟡 {inv.get('summary', '')}",
        })

    if disabled_search:
        causes.append({
            "bucket": "search",
            "severity": "info",
            "text": "🔇 Đã tắt vị trí Tìm kiếm (theo ghi chú vận hành) — số liệu Tìm kiếm bên dưới là lịch sử trước khi tắt.",
        })
    if disabled_discovery:
        causes.append({
            "bucket": "discovery",
            "severity": "info",
            "text": "🔇 Đã tắt vị trí Khám phá (theo ghi chú vận hành) — số liệu Khám phá bên dưới là lịch sử trước khi tắt.",
        })

    if not disabled_discovery and disc["cost"] >= 35000 and disc["roas"] < 5.0:
        causes.append({
            "bucket": "discovery",
            "severity": "high" if disc["conversions"] == 0 else "medium",
            "text": f"Khám phá đốt {fmt_vnd(disc['cost'])} nhưng thu {fmt_vnd(disc['revenue'])} (ROAS {disc['roas']:.2f}).",
        })
        steps.append(f"TẮT vị trí Khám phá trong camp này để chặn lỗ ngay (hoặc nếu vẫn muốn giữ thì ép bid Khám phá về sàn {int(min_bid)}đ).")

    search_cost = broad["cost"] + exact["cost"]
    search_rev = broad["revenue"] + exact["revenue"]
    search_roas = (search_rev / search_cost) if search_cost else 0.0

    if not disabled_discovery and disc["cost"] >= 35000 and disc["roas"] >= target_roas:
        causes.append({
            "bucket": "discovery",
            "severity": "positive",
            "text": f"Khám phá đang gánh doanh số tốt: chi {fmt_vnd(disc['cost'])}, thu {fmt_vnd(disc['revenue'])} (ROAS {disc['roas']:.2f}).",
        })
        if not disabled_search and search_cost >= 35000 and search_roas < 5.0:
            steps.append(
                f"Tìm kiếm đang lỗ (chi {fmt_vnd(search_cost)}, ROAS {search_roas:.2f}) trong khi Khám phá đạt ROAS {disc['roas']:.2f} -> cân nhắc TẮT vị trí Tìm kiếm để chỉ chạy Khám phá."
            )

    if not disabled_search and broad["cost"] >= 35000 and broad["roas"] < target_roas:
        causes.append({
            "bucket": "broad",
            "severity": "high" if broad["roas"] < 5.0 else "medium",
            "text": f"Từ khóa Mở rộng chi {fmt_vnd(broad['cost'])}, thu {fmt_vnd(broad['revenue'])} (ROAS {broad['roas']:.2f}) đang kéo tụt camp.",
        })
        steps.append(f"Hạ bid Mở rộng về {int(min_bid)}đ; tắt hoặc chuyển từ Mở rộng 0 đơn sang Chính xác (Shopee không có phủ định).")

    if not disabled_search and exact["cost"] >= 10000 and exact["roas"] >= target_roas:
        causes.append({
            "bucket": "exact",
            "severity": "positive",
            "text": f"Từ khóa Chính xác đang thắng lớn: chi {fmt_vnd(exact['cost'])}, thu {fmt_vnd(exact['revenue'])} (ROAS {exact['roas']:.2f}).",
        })
        steps.append("Ưu tiên giữ/tăng nhẹ bid nhóm Chính xác đang ra đơn và đúc thêm từ từ cột D.")

    # CPC & CR math to reach target ROAS 9.0
    needed_cpc = (total_rev / (target_roas * total_clicks)) if (total_clicks > 0 and total_rev > 0) else 0.0
    needed_cr_pct = ((target_roas * cpc) / aov * 100.0) if (aov > 0 and cpc > 0) else 0.0

    if roas < target_roas and total_cost > 0:
        if cpc > 850:
            pct_drop = min(35, int(round((cpc - min_bid) / cpc * 100)))
            steps.append(
                f"CPC TB đang {fmt_vnd(cpc)} (cao hơn sàn {int(min_bid)}đ). Kéo CPC về ~{fmt_vnd(max(min_bid, needed_cpc or min_bid))} sẽ tự tăng ROAS thêm ~{pct_drop}%."
            )
        elif cpc <= 770:
            steps.append(
                f"CPC TB ({fmt_vnd(cpc)}) đã sát sàn {int(min_bid)}đ -> cần kéo CR từ {cr:.2f}% lên ~{needed_cr_pct:.2f}% (Voucher shop, 3 ảnh đầu, Combo mua 2) hoặc test chuyển sang ROAS tự động."
            )

    if total_cost > float(rules.get("min_test_spend_vnd", 200000)) and 5.0 <= roas < target_roas and disc["revenue"] > broad["revenue"] + exact["revenue"]:
        steps.append("Khám phá đang gánh phần lớn doanh số -> nếu sau 5–7 ngày tối ưu vẫn < 9, cân nhắc tắt Thủ công và test ROAS tự động (Target 9.5–10.5).")

    return {
        "current_roas": round(roas, 2),
        "target_roas": target_roas,
        "current_cpc": round(cpc, 0),
        "needed_cpc_for_9": round(needed_cpc, 0),
        "current_cr_pct": round(cr, 2),
        "needed_cr_for_9": round(needed_cr_pct, 2),
        "aov": round(aov, 0),
        "causes": causes,
        "steps": steps,
    }


def analyze_manual_campaign(
    camp: dict[str, Any],
    rules: dict[str, Any],
    extra_existing_keywords: set[str] | None = None,
    camp_status: str = "Đang diễn ra",
) -> dict[str, Any]:
    """Deep keyword analysis + 3-bucket breakdown + Column D Keyword Miner for one manual campaign."""
    min_bid = int(rules.get("min_bid_product_vnd", 720))
    ignore_terms = rules.get("ignore_brand_keywords", ["generos"])
    drop_spend = float(rules.get("keyword_drop_min_spend_vnd", 30000))
    drop_clicks = float(rules.get("keyword_drop_min_clicks", 25))
    target_roas = float(rules.get("target_roas", 9.0))
    cpc_high = float(rules.get("cpc_high_vnd", 950))

    brand_summary = {
        "impressions": 0.0,
        "clicks": 0.0,
        "cost": 0.0,
        "revenue": 0.0,
        "conversions": 0.0,
        "keywords": set(),
        "still_broad": set(),
    }

    buckets = {
        "discovery": {"impressions": 0.0, "clicks": 0.0, "conversions": 0.0, "revenue": 0.0, "cost": 0.0},
        "broad": {"impressions": 0.0, "clicks": 0.0, "conversions": 0.0, "revenue": 0.0, "cost": 0.0},
        "exact": {"impressions": 0.0, "clicks": 0.0, "conversions": 0.0, "revenue": 0.0, "cost": 0.0},
    }

    for d in camp.get("discovery_rows", []):
        b = buckets["discovery"]
        b["impressions"] += d["impressions"]
        b["clicks"] += d["clicks"]
        b["conversions"] += d["conversions"]
        b["revenue"] += d["revenue"]
        b["cost"] += d["cost"]

    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    existing_keywords_set: set[str] = set(extra_existing_keywords or set())
    broad_keywords_set: set[str] = set()
    search_queries: dict[str, dict[str, Any]] = {}

    for r in camp.get("keyword_rows", []):
        kw = r["keyword"].strip()
        kw_type = r["keyword_type"].strip()
        sq = r.get("search_query", "").strip()
        is_broad = "mở rộng" in kw_type.lower()
        is_exact = "chính xác" in kw_type.lower()

        kw_norm = _norm_kw(kw)
        if kw_norm and kw_norm != "-":
            existing_keywords_set.add(kw_norm)
            if is_broad:
                broad_keywords_set.add(kw_norm)

        bkey = "broad" if is_broad else ("exact" if is_exact else None)
        if bkey:
            b = buckets[bkey]
            b["impressions"] += r["impressions"]
            b["clicks"] += r["clicks"]
            b["conversions"] += r["conversions"]
            b["revenue"] += r["revenue"]
            b["cost"] += r["cost"]

        if sq and sq != "-":
            sq_low = sq.lower()
            se = search_queries.setdefault(sq_low, {
                "query": sq,
                "impressions": 0.0,
                "clicks": 0.0,
                "add_to_cart": 0.0,
                "conversions": 0.0,
                "revenue": 0.0,
                "cost": 0.0,
                "sources": set(),
            })
            se["impressions"] += r["impressions"]
            se["clicks"] += r["clicks"]
            se["add_to_cart"] += r.get("add_to_cart", 0.0)
            se["conversions"] += r["conversions"]
            se["revenue"] += r["revenue"]
            se["cost"] += r["cost"]
            se["sources"].add(f"{kw} ({'MR' if is_broad else 'CX'})")

        if is_brand_keyword(kw, ignore_terms):
            brand_summary["impressions"] += r["impressions"]
            brand_summary["clicks"] += r["clicks"]
            brand_summary["cost"] += r["cost"]
            brand_summary["revenue"] += r["revenue"]
            brand_summary["conversions"] += r["conversions"]
            brand_summary["keywords"].add(f"{kw} ({'MR' if is_broad else 'CX'})")
            if is_broad and r["cost"] > 0:
                brand_summary["still_broad"].add(kw)
            continue

        key = (kw, kw_type)
        g = grouped.setdefault(key, {
            "keyword": kw,
            "keyword_type": kw_type,
            "impressions": 0.0,
            "clicks": 0.0,
            "add_to_cart": 0.0,
            "conversions": 0.0,
            "revenue": 0.0,
            "cost": 0.0,
            "rank_weighted": 0.0,
            "rank_weight": 0.0,
            "wasting_queries": [],
            "converting_queries": [],
        })
        g["impressions"] += r["impressions"]
        g["clicks"] += r["clicks"]
        g["add_to_cart"] += r.get("add_to_cart", 0.0)
        g["conversions"] += r["conversions"]
        g["revenue"] += r["revenue"]
        g["cost"] += r["cost"]
        if r.get("avg_rank", 0) > 0 and r["impressions"] > 0:
            g["rank_weighted"] += r["avg_rank"] * r["impressions"]
            g["rank_weight"] += r["impressions"]

        if sq and sq != "-" and sq.lower() != kw.lower():
            if r["conversions"] == 0 and r["cost"] >= 6000:
                g["wasting_queries"].append({"query": sq, "cost": r["cost"], "clicks": r["clicks"]})
            elif r["conversions"] > 0:
                g["converting_queries"].append({"query": sq, "cost": r["cost"], "revenue": r["revenue"], "conversions": r["conversions"]})

    for b in buckets.values():
        b["roas"] = round((b["revenue"] / b["cost"]) if b["cost"] else 0.0, 2)
        b["cpc"] = round((b["cost"] / b["clicks"]) if b["clicks"] else 0.0, 0)
        b["ctr_pct"] = round((b["clicks"] / b["impressions"] * 100.0) if b["impressions"] else 0.0, 2)
        b["cr_pct"] = round((b["conversions"] / b["clicks"] * 100.0) if b["clicks"] else 0.0, 2)

    analyzed_keywords = []
    for g in grouped.values():
        cost = g["cost"]
        clicks = g["clicks"]
        impr = g["impressions"]
        conv = g["conversions"]
        rev = g["revenue"]
        cpc = (cost / clicks) if clicks else 0.0
        ctr = (clicks / impr * 100.0) if impr else 0.0
        cr = (conv / clicks * 100.0) if clicks else 0.0
        roas = (rev / cost) if cost else 0.0
        avg_rank = (g["rank_weighted"] / g["rank_weight"]) if g["rank_weight"] else 0.0
        is_broad = "mở rộng" in g["keyword_type"].lower()

        if conv == 0 and (cost >= drop_spend or clicks >= drop_clicks):
            if is_broad and g["converting_queries"]:
                action = "ĐỔI CHÍNH XÁC"
                tone = "warning"
                note = f"Tiêu {fmt_vnd(cost)} ({int(clicks)} click) 0 đơn trực tiếp nhưng cột D có lệnh ra đơn -> bóc lệnh ra đơn sang Chính xác, rồi tắt Mở rộng."
            elif is_broad and g["wasting_queries"]:
                action = "BỎ / CHUYỂN CX"
                tone = "danger"
                top_q = ", ".join(q["query"] for q in sorted(g["wasting_queries"], key=lambda x: -x["cost"])[:3])
                note = f"Tiêu {fmt_vnd(cost)} ({int(clicks)} click), 0 đơn. Rò tiền vào: {top_q}. Tắt hẳn hoặc chuyển sang Từ khóa chính xác (không có phủ định)."
            else:
                action = "BỎ"
                tone = "danger"
                note = f"Đã tiêu {fmt_vnd(cost)} ({int(clicks)} click) nhưng 0 đơn -> tắt từ khóa."
        elif cost >= 45000 and roas < 5.0:
            action = "BỎ / ÉP SÀN"
            tone = "danger"
            note = f"Chi {fmt_vnd(cost)} nhưng ROAS chỉ {roas:.2f} (ACOS > 20%) -> tắt hoặc đổi sang Chính xác + ép bid {min_bid}đ."
        elif conv >= 1 and roas >= target_roas:
            if avg_rank > 8:
                action = "TĂNG BID"
                tone = "emerald"
                suggested = max(min_bid, int(round(cpc * 1.12 / 10) * 10)) if cpc > 0 else min_bid + 100
                note = f"Đạt KPI (ROAS {roas:.2f}, {int(conv)} đơn), hạng TB {avg_rank:.1f} -> tăng nhẹ bid ~{fmt_vnd(suggested)} để lấy thêm top."
            else:
                action = "GIỮ"
                tone = "success"
                note = f"Đạt KPI (ROAS {roas:.2f}, {int(conv)} đơn, CPC {fmt_vnd(cpc)}) -> giữ ổn định."
        elif conv >= 1 and roas < target_roas:
            if cpc <= min_bid + 50:
                action = "THEO DÕI SÁT"
                tone = "warning"
                note = f"ROAS {roas:.2f} chưa đạt {target_roas:.0f}, nhưng CPC ({fmt_vnd(cpc)}) đã sát sàn {min_bid}đ. Nếu giữ Mở rộng thì cân nhắc đổi Chính xác."
            else:
                action = "GIẢM BID"
                tone = "warning"
                target_bid = max(min_bid, int(round(cpc * 0.78 / 10) * 10))
                note = f"ROAS {roas:.2f} < {target_roas:.0f}, CPC TB {fmt_vnd(cpc)} -> giảm bid về ~{fmt_vnd(target_bid)} (min {min_bid}đ)."
        elif 12000 <= cost < drop_spend and conv == 0:
            if cpc > cpc_high:
                action = "GIẢM BID"
                tone = "warning"
                target_bid = max(min_bid, int(round(cpc * 0.75 / 10) * 10))
                note = f"Chi {fmt_vnd(cost)} 0 đơn, CPC cao ({fmt_vnd(cpc)}) -> giảm bid về ~{fmt_vnd(target_bid)} (min {min_bid}đ)."
            else:
                action = "THEO DÕI"
                tone = "slate"
                note = f"Chi {fmt_vnd(cost)} ({int(clicks)} click), 0 đơn — chờ đủ ~{fmt_vnd(drop_spend)} để chốt."
        else:
            action = "THEO DÕI"
            tone = "slate"
            note = f"Ít traffic ({int(clicks)} click, {fmt_vnd(cost)}), chưa đủ dữ liệu."

        g["wasting_queries"].sort(key=lambda x: -x["cost"])
        g["converting_queries"].sort(key=lambda x: -x["revenue"])

        analyzed_keywords.append({
            "keyword": g["keyword"],
            "keyword_type": g["keyword_type"],
            "is_broad": is_broad,
            "impressions": impr,
            "clicks": clicks,
            "add_to_cart": g["add_to_cart"],
            "ctr_pct": round(ctr, 2),
            "conversions": conv,
            "cr_pct": round(cr, 2),
            "revenue": rev,
            "cost": cost,
            "cpc": round(cpc, 0),
            "roas": round(roas, 2),
            "avg_rank": round(avg_rank, 1),
            "action": action,
            "tone": tone,
            "note": note,
            "top_wasting_queries": g["wasting_queries"][:4],
            "top_converting_queries": g["converting_queries"][:3],
        })

    analyzed_keywords.sort(key=lambda x: (x["cost"], x["impressions"]), reverse=True)

    # Column D Keyword Miner: ONLY suggest genuinely NEW queries NOT already in Column B (Broad OR Exact)
    # because Shopee shows "Đã thêm" and blocks duplicate keyword additions!
    mined_candidates = []
    for sq_low, se in search_queries.items():
        sq_norm = _norm_kw(sq_low)
        if is_brand_keyword(sq_norm, ignore_terms):
            continue
        if sq_norm in existing_keywords_set:
            continue
        # Ignore overly generic 1-word queries like "áo", "quần"
        word_count = len(sq_norm.split())
        if word_count < 2:
            continue
        ctr = (se["clicks"] / se["impressions"] * 100.0) if se["impressions"] else 0.0
        roas = (se["revenue"] / se["cost"]) if se["cost"] else 0.0
        cpc = (se["cost"] / se["clicks"]) if se["clicks"] else 0.0

        reason = None
        priority = 0
        if se["conversions"] >= 1:
            reason = f"Đã ra {int(se['conversions'])} đơn ({fmt_vnd(se['revenue'])}, ROAS {roas:.1f})"
            priority = 3
        elif se["add_to_cart"] >= 1:
            reason = f"Có {int(se['add_to_cart'])} thêm giỏ hàng (CTR {ctr:.1f}%)"
            priority = 2
        elif se["clicks"] >= 3 and ctr >= 2.5 and word_count >= 3:
            reason = f"Từ đuôi dài {word_count} chữ, {int(se['clicks'])} click, CTR tốt ({ctr:.1f}%)"
            priority = 1

        if reason:
            suggested_bid = max(min_bid, min(1300, int(round((cpc if cpc >= min_bid else 950) / 10) * 10)))
            mined_candidates.append({
                "key": f"{camp.get('product_id') or camp['campaign_name'].lower()[:24]}::{sq_norm}",
                "campaign_name": camp["campaign_name"],
                "camp_status": camp_status,
                "sku_hint": camp.get("sku_hint", ""),
                "query": se["query"],
                "word_count": word_count,
                "impressions": se["impressions"],
                "clicks": se["clicks"],
                "add_to_cart": se["add_to_cart"],
                "ctr_pct": round(ctr, 2),
                "conversions": se["conversions"],
                "revenue": se["revenue"],
                "cost": se["cost"],
                "roas": round(roas, 2),
                "suggested_bid": suggested_bid,
                "priority": priority,
                "reason": reason,
                "sources": sorted(se["sources"])[:3],
            })

    mined_candidates.sort(key=lambda x: (x["priority"], x["conversions"], x["revenue"], x["clicks"]), reverse=True)

    totals = camp["totals"]
    diagnosis = diagnose_manual_buckets(
        buckets=buckets,
        total_cost=totals["cost"],
        total_rev=totals["revenue"],
        total_clicks=totals["clicks"],
        total_conv=totals["conversions"],
        rules=rules,
    )

    return {
        "buckets": buckets,
        "diagnosis": diagnosis,
        "keywords": analyzed_keywords,
        "discovery_rows": camp.get("discovery_rows", []),
        "brand_summary": {
            "impressions": brand_summary["impressions"],
            "clicks": brand_summary["clicks"],
            "cost": brand_summary["cost"],
            "revenue": brand_summary["revenue"],
            "conversions": brand_summary["conversions"],
            "roas": round((brand_summary["revenue"] / brand_summary["cost"]) if brand_summary["cost"] else 0.0, 2),
            "keywords": sorted(brand_summary["keywords"]),
            "still_broad": sorted(brand_summary["still_broad"]),
        },
        "mined_candidates": mined_candidates,
    }


def analyze_shop_plus_snapshot(snapshot: dict[str, Any] | None, rules: dict[str, Any]) -> dict[str, Any]:
    """Audit live read-only Shop+ Ads snapshot against Generos KPI and hygiene rules."""
    if not snapshot:
        return {"scanned_at": None, "active_campaigns": [], "ended_count": 0, "alerts": []}

    min_shop_bid = float(rules.get("min_bid_shop_plus_vnd", 1500))
    cpc_warn = float(rules.get("shop_plus_cpc_warn_vnd", 2200))
    ignore_brand = rules.get("ignore_brand_keywords", ["generos"])
    off_season = rules.get("off_season_terms_winter", ["short", "ngắn tay", "quần đùi"])

    campaigns_out = []
    all_alerts = []

    for c in snapshot.get("active_campaigns", []):
        name = c.get("name", "")
        cid = c.get("campaign_id", "")
        impr = float(c.get("impressions", 0))
        clicks = float(c.get("clicks", 0))
        cost = float(c.get("cost", 0))
        rev = float(c.get("revenue", 0))
        orders = float(c.get("orders", 0))
        ctr = (clicks / impr * 100.0) if impr else 0.0
        cpc = (cost / clicks) if clicks else 0.0
        roas = (rev / cost) if cost else 0.0
        keywords = c.get("keywords", [])

        broad_kws = [k for k in keywords if "mở rộng" in k.get("match_type", "").lower()]
        exact_kws = [k for k in keywords if "chính xác" in k.get("match_type", "").lower()]

        camp_alerts = []
        # 1. CPC Spike Alert
        if clicks >= 1 and cpc > cpc_warn:
            camp_alerts.append({
                "severity": "danger",
                "code": "HIGH_CPC",
                "message": f"CPC thực tế {fmt_vnd(cpc)}/click (vượt ngưỡng cảnh báo {fmt_vnd(cpc_warn)}, giá sàn {fmt_vnd(min_shop_bid)}). Rất khó đạt KPI ROAS ≥ 9.",
                "action": "Kiểm tra từ khóa Mở rộng đang cắn tiền và cân nhắc đổi sang Từ khóa chính xác.",
            })

        # 2. Off-category / off-season keyword leak
        bad_off = []
        for k in keywords:
            kl = k.get("keyword", "").lower()
            if any(t in kl for t in off_season) and not any(t in name.lower() for t in off_season):
                bad_off.append(k.get("keyword", ""))
        if bad_off:
            camp_alerts.append({
                "severity": "danger",
                "code": "WRONG_CATEGORY_KW",
                "message": f"Lẫn từ khóa sai nhóm / trái mùa: {', '.join(bad_off)}.",
                "action": f"Xóa ngay các từ khóa: {', '.join(bad_off)}.",
            })

        # 3. Brand keyword at Shop+ 1.500đ floor
        brand_in_shop = [k.get("keyword", "") for k in keywords if is_brand_keyword(k.get("keyword", ""), ignore_brand)]
        if brand_in_shop:
            camp_alerts.append({
                "severity": "warning",
                "code": "BRAND_AT_1500",
                "message": f"Có từ thương hiệu ({', '.join(brand_in_shop)}) đang đặt giá sàn Shop+ 1.500đ (cao hơn mức tối ưu 900–950đ ở camp SP).",
                "action": f"Cân nhắc xóa {', '.join(brand_in_shop)} khỏi camp nhóm sản phẩm '{name}'.",
            })

        # 4. Duplicate words typo (e.g. "quần âu nam ống suông nam")
        typos = []
        for k in keywords:
            words = k.get("keyword", "").lower().split()
            if len(words) >= 4 and len(words) != len(set(words)):
                typos.append(k.get("keyword", ""))
        if typos:
            camp_alerts.append({
                "severity": "info",
                "code": "KW_TYPO",
                "message": f"Từ khóa bị lặp chữ: {', '.join(typos)}.",
                "action": "Xóa từ gõ lặp và thêm lại đúng chính tả.",
            })

        # 5. Zero impressions on 100% Exact at floor 1.500đ
        if impr == 0 and len(exact_kws) > 0 and len(broad_kws) == 0:
            high_suggest = [k for k in exact_kws if k.get("suggested_bid", 0) > min_shop_bid + 250]
            camp_alerts.append({
                "severity": "warning",
                "code": "ZERO_IMPR_EXACT",
                "message": f"0 lượt xem (100% {len(exact_kws)} từ Chính xác đều để sàn {fmt_vnd(min_shop_bid)}, trong khi {len(high_suggest)} từ có mức gợi ý > 1.750đ).",
                "action": "Theo dõi tới cuối ca; nếu vẫn 0 hiển thị thì nhích bid 3–5 từ chủ lực lên 1.700–1.900đ.",
            })

        # 6. Generic default creative title
        headline = c.get("headline", "")
        if headline and "thời trang trẻ cao cấp may10" in headline.lower():
            camp_alerts.append({
                "severity": "info",
                "code": "GENERIC_HEADLINE",
                "message": f"Tiêu đề hiển thị đang dùng chung '{headline}' chưa gọi đúng nhóm '{name}'.",
                "action": f"Tùy chỉnh tiêu đề gắn đúng dòng sản phẩm '{name}' + thương hiệu GENEROS để kéo CTR.",
            })

        for al in camp_alerts:
            all_alerts.append({"campaign_id": cid, "campaign_name": name, **al})

        campaigns_out.append({
            **c,
            "ctr_pct": round(ctr, 2),
            "cpc": round(cpc, 0),
            "roas": round(roas, 2),
            "broad_count": len(broad_kws),
            "exact_count": len(exact_kws),
            "alerts": camp_alerts,
        })

    return {
        "scanned_at": snapshot.get("scanned_at"),
        "date_label": snapshot.get("date_label", "Hôm nay"),
        "active_campaigns": campaigns_out,
        "ended_count": snapshot.get("ended_count", 0),
        "alerts": all_alerts,
    }


def analyze_hourly_snapshot(
    snapshot: dict[str, Any] | None,
    budget_plan: dict[str, Any] | None,
    rules: dict[str, Any],
) -> dict[str, Any]:
    """Build 24-hour Golden Hours table, Day x Hour Heatmap, Peak-excluded CPS/ROAS & Daily Limit Budget advice."""
    if not snapshot or not snapshot.get("entities"):
        return {
            "available": False,
            "scanned_at": None,
            "elapsed_sec": 0,
            "date_range": "",
            "days_count": 0,
            "dates": [],
            "entities": [],
            "by_id": {},
        }

    target_roas = float(rules.get("target_roas", 9.0))
    peak_days_set = {
        int(d["day"])
        for d in (budget_plan or {}).get("days", [])
        if d.get("is_peak")
    }
    dates_raw = snapshot.get("dates") or []
    dates_enriched: list[dict[str, Any]] = []
    peak_iso_set: set[str] = set()
    for d in dates_raw:
        d_num = int(d.get("day_num") or 0)
        m_num = int(d.get("month_num") or 0)
        is_double = (d_num == m_num and d_num > 0)
        is_peak = (d_num in peak_days_set) or is_double
        peak_lbl = f"Ngày Đôi {d_num:02d}/{m_num:02d}" if is_double else ("Sale Đỏ" if is_peak else "Ngày thường")
        if is_peak:
            peak_iso_set.add(d["date_iso"])
        dates_enriched.append({**d, "is_peak": is_peak, "peak_label": peak_lbl})

    def _agg_24h(
        days_map: dict[str, dict[str, dict[str, Any]]],
        allowed_isos: set[str],
        is_shop: bool,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        raw_h = [
            {"hour": h, "impressions": 0, "clicks": 0, "cost": 0.0, "revenue": 0.0, "orders": 0}
            for h in range(24)
        ]
        for iso, hmap in days_map.items():
            if iso not in allowed_isos:
                continue
            for h in range(24):
                m = hmap.get(f"{h:02d}") or {}
                raw_h[h]["impressions"] += int(m.get("impressions") or 0)
                raw_h[h]["clicks"] += int(m.get("clicks") or 0)
                raw_h[h]["cost"] += float(m.get("cost") or 0.0)
                raw_h[h]["revenue"] += float(m.get("revenue") or 0.0)
                raw_h[h]["orders"] += int(m.get("orders") or 0)

        tot_impr = sum(x["impressions"] for x in raw_h)
        tot_clk = sum(x["clicks"] for x in raw_h)
        tot_cost = sum(x["cost"] for x in raw_h)
        tot_rev = sum(x["revenue"] for x in raw_h)
        tot_ord = sum(x["orders"] for x in raw_h)
        avg_cps = (tot_cost / tot_ord) if tot_ord > 0 else 0.0
        avg_roas = (tot_rev / tot_cost) if tot_cost > 0 else 0.0
        avg_cpm = (tot_cost / tot_impr * 1000.0) if tot_impr > 0 else 0.0
        avg_hour_cost = tot_cost / 24.0 if tot_cost > 0 else 0.0
        low_ord_thresh = 5 if is_shop else 2
        burn_cost_thresh = max(15000.0 if not is_shop else 45000.0, avg_hour_cost * 0.85)

        hours_out: list[dict[str, Any]] = []
        for x in raw_h:
            im = x["impressions"]
            ck = x["clicks"]
            cs = x["cost"]
            rv = x["revenue"]
            od = x["orders"]
            ctr = (ck / im * 100.0) if im > 0 else 0.0
            cr = (od / ck * 100.0) if ck > 0 else 0.0
            cpm = (cs / im * 1000.0) if im > 0 else 0.0
            cpc = (cs / ck) if ck > 0 else 0.0
            cps = (cs / od) if od > 0 else 0.0
            roas = (rv / cs) if cs > 0 else 0.0
            acos = (cs / rv * 100.0) if rv > 0 else 0.0
            cost_share = (cs / tot_cost * 100.0) if tot_cost > 0 else 0.0
            ord_share = (od / tot_ord * 100.0) if tot_ord > 0 else 0.0
            low_vol = 0 < od < low_ord_thresh

            if od == 0 and cs >= burn_cost_thresh:
                code, tone, badge = "ZERO_BURN", "danger", "🔴 Đốt tiền (0 đơn)"
            elif od > 0 and (roas >= 12.0 or (avg_cps > 0 and cps <= avg_cps * 0.90 and roas >= target_roas)):
                code, tone = "CHEAP", "emerald"
                badge = "🟢 Rẻ / Giờ Vàng (ít đơn)" if low_vol else "🟢 Rẻ / Giờ Vàng"
            elif od > 0 and roas >= target_roas:
                code, tone = "GOOD", "success"
                badge = "✓ Đạt KPI (ít đơn)" if low_vol else "✓ Đạt KPI"
            elif od > 0 and (roas < 6.0 or (avg_cps > 0 and cps >= avg_cps * 1.20 and roas < target_roas)):
                code, tone = "EXPENSIVE", "danger"
                badge = "🔴 Đắt (CPS cao)"
            elif cs < 5000.0 and od == 0:
                code, tone, badge = "QUIET", "slate", "Ít chạy"
            else:
                code, tone = "NORMAL", "warning"
                badge = "🟡 Trung bình (ít đơn)" if low_vol else "🟡 Trung bình"

            hours_out.append({
                "hour": x["hour"],
                "hour_label": f"{x['hour']:02d}h",
                "impressions": im,
                "clicks": ck,
                "ctr_pct": round(ctr, 2),
                "orders": od,
                "cr_pct": round(cr, 2),
                "revenue": round(rv, 0),
                "cost": round(cs, 0),
                "cost_share_pct": round(cost_share, 1),
                "order_share_pct": round(ord_share, 1),
                "cpm": round(cpm, 0),
                "cpc": round(cpc, 0),
                "cps": round(cps, 0),
                "roas": round(roas, 2),
                "acos_pct": round(acos, 1),
                "rating_code": code,
                "rating_tone": tone,
                "rating_badge": badge,
                "low_vol": low_vol,
            })

        totals = {
            "days_included": len(allowed_isos),
            "impressions": tot_impr,
            "clicks": tot_clk,
            "ctr_pct": round((tot_clk / tot_impr * 100.0) if tot_impr else 0.0, 2),
            "orders": tot_ord,
            "cr_pct": round((tot_ord / tot_clk * 100.0) if tot_clk else 0.0, 2),
            "revenue": round(tot_rev, 0),
            "cost": round(tot_cost, 0),
            "roas": round(avg_roas, 2),
            "acos_pct": round((tot_cost / tot_rev * 100.0) if tot_rev else 0.0, 1),
            "cps": round(avg_cps, 0),
            "cpm": round(avg_cpm, 0),
            "cpc": round((tot_cost / tot_clk) if tot_clk else 0.0, 0),
        }
        return hours_out, totals

    all_isos = {d["date_iso"] for d in dates_enriched}
    no_peak_isos = {d["date_iso"] for d in dates_enriched if not d["is_peak"]}
    if not no_peak_isos:
        no_peak_isos = set(all_isos)

    entities_out: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}

    for eid, ent in snapshot.get("entities", {}).items():
        days_map = ent.get("days") or {}
        is_shop = bool(ent.get("is_shop"))
        hours_all, totals_all = _agg_24h(days_map, all_isos, is_shop)
        hours_np, totals_np = _agg_24h(days_map, no_peak_isos, is_shop)

        # Attach no-peak CPS & ROAS onto hours_all for side-by-side comparison (just like Tuki Agency's "CPS bỏ 27/11")
        for h in range(24):
            hours_all[h]["cps_no_peak"] = hours_np[h]["cps"]
            hours_all[h]["roas_no_peak"] = hours_np[h]["roas"]
            hours_all[h]["orders_no_peak"] = hours_np[h]["orders"]
            hours_np[h]["cps_no_peak"] = hours_np[h]["cps"]
            hours_np[h]["roas_no_peak"] = hours_np[h]["roas"]
            hours_np[h]["orders_no_peak"] = hours_np[h]["orders"]

        # Build Day x 24h Heatmap rows & Daily Summary
        daily_rows: list[dict[str, Any]] = []
        max_cell = {"orders": 1, "revenue": 1.0, "cost": 1.0, "roas": 1.0}
        early_cutoff_days: list[str] = []

        for d in dates_enriched:
            iso = d["date_iso"]
            hmap = days_map.get(iso) or {}
            cells = []
            d_impr = d_clk = d_ord = 0
            d_cost = d_rev = 0.0
            day_pre15_cost = 0.0
            day_post17_cost = 0.0

            for h in range(24):
                m = hmap.get(f"{h:02d}") or {}
                im = int(m.get("impressions") or 0)
                ck = int(m.get("clicks") or 0)
                cs = float(m.get("cost") or 0.0)
                rv = float(m.get("revenue") or 0.0)
                od = int(m.get("orders") or 0)
                rs = round((rv / cs) if cs > 0 else 0.0, 2)
                d_impr += im
                d_clk += ck
                d_cost += cs
                d_rev += rv
                d_ord += od
                if h <= 14:
                    day_pre15_cost += cs
                if 17 <= h <= 22:
                    day_post17_cost += cs
                if od > max_cell["orders"]:
                    max_cell["orders"] = od
                if rv > max_cell["revenue"]:
                    max_cell["revenue"] = rv
                if cs > max_cell["cost"]:
                    max_cell["cost"] = cs
                if rs > max_cell["roas"]:
                    max_cell["roas"] = min(50.0, rs)
                cells.append({
                    "hour": h,
                    "orders": od,
                    "cost": round(cs, 0),
                    "revenue": round(rv, 0),
                    "clicks": ck,
                    "impressions": im,
                    "roas": rs,
                })

            if not d.get("is_today") and day_pre15_cost >= 40000 and day_post17_cost <= 2000:
                early_cutoff_days.append(d["label"])

            top_h = sorted([c for c in cells if c["orders"] > 0], key=lambda c: (-c["orders"], -c["revenue"]))[:3]
            top_h_str = ", ".join(f"{c['hour']:02d}h ({c['orders']})" for c in top_h) if top_h else "-"
            daily_rows.append({
                "date_iso": iso,
                "label": d["label"],
                "is_peak": d["is_peak"],
                "peak_label": d["peak_label"],
                "impressions": d_impr,
                "clicks": d_clk,
                "ctr_pct": round((d_clk / d_impr * 100.0) if d_impr else 0.0, 2),
                "orders": d_ord,
                "cr_pct": round((d_ord / d_clk * 100.0) if d_clk else 0.0, 2),
                "revenue": round(d_rev, 0),
                "cost": round(d_cost, 0),
                "roas": round((d_rev / d_cost) if d_cost else 0.0, 2),
                "cps": round((d_cost / d_ord) if d_ord else 0.0, 0),
                "top_hours": top_h_str,
                "hours": cells,
            })

        # Smart actionable insights (Golden hours, Burning hours, Budget Cutoff, Attribution Lag)
        golden = sorted(
            [x for x in hours_all if x["rating_code"] in ("CHEAP", "GOOD") and x["orders"] > 0],
            key=lambda x: (-x["orders"], -x["roas"]),
        )[:4]
        burning = sorted(
            [x for x in hours_all if x["rating_code"] in ("ZERO_BURN", "EXPENSIVE")],
            key=lambda x: (-x["cost"], x["roas"]),
        )[:4]

        insights: list[dict[str, str]] = []
        if golden:
            g_str = ", ".join(f"{x['hour_label']} (ROAS {x['roas']:.1f}, {x['orders']} đơn, CPS {fmt_vnd(x['cps'])})" for x in golden)
            insights.append({
                "icon": "🟢",
                "tone": "emerald",
                "title": "Khung Giờ Vàng (Hiệu suất tốt nhất)",
                "text": f"Ưu tiên đảm bảo đủ ngân sách chạy mượt qua: {g_str}.",
            })
        if burning:
            b_str = ", ".join(
                f"{x['hour_label']} (chi {fmt_vnd(x['cost'])}, {x['orders']} đơn{', CPS ' + fmt_vnd(x['cps']) if x['orders'] else ''})"
                for x in burning
            )
            insights.append({
                "icon": "🔴",
                "tone": "danger",
                "title": "Khung Giờ Đắt / Đốt Tiền",
                "text": f"Các khung giờ chi phí/đơn cao hoặc 0 đơn: {b_str}.",
            })

        # Early budget cutoff detector
        if not is_shop and len(early_cutoff_days) >= 2:
            insights.append({
                "icon": "⏱️",
                "tone": "warning",
                "title": f"Cảnh báo chạm trần ngân sách sớm ({len(early_cutoff_days)}/{len(daily_rows)} ngày)",
                "text": (
                    f"Camp bị cạn ngân sách từ chiều (0đ trong khung 17h–22h) vào các ngày: {', '.join(early_cutoff_days)}. "
                    "Tránh để ngắt hiển thị giữa ngày rồi mới bơm +30k gây xả gấp; nếu ROAS ≥ 9 & đủ size, hãy nâng nhẹ Daily Limit Budget từ đầu ngày."
                ),
            })

        # Attribution Lag detector (19h-23h high spend, 00h-01h huge ROAS/orders)
        eve_cost = sum(hours_all[h]["cost"] for h in range(19, 24))
        eve_rev = sum(hours_all[h]["revenue"] for h in range(19, 24))
        eve_roas = (eve_rev / eve_cost) if eve_cost > 0 else 0.0
        mid_ord = hours_all[0]["orders"] + hours_all[1]["orders"]
        mid_cost = hours_all[0]["cost"] + hours_all[1]["cost"]
        mid_rev = hours_all[0]["revenue"] + hours_all[1]["revenue"]
        mid_roas = (mid_rev / mid_cost) if mid_cost > 0 else 0.0
        if (
            totals_all["cost"] > 0
            and totals_all["orders"] >= 5
            and (eve_cost / totals_all["cost"]) >= 0.22
            and eve_roas < 6.0
            and (mid_ord / totals_all["orders"]) >= 0.25
            and mid_roas >= 15.0
        ):
            insights.append({
                "icon": "🌙",
                "tone": "info",
                "title": "Phát hiện Độ Trễ Chuyển Đổi (20h–23h → 00h)",
                "text": (
                    f"Khung 19h–23h chi {fmt_vnd(eve_cost)} ({eve_cost / totals_all['cost'] * 100:.0f}% ngân sách, ROAS tức thì {eve_roas:.1f}) "
                    f"nhưng ngay 00h–01h nổ {mid_ord} đơn (ROAS {mid_roas:.1f}) — khách xem & thêm giỏ buổi tối chờ 00h săn mã! Tuyệt đối không cắt sạch ngân sách buổi tối."
                ),
            })

        copy_lines = [
            f"⏰ BÁO CÁO KHUNG GIỜ ADS (24H) — {ent['sku_hint']} ({snapshot.get('date_range', '')})",
            f"Tổng 7 ngày: Chi {fmt_vnd(totals_all['cost'])} | Thu {fmt_vnd(totals_all['revenue'])} | {totals_all['orders']} đơn | ROAS {totals_all['roas']:.2f} | CPS {fmt_vnd(totals_all['cps'])} | CPM {fmt_vnd(totals_all['cpm'])}",
        ]
        for ins in insights:
            copy_lines.append(f"{ins['icon']} {ins['title']}: {ins['text']}")

        ent_rec = {
            "id": eid,
            "campaign_id": ent.get("campaign_id", ""),
            "name": ent["name"],
            "sku_hint": ent["sku_hint"],
            "is_shop": is_shop,
            "is_group": bool(ent.get("is_group")),
            "url": ent.get("url", ""),
            "totals_all": totals_all,
            "totals_no_peak": totals_np,
            "hours_all": hours_all,
            "hours_no_peak": hours_np,
            "daily_rows": daily_rows,
            "max_cell": max_cell,
            "early_cutoff_days": early_cutoff_days,
            "insights": insights,
            "copy_text": "\n".join(copy_lines),
        }
        entities_out.append(ent_rec)
        by_id[eid] = ent_rec

    entities_out.sort(key=lambda x: (0 if x["is_shop"] else 1, -x["totals_all"]["cost"]))
    peak_labels = [d["label"] for d in dates_enriched if d["is_peak"]]

    return {
        "available": True,
        "scanned_at": snapshot.get("scanned_at"),
        "elapsed_sec": snapshot.get("elapsed_sec", 0),
        "date_range": snapshot.get("date_range", ""),
        "days_count": snapshot.get("days_count", len(dates_enriched)),
        "dates": dates_enriched,
        "peak_date_labels": peak_labels,
        "entities": entities_out,
        "by_id": by_id,
    }


def default_pnl_settings(root_dir: Path | None = None) -> dict[str, Any]:
    """Default Generos Shopee operating fee structure (30.6% platform, +3% Live, 1.5% tax, 8% Ads VAT, 5.7k+7k/order)."""
    base = {
        "platform_fee_pct": 30.6,
        "livestream_extra_fee_pct": 3.0,
        "tax_pct": 1.5,
        "ads_vat_pct": 8.0,
        "fixed_order_fee_vnd": 5700.0,
        "packaging_fee_vnd": 7000.0,
        "cogs_mode": "pct_list_price",  # "pct_list_price" | "pct_revenue"
        "cogs_pct": 0.0,
    }
    rd = root_dir or ROOT_DIR
    p = rd / "data" / "sku_list_prices.json"
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8")).get("default_pnl_settings") or {}
            base.update({k: d[k] for k in base if k in d})
        except Exception:
            pass
    return base


def normalize_pnl_settings(raw: dict[str, Any] | None, root_dir: Path | None = None) -> dict[str, Any]:
    base = default_pnl_settings(root_dir)
    if not isinstance(raw, dict):
        return base
    out = dict(base)
    for k in ("platform_fee_pct", "livestream_extra_fee_pct", "tax_pct", "ads_vat_pct", "fixed_order_fee_vnd", "packaging_fee_vnd", "cogs_pct"):
        if k in raw and raw[k] is not None:
            try:
                out[k] = max(0.0, float(raw[k]))
            except (TypeError, ValueError):
                pass
    mode = str(raw.get("cogs_mode") or out["cogs_mode"]).strip()
    out["cogs_mode"] = mode if mode in ("pct_list_price", "pct_revenue") else "pct_list_price"
    return out


def _load_sku_cogs(root_dir: Path) -> tuple[dict[str, float], dict[str, Any]]:
    """Load exact per-SKU COGS (Giá vốn) from data/sku_list_prices.json."""
    p = root_dir / "data" / "sku_list_prices.json"
    if not p.exists():
        return {}, {"count": 0, "updated_at": "", "source": ""}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        prices = {str(k).strip().upper(): float(v) for k, v in (raw.get("prices") or {}).items() if v}
        meta = {
            "count": len(prices),
            "updated_at": str(raw.get("updated_at") or ""),
            "source": "Bảng Giá vốn theo Mã lệnh (77 mã Generos)",
        }
        return prices, meta
    except Exception:
        return {}, {"count": 0, "updated_at": "", "source": ""}


def _lookup_unit_cogs(
    sku_hint: str,
    cogs_map: dict[str, float],
) -> tuple[float, str]:
    """Resolve exact SKU unit COGS (Giá vốn) from the 77-SKU Excel table."""
    su = (sku_hint or "").strip().upper()
    if su:
        if su in cogs_map:
            return cogs_map[su], "Bảng giá vốn (77 mã)"
        if len(su) >= 5:
            for k, v in cogs_map.items():
                if su in k or k in su:
                    return v, "Bảng giá vốn (77 mã)"
    return 0.0, ""


def _compute_campaign_pnl(
    entry: dict[str, Any],
    unit_cogs: float,
    cogs_source: str,
    pnl_cfg: dict[str, Any],
    cogs_map: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Compute MTD & recent 5-7d P&L using exact SKU COGS (Giá vốn), Breakeven ROAS & Incremental Loss."""
    plat_pct = float(pnl_cfg["platform_fee_pct"])
    tax_pct = float(pnl_cfg["tax_pct"])
    fixed_ord = float(pnl_cfg["fixed_order_fee_vnd"])
    pack_ord = float(pnl_cfg["packaging_fee_vnd"])
    fixed_total_per_order = fixed_ord + pack_ord

    # If multi-SKU Group ROAS has no single unit_cogs, estimate weighted unit COGS from its products
    eff_unit_cogs = float(unit_cogs or 0.0)
    eff_source = cogs_source
    if eff_unit_cogs <= 0 and entry.get("kind") == "group_roas" and entry.get("group_products"):
        cm = cogs_map or {}
        entry_units = float(entry.get("units_sold") or entry.get("conversions") or 0.0)
        matched_prods: list[tuple[float, float, float]] = []
        for pr in entry["group_products"]:
            if pr.get("is_split_history"):
                continue
            pr_cogs, _ = _lookup_unit_cogs(pr.get("sku_hint", ""), cm)
            if pr_cogs > 0:
                u = float(pr.get("units_sold") or pr.get("conversions") or 0.0)
                c = float(pr.get("cost") or 0.0)
                matched_prods.append((pr_cogs, u, c))
        sum_u = sum(x[1] for x in matched_prods)
        sum_c = sum(x[2] for x in matched_prods)
        if sum_u > 0 and (entry_units <= 0 or sum_u >= 0.4 * entry_units):
            eff_unit_cogs = round(sum(cg * u for cg, u, _ in matched_prods) / sum_u, 0)
            eff_source = "TB gia quyền đơn nhóm"
        elif sum_c > 0:
            eff_unit_cogs = round(sum(cg * c for cg, _, c in matched_prods) / sum_c, 0)
            eff_source = "TB gia quyền chi phí nhóm"
        elif matched_prods:
            eff_unit_cogs = round(sum(cg for cg, _, _ in matched_prods) / len(matched_prods), 0)
            eff_source = "TB các mã trong nhóm"

    rev = float(entry.get("revenue") or 0.0)
    ads = float(entry.get("cost") or 0.0)
    orders = float(entry.get("conversions") or 0.0)
    units = float(entry.get("units_sold") or 0.0) or orders

    platform_fee = rev * (plat_pct / 100.0)
    tax_fee = rev * (tax_pct / 100.0)
    order_fee = fixed_ord * orders
    packaging_fee = pack_ord * orders
    order_and_pack_fee = order_fee + packaging_fee
    total_operating_fees = platform_fee + tax_fee + order_and_pack_fee

    contrib_before_cogs_and_ads = rev - total_operating_fees
    net_before_cogs = contrib_before_cogs_and_ads - ads
    net_before_cogs_pct = (net_before_cogs / rev * 100.0) if rev > 0 else 0.0

    avg_sell_price = (rev / units) if units > 0 else 0.0
    has_cogs = eff_unit_cogs > 0.0
    cogs_vnd = (eff_unit_cogs * units) if (has_cogs and units > 0) else 0.0

    contrib_before_ads = contrib_before_cogs_and_ads - cogs_vnd
    contrib_margin_before_ads_pct = (contrib_before_ads / rev * 100.0) if rev > 0 else 0.0
    net_profit = contrib_before_ads - ads
    net_profit_pct = (net_profit / rev * 100.0) if rev > 0 else 0.0

    breakeven_roas = None
    if has_cogs and rev > 0:
        m_ratio = contrib_before_ads / rev
        if m_ratio > 0.005:
            breakeven_roas = round(1.0 / m_ratio, 2)

    # Recent ~5-7 day Incremental P&L (catches Mục 4 trap: MTD ROAS looks fine, recent incremental spend loses money!)
    r7 = entry.get("recent_7d")
    recent_pnl = None
    incremental_loss = False
    is_mtd_trap_loss = False
    if r7 and float(r7.get("cost") or 0.0) > 0:
        r_rev = float(r7.get("revenue") or 0.0)
        r_ads = float(r7.get("cost") or 0.0)
        r_ord = float(r7.get("conversions") or 0.0)
        r_units = float(r7.get("units_sold") or 0.0) or r_ord
        r_op_fees = r_rev * ((plat_pct + tax_pct) / 100.0) + fixed_total_per_order * r_ord
        r_net_before_cogs = r_rev - r_op_fees - r_ads
        r_cogs = (eff_unit_cogs * r_units) if (has_cogs and r_units > 0) else 0.0
        r_net_profit = r_net_before_cogs - r_cogs
        incremental_loss = (r_ads >= 100000.0) and ((r_net_profit < 0.0) if has_cogs else (r_net_before_cogs < 0.0))
        is_mtd_trap_loss = incremental_loss and float(entry.get("roas") or 0.0) >= 9.0
        recent_pnl = {
            "revenue": round(r_rev, 0),
            "ads_cost": round(r_ads, 0),
            "operating_fees": round(r_op_fees, 0),
            "cogs_vnd": round(r_cogs, 0),
            "net_before_cogs": round(r_net_before_cogs, 0),
            "net_profit": round(r_net_profit, 0),
            "roas": float(r7.get("roas") or 0.0),
            "incremental_loss": incremental_loss,
            "is_mtd_trap_loss": is_mtd_trap_loss,
        }

    return {
        "unit_cogs": round(eff_unit_cogs, 0),
        "cogs_source": eff_source,
        "avg_sell_price": round(avg_sell_price, 0),
        "platform_fee": round(platform_fee, 0),
        "tax_fee": round(tax_fee, 0),
        "order_fee": round(order_fee, 0),
        "packaging_fee": round(packaging_fee, 0),
        "order_and_pack_fee": round(order_and_pack_fee, 0),
        "total_operating_fees": round(total_operating_fees, 0),
        "ads_cost": round(ads, 0),
        "contrib_before_cogs_and_ads": round(contrib_before_cogs_and_ads, 0),
        "net_before_cogs": round(net_before_cogs, 0),
        "net_before_cogs_pct": round(net_before_cogs_pct, 1),
        "has_cogs": has_cogs,
        "cogs_vnd": round(cogs_vnd, 0),
        "contrib_before_ads": round(contrib_before_ads, 0),
        "contrib_margin_before_ads_pct": round(contrib_margin_before_ads_pct, 1),
        "net_profit": round(net_profit, 0),
        "net_profit_pct": round(net_profit_pct, 1),
        "breakeven_roas": breakeven_roas,
        "recent": recent_pnl,
        "incremental_loss": incremental_loss,
        "is_mtd_trap_loss": is_mtd_trap_loss,
    }


def _compute_shop_pnl(
    ptbh: dict[str, Any] | None,
    total_ads_cost: float,
    pnl_cfg: dict[str, Any],
    cogs_map: dict[str, float],
    cogs_meta: dict[str, Any],
) -> dict[str, Any]:
    """Compute exact Shop-level P&L waterfall (30.6% platform + 3% Live + 1.5% tax + 12.7k/order + Ads + exact SKU COGS)."""
    confirmed = (ptbh or {}).get("summary", {}).get("confirmed", {})
    tc = (ptbh or {}).get("traffic_channels", {})
    shop_rev = float(confirmed.get("revenue") or 0.0)
    shop_orders = float(confirmed.get("orders") or 0.0)
    shop_aov = float(confirmed.get("aov") or 0.0) or ((shop_rev / shop_orders) if shop_orders > 0 else 0.0)
    live_rev = float(tc.get("live_revenue") or 0.0)

    cancelled_orders = float(confirmed.get("cancelled_orders") or 0.0)
    cancelled_revenue = float(confirmed.get("cancelled_revenue") or 0.0)
    returned_orders = float(confirmed.get("returned_orders") or 0.0)
    returned_revenue = float(confirmed.get("returned_revenue") or 0.0)
    ptbh_loss_revenue = cancelled_revenue + returned_revenue
    ptbh_loss_rate_pct = (ptbh_loss_revenue / shop_rev * 100.0) if shop_rev > 0 else 0.0
    shop_net_revenue = max(0.0, shop_rev - ptbh_loss_revenue)
    shop_net_orders = max(0.0, shop_orders - cancelled_orders - returned_orders)

    plat_pct = float(pnl_cfg["platform_fee_pct"])
    live_pct = float(pnl_cfg["livestream_extra_fee_pct"])
    tax_pct = float(pnl_cfg["tax_pct"])
    ads_vat_pct = float(pnl_cfg.get("ads_vat_pct", 8.0))
    fixed_ord = float(pnl_cfg["fixed_order_fee_vnd"])
    pack_ord = float(pnl_cfg["packaging_fee_vnd"])

    ads_vat_fee = total_ads_cost * (ads_vat_pct / 100.0)
    ads_cost_with_vat = total_ads_cost + ads_vat_fee
    real_tacos_pct = (ads_cost_with_vat / shop_net_revenue * 100.0) if shop_net_revenue > 0 else 0.0

    platform_fee = shop_rev * (plat_pct / 100.0)
    livestream_extra_fee = live_rev * (live_pct / 100.0)
    tax_fee = shop_rev * (tax_pct / 100.0)
    fixed_order_fee = shop_orders * fixed_ord
    packaging_fee = shop_orders * pack_ord
    total_operating_fees = platform_fee + livestream_extra_fee + tax_fee + fixed_order_fee + packaging_fee
    effective_fee_pct = (total_operating_fees / shop_rev * 100.0) if shop_rev > 0 else 0.0

    contrib_before_cogs_and_ads = shop_rev - total_operating_fees
    net_before_cogs = contrib_before_cogs_and_ads - total_ads_cost
    net_before_cogs_pct = (net_before_cogs / shop_rev * 100.0) if shop_rev > 0 else 0.0

    # Match exact COGS (Giá vốn) from PTBH confirmed products
    matched_rev = 0.0
    matched_cogs_vnd = 0.0
    matched_skus = 0
    total_skus = 0
    for p in (ptbh or {}).get("products_confirmed", []):
        p_rev = float(p.get("total_revenue") or 0.0)
        p_units = float(p.get("total_units") or p.get("total_orders") or 0.0)
        if p_rev <= 0 and p_units <= 0:
            continue
        total_skus += 1
        unit_cg, _ = _lookup_unit_cogs(p.get("sku_hint", ""), cogs_map)
        if unit_cg > 0 and p_units > 0:
            matched_skus += 1
            matched_rev += p_rev
            matched_cogs_vnd += unit_cg * p_units

    has_cogs = matched_cogs_vnd > 0.0 and matched_rev > 0.0
    if has_cogs:
        cogs_ratio = matched_cogs_vnd / matched_rev
        unmatched_rev = max(0.0, shop_rev - matched_rev)
        estimated_shop_cogs = matched_cogs_vnd + unmatched_rev * cogs_ratio
        cogs_coverage_pct = round(min(100.0, (matched_rev / shop_rev * 100.0) if shop_rev > 0 else 0.0), 1)
    else:
        estimated_shop_cogs = 0.0
        cogs_coverage_pct = 0.0

    contrib_before_ads = contrib_before_cogs_and_ads - estimated_shop_cogs
    contrib_margin_before_ads_pct = (contrib_before_ads / shop_rev * 100.0) if shop_rev > 0 else 0.0
    net_profit = contrib_before_ads - total_ads_cost
    net_profit_pct = (net_profit / shop_rev * 100.0) if shop_rev > 0 else 0.0
    ads_pct_of_shop_rev = (total_ads_cost / shop_rev * 100.0) if shop_rev > 0 else 0.0

    net_ratio = (shop_net_revenue / shop_rev) if shop_rev > 0 else 1.0
    realized_live_rev = live_rev * net_ratio
    realized_operating_fees = (
        shop_net_revenue * (plat_pct / 100.0)
        + realized_live_rev * (live_pct / 100.0)
        + shop_net_revenue * (tax_pct / 100.0)
        + shop_net_orders * (fixed_ord + pack_ord)
    )
    realized_cogs_vnd = estimated_shop_cogs * net_ratio
    realized_net_before_cogs = shop_net_revenue - realized_operating_fees - ads_cost_with_vat
    realized_net_profit = shop_net_revenue - realized_operating_fees - realized_cogs_vnd - ads_cost_with_vat
    realized_net_profit_pct = (realized_net_profit / shop_net_revenue * 100.0) if shop_net_revenue > 0 else 0.0

    # Breakeven ROAS for an incremental Ads order (non-live: 30.6% + 1.5% + 12.7k/order + COGS)
    breakeven_roas_ads = None
    breakeven_acos_pct = None
    if has_cogs and shop_rev > 0:
        non_live_contrib = shop_rev - platform_fee - tax_fee - fixed_order_fee - packaging_fee - estimated_shop_cogs
        m_ads = non_live_contrib / shop_rev
        if m_ads > 0.005:
            breakeven_roas_ads = round(1.0 / m_ads, 2)
            breakeven_acos_pct = round(m_ads * 100.0, 1)

    return {
        "settings": pnl_cfg,
        "cogs_meta": cogs_meta,
        "shop_revenue": round(shop_rev, 0),
        "shop_orders": int(round(shop_orders)),
        "shop_aov": round(shop_aov, 0),
        "live_revenue": round(live_rev, 0),
        "live_share_pct": round((live_rev / shop_rev * 100.0) if shop_rev > 0 else 0.0, 1),
        "platform_fee": round(platform_fee, 0),
        "livestream_extra_fee": round(livestream_extra_fee, 0),
        "tax_fee": round(tax_fee, 0),
        "fixed_order_fee": round(fixed_order_fee, 0),
        "packaging_fee": round(packaging_fee, 0),
        "order_and_pack_fee": round(fixed_order_fee + packaging_fee, 0),
        "total_operating_fees": round(total_operating_fees, 0),
        "effective_fee_pct": round(effective_fee_pct, 2),
        "ads_cost": round(total_ads_cost, 0),
        "ads_vat_pct": round(ads_vat_pct, 2),
        "ads_vat_fee": round(ads_vat_fee, 0),
        "ads_cost_with_vat": round(ads_cost_with_vat, 0),
        "ads_pct_of_shop_rev": round(ads_pct_of_shop_rev, 2),
        "cancelled_orders": int(round(cancelled_orders)),
        "cancelled_revenue": round(cancelled_revenue, 0),
        "returned_orders": int(round(returned_orders)),
        "returned_revenue": round(returned_revenue, 0),
        "ptbh_loss_revenue": round(ptbh_loss_revenue, 0),
        "ptbh_loss_rate_pct": round(ptbh_loss_rate_pct, 2),
        "shop_net_revenue": round(shop_net_revenue, 0),
        "shop_net_orders": int(round(shop_net_orders)),
        "real_tacos_pct": round(real_tacos_pct, 2),
        "realized_operating_fees": round(realized_operating_fees, 0),
        "realized_cogs_vnd": round(realized_cogs_vnd, 0),
        "realized_net_before_cogs": round(realized_net_before_cogs, 0),
        "realized_net_profit": round(realized_net_profit, 0),
        "realized_net_profit_pct": round(realized_net_profit_pct, 1),
        "contrib_before_cogs_and_ads": round(contrib_before_cogs_and_ads, 0),
        "contrib_before_cogs_pct": round((contrib_before_cogs_and_ads / shop_rev * 100.0) if shop_rev > 0 else 0.0, 1),
        "net_before_cogs": round(net_before_cogs, 0),
        "net_before_cogs_pct": round(net_before_cogs_pct, 1),
        "matched_cogs_vnd": round(matched_cogs_vnd, 0),
        "cogs_coverage_pct": cogs_coverage_pct,
        "matched_skus": matched_skus,
        "total_skus": total_skus,
        "has_cogs": has_cogs,
        "cogs_vnd": round(estimated_shop_cogs, 0),
        "cogs_pct_of_rev": round((estimated_shop_cogs / shop_rev * 100.0) if (has_cogs and shop_rev > 0) else 0.0, 1),
        "contrib_before_ads": round(contrib_before_ads, 0),
        "contrib_margin_before_ads_pct": round(contrib_margin_before_ads_pct, 1),
        "net_profit": round(net_profit, 0),
        "net_profit_pct": round(net_profit_pct, 1),
        "breakeven_roas_ads": breakeven_roas_ads,
        "breakeven_acos_pct": breakeven_acos_pct,
    }


def default_budget_plan_december() -> dict[str, Any]:
    """Exact 31-day December 37.000.000đ budget plan + 300tr monthly / 12tr daily revenue KPI."""
    peaks = {
        11: 3000000,
        14: 1600000,
        20: 1500000,
        21: 1500000,
        22: 1200000,
        23: 1000000,
        31: 2000000,
    }
    actuals = {
        1: 872080,
        2: 500000,
        3: 537668,
        4: 681617,
        5: 1074393,
        6: 995552,
        7: 1050259,
        8: 1023228,
    }
    days = []
    for d in range(1, 32):
        days.append({
            "day": d,
            "allocated": peaks.get(d, 1050000),
            "actual": actuals.get(d, None),
            "is_peak": d in peaks,
            "note": "Ngày Sale Đỏ" if d in peaks else "",
        })
    return {
        "month": 12,
        "year": 2026,
        "monthly_revenue_target": 300000000,
        "daily_revenue_target": 12000000,
        "monthly_ads_budget": 37000000,
        "target_roas": 9.0,
        "stretch_roas": 10.0,
        "days": days,
    }


def _find_returns_file(cfg: dict[str, Any]) -> Path | None:
    dl_root = get_download_root(ROOT_DIR, cfg)
    for folder in ("tồn kho hoàn hủy", "cập nhật xuất hóa đơn"):
        d = dl_root / folder
        if d.exists():
            files = sorted(d.glob("Order.all.*.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True)
            if files:
                return files[0]
    bundled = ROOT_DIR / "data" / "Order.all.latest.xlsx"
    return bundled if bundled.exists() else None


def _find_inventory_file(cfg: dict[str, Any]) -> Path | None:
    dl_root = get_download_root(ROOT_DIR, cfg)
    candidates: list[Path] = []
    for folder in ("tồn kho hoàn hủy", "tên sản phẩm", "."):
        d = dl_root / folder if folder != "." else dl_root
        if d.exists():
            candidates.extend(d.glob("ton_kho_*.xlsx"))
            candidates.extend(d.glob("mass_update_sales_info*.xlsx"))
    if candidates:
        candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return candidates[0]
    bundled = ROOT_DIR / "data" / "inventory_latest.xlsx"
    return bundled if bundled.exists() else None


def _compute_delta_24h(
    cfg: dict[str, Any],
    tag: str,
    overview: dict[str, Any] | None,
    ptbh: dict[str, Any] | None,
    available_tags: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compare selected tag against the most recent earlier tag with the same period start date."""
    cur_month = int(tag[2:4])
    cur_day = int(tag[:2])
    same_month_earlier = [
        t for t in available_tags if t["month"] == cur_month and t["day"] < cur_day
    ]
    if not same_month_earlier or not overview:
        return {
            "available": False,
            "prev_tag": None,
            "message": f"Chưa có bộ file MTD ngày trước {cur_day:02d}/{cur_month:02d}. Từ ngày {cur_day + 1:02d}/{cur_month:02d} khi tải bộ mới, tool tự động trừ ({cur_day + 1:02d}{cur_month:02d} - {tag}) để tách ROAS riêng 24h!",
            "by_campaign": {},
        }

    prev_tag = same_month_earlier[0]["tag"]
    prev_files = locate_files(cfg, prev_tag)
    if not prev_files["overview_file"]:
        return {"available": False, "prev_tag": prev_tag, "message": "Thiếu file tổng quan ngày trước.", "by_campaign": {}}

    prev_ov = parse_ads_overview_csv(prev_files["overview_file"])
    cur_range = overview.get("meta", {}).get("Khoảng thời gian", "")
    prev_range = prev_ov.get("meta", {}).get("Khoảng thời gian", "")
    cur_start = cur_range.split("-")[0].strip() if "-" in cur_range else ""
    prev_start = prev_range.split("-")[0].strip() if "-" in prev_range else ""
    if cur_start and prev_start and cur_start != prev_start:
        return {
            "available": False,
            "prev_tag": prev_tag,
            "message": f"Không cùng ngày bắt đầu ({prev_range} vs {cur_range}) nên không trừ trực tiếp.",
            "by_campaign": {},
        }

    prev_map = {
        f"{c['campaign_name'].lower()}||{c.get('bid_method', '')}": c
        for c in prev_ov.get("campaigns", [])
    }
    by_camp: dict[str, dict[str, Any]] = {}
    tot_cost = tot_rev = tot_conv = tot_clicks = 0.0

    for c in overview.get("campaigns", []):
        if c["status"] == "Đã dừng" and c["cost"] == 0:
            continue
        ckey = f"{c['campaign_name'].lower()}||{c.get('bid_method', '')}"
        p = prev_map.get(ckey)
        dcost = max(0.0, c["cost"] - (p["cost"] if p else 0.0))
        drev = max(0.0, c["revenue"] - (p["revenue"] if p else 0.0))
        dconv = max(0.0, c["conversions"] - (p["conversions"] if p else 0.0))
        dclicks = max(0.0, c["clicks"] - (p["clicks"] if p else 0.0))
        tot_cost += dcost
        tot_rev += drev
        tot_conv += dconv
        tot_clicks += dclicks
        by_camp[ckey] = {
            "cost": dcost,
            "revenue": drev,
            "conversions": dconv,
            "clicks": dclicks,
            "roas": round((drev / dcost) if dcost else 0.0, 2),
            "cpc": round((dcost / dclicks) if dclicks else 0.0, 0),
        }

    shop_rev_delta = 0.0
    if ptbh and prev_files["ptbh_file"]:
        prev_ptbh = parse_ptbh_xlsx(prev_files["ptbh_file"])
        cur_sr = ptbh.get("summary", {}).get("confirmed", {}).get("revenue", 0.0)
        prev_sr = prev_ptbh.get("summary", {}).get("confirmed", {}).get("revenue", 0.0)
        shop_rev_delta = max(0.0, cur_sr - prev_sr)

    return {
        "available": True,
        "prev_tag": prev_tag,
        "label": f"{tag[:2]}/{tag[2:]} − {prev_tag[:2]}/{prev_tag[2:]}",
        "ads_cost": tot_cost,
        "ads_revenue": tot_rev,
        "ads_orders": tot_conv,
        "ads_roas": round((tot_rev / tot_cost) if tot_cost else 0.0, 2),
        "shop_revenue": shop_rev_delta,
        "by_campaign": by_camp,
    }


def _compute_recent_window(
    cfg: dict[str, Any],
    tag: str,
    overview: dict[str, Any] | None,
    ptbh: dict[str, Any] | None,
    available_tags: list[dict[str, Any]],
    target_days: int = 7,
) -> dict[str, Any]:
    """Isolate the most recent ~7-day rolling window (up to 7 days, min 3 days) from MTD snapshots."""
    cur_month = int(tag[2:4])
    cur_day = int(tag[:2])
    same_month_earlier = [
        t for t in available_tags if t["month"] == cur_month and t["day"] < cur_day
    ]
    if not same_month_earlier or not overview:
        return {
            "available": False,
            "days_span": 0,
            "base_tag": None,
            "label": "Chưa đủ dữ liệu tuần gần nhất",
            "message": "Cần thêm dữ liệu lịch sử tối thiểu 3 ngày cùng tháng để tách hiệu quả 1 tuần gần nhất.",
            "by_campaign": {},
        }

    cur_range = overview.get("meta", {}).get("Khoảng thời gian", "")
    cur_start = cur_range.split("-")[0].strip() if "-" in cur_range else ""

    candidates: list[tuple[int, dict[str, Any], dict[str, Any], dict[str, Any]]] = []
    for t in same_month_earlier:
        span = cur_day - t["day"]
        prev_files = locate_files(cfg, t["tag"])
        if not prev_files["overview_file"]:
            continue
        prev_ov = parse_ads_overview_csv(prev_files["overview_file"])
        prev_range = prev_ov.get("meta", {}).get("Khoảng thời gian", "")
        prev_start = prev_range.split("-")[0].strip() if "-" in prev_range else ""
        if cur_start and prev_start and cur_start != prev_start:
            continue
        candidates.append((span, t, prev_ov, prev_files))

    if not candidates:
        return {
            "available": False,
            "days_span": 0,
            "base_tag": None,
            "label": "Chưa đủ dữ liệu tuần gần nhất",
            "message": "Không có file lịch sử cùng ngày bắt đầu để tách 1 tuần gần nhất.",
            "by_campaign": {},
        }

    # Prefer span closest to 7 days (favoring <= 8 days if available)
    in_band = [x for x in candidates if x[0] <= 8]
    pool = in_band if in_band else candidates
    span, best_tag_info, prev_ov, prev_files = min(pool, key=lambda x: (abs(x[0] - target_days), x[0]))
    base_tag = best_tag_info["tag"]

    prev_map = {
        f"{c['campaign_name'].lower()}||{c.get('bid_method', '')}": c
        for c in prev_ov.get("campaigns", [])
    }
    by_camp: dict[str, dict[str, Any]] = {}
    tot_cost = tot_rev = tot_conv = tot_clicks = 0.0

    for c in overview.get("campaigns", []):
        if c["status"] == "Đã dừng" and c["cost"] == 0:
            continue
        ckey = f"{c['campaign_name'].lower()}||{c.get('bid_method', '')}"
        p = prev_map.get(ckey)
        dcost = max(0.0, c["cost"] - (p["cost"] if p else 0.0))
        drev = max(0.0, c["revenue"] - (p["revenue"] if p else 0.0))
        dconv = max(0.0, c["conversions"] - (p["conversions"] if p else 0.0))
        dunits = max(0.0, c.get("units_sold", 0.0) - (p.get("units_sold", 0.0) if p else 0.0))
        dclicks = max(0.0, c["clicks"] - (p["clicks"] if p else 0.0))
        dimpr = max(0.0, c["impressions"] - (p["impressions"] if p else 0.0))
        tot_cost += dcost
        tot_rev += drev
        tot_conv += dconv
        tot_clicks += dclicks
        by_camp[ckey] = {
            "cost": dcost,
            "revenue": drev,
            "conversions": dconv,
            "units_sold": dunits,
            "clicks": dclicks,
            "impressions": dimpr,
            "roas": round((drev / dcost) if dcost else 0.0, 2),
            "acos_pct": round((dcost / drev * 100.0) if drev else 0.0, 2),
            "cpc": round((dcost / dclicks) if dclicks else 0.0, 0),
            "ctr_pct": round((dclicks / dimpr * 100.0) if dimpr else 0.0, 2),
            "cr_pct": round((dconv / dclicks * 100.0) if dclicks else 0.0, 2),
            "is_new_in_window": p is None,
        }

    shop_rev_delta = 0.0
    if ptbh and prev_files["ptbh_file"]:
        prev_ptbh = parse_ptbh_xlsx(prev_files["ptbh_file"])
        cur_sr = ptbh.get("summary", {}).get("confirmed", {}).get("revenue", 0.0)
        prev_sr = prev_ptbh.get("summary", {}).get("confirmed", {}).get("revenue", 0.0)
        shop_rev_delta = max(0.0, cur_sr - prev_sr)

    short_range = f"{base_tag[:2]}/{base_tag[2:]} → {tag[:2]}/{tag[2:]}"
    return {
        "available": True,
        "reliable_for_alerts": span >= 3,
        "days_span": span,
        "base_tag": base_tag,
        "short_range": short_range,
        "label": f"{span} ngày gần nhất ({short_range})",
        "ads_cost": tot_cost,
        "ads_revenue": tot_rev,
        "ads_orders": tot_conv,
        "ads_roas": round((tot_rev / tot_cost) if tot_cost else 0.0, 2),
        "ads_acos_pct": round((tot_cost / tot_rev * 100.0) if tot_rev else 0.0, 2),
        "shop_revenue": shop_rev_delta,
        "by_campaign": by_camp,
    }


def _classify_recent_trend(
    camp: dict[str, Any],
    recent: dict[str, Any] | None,
    days_span: int,
    short_range: str,
    target_roas: float = 9.0,
) -> dict[str, Any]:
    """Compare recent ~7-day window against cumulative MTD to catch illusion winners and real drop-offs."""
    if not camp.get("is_effectively_active"):
        return {
            "status": "INACTIVE",
            "is_warning": False,
            "is_severe": False,
            "tone": "slate",
            "badge": "Tạm dừng",
            "summary": "",
        }
    if not recent or days_span < 3:
        return {
            "status": "WATCH_RECENT",
            "is_warning": False,
            "is_severe": False,
            "tone": "slate",
            "badge": "Chưa đủ 3 ngày",
            "summary": "",
        }

    rc = float(recent.get("cost") or 0.0)
    ro = float(recent.get("conversions") or 0.0)
    r_roas = float(recent.get("roas") or 0.0)
    m_roas = float(camp.get("roas") or 0.0)

    if rc >= 100000 and ro == 0:
        return {
            "status": "DEAD_RECENT",
            "is_warning": True,
            "is_severe": True,
            "tone": "danger",
            "badge": f"🔥 0 đơn ({days_span} ngày qua)",
            "summary": (
                f"Cảnh báo ảo MTD: Tổng tháng ROAS {m_roas:.2f} nhưng {days_span} ngày gần nhất ({short_range}) "
                f"đốt {fmt_vnd(rc)} với 0 ĐƠN!"
            ),
        }

    if rc >= 120000 and r_roas < 5.0:
        return {
            "status": "CRASH_RECENT",
            "is_warning": True,
            "is_severe": True,
            "tone": "danger",
            "badge": f"🚨 Tụt nặng ({r_roas:.2f})",
            "summary": (
                f"{days_span} ngày gần nhất ({short_range}) chi {fmt_vnd(rc)}, "
                f"ROAS tụt chỉ còn {r_roas:.2f} (< 5.0, tổng tháng {m_roas:.2f})."
            ),
        }

    if rc >= 150000 and 5.0 <= r_roas < 8.5 and (m_roas >= target_roas or (m_roas - r_roas) >= 2.0):
        return {
            "status": "SLIPPING_RECENT",
            "is_warning": True,
            "is_severe": False,
            "tone": "warning",
            "badge": f"📉 Tụt < 9 ({r_roas:.2f})",
            "summary": (
                f"Tổng tháng nhìn đạt KPI ({m_roas:.2f}) nhưng {days_span} ngày gần nhất ({short_range}) "
                f"chi {fmt_vnd(rc)}, ROAS đã tụt xuống {r_roas:.2f} (< 9.0)."
            ),
        }

    if rc >= 150000 and r_roas >= 12.0:
        return {
            "status": "HOT_RECENT",
            "is_warning": False,
            "is_severe": False,
            "tone": "emerald",
            "badge": f"⚡ Đỉnh tuần ({r_roas:.2f})",
            "summary": f"{days_span} ngày gần nhất ({short_range}) chạy rất khỏe: ROAS {r_roas:.2f} ({int(ro)} đơn).",
        }

    if rc >= 100000 and r_roas >= target_roas and m_roas < target_roas:
        return {
            "status": "RECOVERING_RECENT",
            "is_warning": False,
            "is_severe": False,
            "tone": "success",
            "badge": f"📈 Đang hồi ({r_roas:.2f})",
            "summary": f"Tổng tháng còn {m_roas:.2f} nhưng {days_span} ngày gần nhất ({short_range}) đã hồi đạt ROAS {r_roas:.2f} (≥ 9.0).",
        }

    if rc >= 100000 and r_roas >= target_roas:
        return {
            "status": "HEALTHY_RECENT",
            "is_warning": False,
            "is_severe": False,
            "tone": "success",
            "badge": f"✓ Đạt KPI ({r_roas:.2f})",
            "summary": f"Phong độ {days_span} ngày gần nhất ổn định ở ROAS {r_roas:.2f}.",
        }

    return {
        "status": "WATCH_RECENT",
        "is_warning": False,
        "is_severe": False,
        "tone": "slate",
        "badge": f"Tuần: {r_roas:.2f}" if rc > 0 else "Chưa chi",
        "summary": "",
    }


def _compute_intraday_pace(
    pace_and_budget: dict[str, Any],
    delta_24h: dict[str, Any],
    campaigns: list[dict[str, Any]],
    report_generated_at: str,
    tag: str,
) -> dict[str, Any]:
    """Monitor intraday Sale Day spend pace & audit where recent budget is actually burning."""
    cur_day = int(tag[:2])
    cur_month = int(tag[2:4])
    today_row = next((d for d in pace_and_budget.get("days", []) if int(d["day"]) == cur_day), None)
    today_alloc = float(today_row["allocated"]) if today_row else 1050000.0
    is_peak_today = bool(today_row.get("is_peak")) if today_row else False
    today_est = float(pace_and_budget.get("today_estimated_spend") or 0.0)
    today_pct = round((today_est / today_alloc * 100.0) if today_alloc else 0.0, 1)

    # Parse export hour (e.g. "14/12/2026 08:37" -> 8.6h); fallback to current local hour if viewing today
    now_dt = datetime.now()
    rep_hour = float(now_dt.hour) + now_dt.minute / 60.0
    m_hr = re.search(r"(\d{1,2}):(\d{2})", report_generated_at or "")
    if m_hr:
        rep_hour = int(m_hr.group(1)) + int(m_hr.group(2)) / 60.0
    elif now_dt.day != cur_day or now_dt.month != cur_month:
        rep_hour = 24.0

    # Realistic Shopee e-commerce cumulative hourly spend curve (peaks 12h & 20h-23h)
    curve = [(0, 0.0), (6, 8.0), (9, 22.0), (12, 42.0), (15, 58.0), (18, 72.0), (21, 90.0), (24, 100.0)]
    expected_pct = 100.0
    for i in range(len(curve) - 1):
        h0, p0 = curve[i]
        h1, p1 = curve[i + 1]
        if h0 <= rep_hour <= h1:
            expected_pct = p0 + (p1 - p0) * ((rep_hour - h0) / max(0.1, h1 - h0))
            break
    expected_pct = round(expected_pct, 1)

    # Audit recent (delta_24h) spend distribution across active campaigns
    winner_spend = opt_spend = bleed_spend = 0.0
    bleed_camps: list[dict[str, Any]] = []
    scale_targets: list[dict[str, Any]] = []

    for c in campaigns:
        if not c.get("is_effectively_active"):
            continue
        d24 = c.get("delta_24h")
        d_cost = float(d24["cost"]) if d24 else 0.0
        d_roas = float(d24["roas"]) if d24 else 0.0
        d_conv = float(d24["conversions"]) if d24 else 0.0
        rt = c.get("recent_trend") or {}
        inv = c.get("inventory")
        short_lbl = c.get("sku_hint") or c["campaign_name"][:30]

        is_bleed = False
        bleed_reason = ""
        if inv and inv.get("is_severe"):
            is_bleed = True
            bleed_reason = f"{inv['badge']} (chi {fmt_vnd(d_cost)}, ROAS gần nhất {d_roas:.2f})"
        elif rt.get("is_severe"):
            is_bleed = True
            bleed_reason = f"{rt['badge']} (chi {fmt_vnd(d_cost)}, ROAS gần nhất {d_roas:.2f})"
        elif d_cost >= 40000 and d_roas < 5.0:
            is_bleed = True
            bleed_reason = f"Đốt {fmt_vnd(d_cost)} ({int(d_conv)} đơn, ROAS gần nhất {d_roas:.2f} < 5)"

        if d_cost > 0:
            if is_bleed:
                bleed_spend += d_cost
                bleed_camps.append({
                    "id": c["id"],
                    "target": short_lbl,
                    "campaign_name": c["campaign_name"],
                    "shopee_url": c.get("shopee_url", ""),
                    "d24_cost": d_cost,
                    "d24_roas": d_roas,
                    "d24_conv": d_conv,
                    "mtd_roas": c["roas"],
                    "reason": bleed_reason,
                })
            elif d_roas >= 9.0 or (c["roas"] >= 9.0 and d_roas >= 8.0):
                winner_spend += d_cost
            else:
                opt_spend += d_cost

        # Healthy scale targets (not bleed, not severe stock, MTD >= 9 and recent not slipping)
        if (
            not is_bleed
            and c["roas"] >= 9.0
            and c["conversions"] >= 2
            and rt.get("status") not in ("SLIPPING_RECENT", "DEAD_RECENT", "CRASH_RECENT")
            and not (c.get("camp_note") or {}).get("low_stock")
        ):
            r7 = c.get("recent_7d")
            scale_targets.append({
                "id": c["id"],
                "target": short_lbl,
                "shopee_url": c.get("shopee_url", ""),
                "mtd_roas": c["roas"],
                "recent_roas": r7["roas"] if r7 and r7.get("cost", 0) >= 100000 else c["roas"],
                "d24_cost": d_cost,
                "d24_roas": d_roas,
            })

    bleed_camps.sort(key=lambda x: -x["d24_cost"])
    scale_targets.sort(key=lambda x: -x["recent_roas"])
    tot_recent = winner_spend + opt_spend + bleed_spend
    winner_pct = round((winner_spend / tot_recent * 100.0) if tot_recent else 0.0, 1)
    opt_pct = round((opt_spend / tot_recent * 100.0) if tot_recent else 0.0, 1)
    bleed_pct = round((bleed_spend / tot_recent * 100.0) if tot_recent else 0.0, 1)

    if bleed_pct >= 25.0:
        pace_status, pace_tone = "BLEED_ALERT", "danger"
        pace_label = f"🚨 {bleed_pct:.0f}% chi tiêu gần nhất rơi vào camp đốt tiền / lẻ size!"
    elif is_peak_today and rep_hour >= 11 and today_pct < expected_pct * 0.65:
        pace_status, pace_tone = "UNDER_PACING", "warning"
        pace_label = f"🐢 Ngày Sale Đỏ đang cắn chậm ({today_pct:.0f}% vs chuẩn {expected_pct:.0f}% lúc {int(rep_hour)}h)"
    elif today_pct > max(125.0, expected_pct * 1.35):
        pace_status, pace_tone = "OVER_PACING", "warning"
        pace_label = f"⚡ Đang cắn nhanh ({today_pct:.0f}% ngân sách ngày lúc {int(rep_hour)}h — coi chừng hết sớm trước 20h)"
    else:
        pace_status, pace_tone = "ON_TRACK", "success"
        pace_label = f"✓ Tốc độ chi tiêu ngày {cur_day:02d}/{cur_month:02d} ổn định"

    top_bleed_names = ", ".join(b["target"] for b in bleed_camps[:3])
    top_scale_names = ", ".join(s["target"] for s in scale_targets[:3])
    if bleed_camps and scale_targets:
        pace_advice = (
            f"Hãm/tắt ngay nhóm đang ăn ngân sách kém hiệu quả ({top_bleed_names} — chiếm {fmt_vnd(bleed_spend)} / {bleed_pct:.0f}%) "
            f"và dồn ngân sách sang các camp đang thắng KPI ({top_scale_names})."
        )
    elif is_peak_today:
        pace_advice = (
            f"Hôm nay là Ngày Sale Đỏ (ngân sách {fmt_vnd(today_alloc)}). "
            + (f"Ưu tiên giữ ngân sách mở rộng cho {top_scale_names} trong khung giờ vàng 12h–14h & 20h–23h." if top_scale_names else "Theo dõi sát ROAS giữa ngày để tránh đốt vào camp < 9.")
        )
    else:
        pace_advice = "Tỷ trọng chi tiêu phân bổ hợp lý; tiếp tục giữ ưu tiên cho các camp ROAS ≥ 9 cả tháng lẫn tuần gần nhất."

    return {
        "day": cur_day,
        "month": cur_month,
        "is_peak_today": is_peak_today,
        "today_allocated": today_alloc,
        "today_estimated_spend": today_est,
        "today_used_pct": today_pct,
        "remaining_today": max(0.0, today_alloc - today_est),
        "report_hour": round(rep_hour, 1),
        "expected_pct_by_hour": expected_pct,
        "delta_label": delta_24h.get("label", "Gần nhất") if delta_24h.get("available") else "Chưa tách 24h",
        "total_recent_spend": tot_recent,
        "winner_spend": winner_spend,
        "winner_pct": winner_pct,
        "optimize_spend": opt_spend,
        "optimize_pct": opt_pct,
        "bleed_spend": bleed_spend,
        "bleed_pct": bleed_pct,
        "pace_status": pace_status,
        "pace_tone": pace_tone,
        "pace_label": pace_label,
        "pace_advice": pace_advice,
        "bleed_campaigns": bleed_camps[:6],
        "scale_targets": scale_targets[:5],
    }


def _enrich_changelog_impact(
    cfg: dict[str, Any],
    changelog: list[dict[str, Any]],
    available_tags: list[dict[str, Any]],
    current_tag: str,
) -> list[dict[str, Any]]:
    """Score every Care Ads changelog entry with automatic Before vs After (ROAS/CTR/CR/CPC) metrics."""
    if not changelog:
        return []
    cur_month = int(current_tag[2:4])
    same_month_tags = sorted(
        [t for t in available_tags if t["month"] == cur_month],
        key=lambda t: t["day"],
    )

    # Load all same-month MTD snapshots sharing the same period start date (cached once per request)
    snaps_by_day: dict[int, list[dict[str, Any]]] = {}
    ref_start = ""
    for t in same_month_tags:
        f = locate_files(cfg, t["tag"])
        if not f["overview_file"]:
            continue
        ov = parse_ads_overview_csv(f["overview_file"])
        rng = ov.get("meta", {}).get("Khoảng thời gian", "")
        st = rng.split("-")[0].strip() if "-" in rng else ""
        if not ref_start and st:
            ref_start = st
        if ref_start and st and st != ref_start:
            continue
        snaps_by_day[t["day"]] = ov.get("campaigns", [])

    avail_days = sorted(snaps_by_day.keys())

    def _find_matching_camp_keys(target: str, note: str, base_day: int) -> list[tuple[str, str]]:
        tgt_low = (target or "").strip().lower()
        note_low = (note or "").strip().lower()
        if not tgt_low or any(skip in tgt_low for skip in ("shop+", "tin nhắn", "bỏ giỏ", "cskh")):
            return []

        # Extract potential SKU tokens like 26370mf, mf060125001, 23341mf, 24352, 26375
        sku_tokens = [
            tok.lower()
            for tok in re.findall(r"[A-Za-z0-9]{5,}", target)
            if any(ch.isdigit() for ch in tok)
        ]

        # Collect candidate (name_low, bid_method) keys from base_day & latest day
        pool_days = [base_day] + ([avail_days[-1]] if avail_days and avail_days[-1] != base_day else [])
        cand_map: dict[tuple[str, str], dict[str, Any]] = {}
        for d in pool_days:
            for c in snaps_by_day.get(d, []):
                cn = c["campaign_name"].lower()
                sk = (c.get("sku_hint") or "").lower()
                matched = False
                if tgt_low == cn or tgt_low == sk:
                    matched = True
                elif len(tgt_low) >= 5 and (tgt_low in cn or cn in tgt_low):
                    matched = True
                elif sku_tokens and any(tok in cn or tok in sk for tok in sku_tokens):
                    matched = True
                if matched:
                    key = (cn, c.get("bid_method", ""))
                    if key not in cand_map or c["cost"] > cand_map[key]["cost"]:
                        cand_map[key] = c

        if not cand_map:
            return []
        if len(cand_map) == 1:
            return list(cand_map.keys())

        # Multiple campaigns for same SKU (e.g. Manual vs ROAS Auto): disambiguate cleanly!
        want_roas = "roas tự động" in note_low or "tối đa doanh thu" in note_low
        want_manual = any(k in note_low for k in ("từ khóa", "chính xác", "mở rộng", "tìm kiếm", "khám phá", "bid"))
        if want_roas:
            roas_keys = [k for k in cand_map if k[1] != "Giá thầu Thủ công"]
            if roas_keys:
                return roas_keys
        if want_manual:
            man_keys = [k for k in cand_map if k[1] == "Giá thầu Thủ công"]
            if man_keys:
                return man_keys

        # Otherwise prefer the campaign that actually spent after base_day (or active one)
        latest_day = avail_days[-1]
        base_costs = {(c["campaign_name"].lower(), c.get("bid_method", "")): c["cost"] for c in snaps_by_day.get(base_day, [])}
        lat_costs = {(c["campaign_name"].lower(), c.get("bid_method", "")): c["cost"] for c in snaps_by_day.get(latest_day, [])}
        best_key = max(
            cand_map.keys(),
            key=lambda k: (
                max(0.0, lat_costs.get(k, 0.0) - base_costs.get(k, 0.0)) > 0,
                cand_map[k].get("status") == "Đang diễn ra",
                lat_costs.get(k, 0.0),
            ),
        )
        return [best_key]

    def _agg_day(day: int, keys: list[tuple[str, str]]) -> dict[str, float]:
        tot = {"cost": 0.0, "revenue": 0.0, "conversions": 0.0, "clicks": 0.0, "impressions": 0.0}
        key_set = set(keys)
        for c in snaps_by_day.get(day, []):
            if (c["campaign_name"].lower(), c.get("bid_method", "")) in key_set:
                tot["cost"] += c["cost"]
                tot["revenue"] += c["revenue"]
                tot["conversions"] += c["conversions"]
                tot["clicks"] += c["clicks"]
                tot["impressions"] += c["impressions"]
        return tot

    def _sub(hi: dict[str, float], lo: dict[str, float] | None) -> dict[str, float]:
        lo = lo or {"cost": 0.0, "revenue": 0.0, "conversions": 0.0, "clicks": 0.0, "impressions": 0.0}
        cost = max(0.0, hi["cost"] - lo["cost"])
        rev = max(0.0, hi["revenue"] - lo["revenue"])
        conv = max(0.0, hi["conversions"] - lo["conversions"])
        clicks = max(0.0, hi["clicks"] - lo["clicks"])
        impr = max(0.0, hi["impressions"] - lo["impressions"])
        return {
            "cost": cost,
            "revenue": rev,
            "conversions": conv,
            "clicks": clicks,
            "impressions": impr,
            "roas": round((rev / cost) if cost else 0.0, 2),
            "ctr_pct": round((clicks / impr * 100.0) if impr else 0.0, 2),
            "cr_pct": round((conv / clicks * 100.0) if clicks else 0.0, 2),
            "cpc": round((cost / clicks) if clicks else 0.0, 0),
        }

    enriched: list[dict[str, Any]] = []
    for item in changelog:
        rec = dict(item)
        if not avail_days:
            enriched.append(rec)
            continue

        m_dt = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(item.get("date") or "").strip())
        if not m_dt:
            enriched.append(rec)
            continue
        log_day, log_month = int(m_dt.group(1)), int(m_dt.group(2))
        if log_month != cur_month:
            enriched.append(rec)
            continue

        # Pick base_day: closest available day <= log_day, else earliest available day
        le_days = [d for d in avail_days if d <= log_day]
        base_day = le_days[-1] if le_days else avail_days[0]

        keys = _find_matching_camp_keys(item.get("target", ""), item.get("note", ""), base_day)
        if not keys:
            enriched.append(rec)
            continue

        # Pick pre_day (~3 days before base_day if available) & after_day (latest > base_day up to +5 days)
        pre_cands = [d for d in avail_days if d < base_day]
        pre_day = min(pre_cands, key=lambda d: abs((base_day - d) - 3)) if pre_cands else None
        after_cands = [d for d in avail_days if d > base_day and (d - base_day) <= 5]
        after_day = after_cands[-1] if after_cands else (avail_days[-1] if avail_days[-1] > base_day else None)

        before_m = _sub(_agg_day(base_day, keys), _agg_day(pre_day, keys) if pre_day else None)
        before_label = f"{pre_day:02d}/{cur_month:02d}→{base_day:02d}/{cur_month:02d}" if pre_day else f"01/{cur_month:02d}→{base_day:02d}/{cur_month:02d}"

        if after_day is None:
            rec["impact"] = {
                "status": "PENDING",
                "tone": "slate",
                "badge": f"⏳ Chờ dữ liệu sau {base_day:02d}/{cur_month:02d}",
                "before_label": before_label,
                "after_label": "",
                "before": before_m,
                "after": None,
                "roas_delta": None,
            }
            enriched.append(rec)
            continue

        after_m = _sub(_agg_day(after_day, keys), _agg_day(base_day, keys))
        span_after = after_day - base_day
        after_label = f"{base_day:02d}/{cur_month:02d}→{after_day:02d}/{cur_month:02d} ({span_after} ngày)"
        roas_delta = round(after_m["roas"] - before_m["roas"], 2)
        ctype = (item.get("change_type") or "").lower()

        if after_m["cost"] <= 0:
            st, tone = "PAUSED_AFTER", "slate"
            badge = f"⏸️ Đã dừng (0đ trong {span_after} ngày sau)"
        elif (
            roas_delta >= 1.0
            or (before_m["roas"] < 9.0 and after_m["roas"] >= 9.0)
            or ("ảnh bìa" in ctype and before_m["ctr_pct"] > 0 and after_m["ctr_pct"] >= before_m["ctr_pct"] * 1.15 and roas_delta >= -0.5)
        ):
            st, tone = "IMPROVED", "emerald" if after_m["roas"] >= 9.0 else "success"
            badge = f"🟢 Hiệu quả tăng ({'+' if roas_delta >= 0 else ''}{roas_delta:.2f} ROAS)"
        elif after_m["cost"] >= 60000 and (roas_delta <= -1.5 or (after_m["conversions"] == 0 and after_m["cost"] >= 100000)):
            st, tone = "WORSENED", "danger"
            badge = f"🔴 Hiệu quả giảm ({roas_delta:.2f} ROAS)"
        else:
            st, tone = "FLAT", "warning"
            badge = f"🟡 Chưa đổi rõ ({'+' if roas_delta >= 0 else ''}{roas_delta:.2f} ROAS)"

        rec["impact"] = {
            "status": st,
            "tone": tone,
            "badge": badge,
            "before_label": before_label,
            "after_label": after_label,
            "before": before_m,
            "after": after_m,
            "roas_delta": roas_delta,
        }
        enriched.append(rec)

    return enriched


def compute_pace_and_budget(
    budget_plan: dict[str, Any],
    tag: str,
    shop_rev: float,
    ads_cost: float,
    ads_roas: float,
    ads_acos_pct: float,
    ads_vat_pct: float = 8.0,
) -> dict[str, Any]:
    """Compute 300tr monthly revenue pace + 37tr editable budget utilization & surplus."""
    cur_day = int(tag[:2])
    days = budget_plan.get("days", [])
    days_in_month = len(days) or 31
    days_remaining = max(1, days_in_month - cur_day)

    rev_target = float(budget_plan.get("monthly_revenue_target", 300000000))
    daily_rev_target = float(budget_plan.get("daily_revenue_target", 12000000))
    monthly_budget = float(budget_plan.get("monthly_ads_budget", 37000000))
    target_roas = float(budget_plan.get("target_roas", 9.0))
    stretch_roas = float(budget_plan.get("stretch_roas", 10.0))

    avg_daily_rev = (shop_rev / cur_day) if cur_day > 0 else 0.0
    rev_remaining = max(0.0, rev_target - shop_rev)
    needed_daily_rev = rev_remaining / days_remaining
    projected_month_rev = avg_daily_rev * days_in_month
    rev_progress_pct = round((shop_rev / rev_target * 100.0) if rev_target else 0.0, 1)
    expected_progress_pct = round((cur_day / days_in_month * 100.0), 1)

    sum_allocated = sum(float(d.get("allocated") or 0) for d in days)
    logged_prior_actual = sum(
        float(d["actual"]) for d in days if d.get("actual") is not None and int(d["day"]) < cur_day
    )
    logged_total_actual = sum(float(d["actual"]) for d in days if d.get("actual") is not None)
    logged_surplus = sum(
        float(d.get("allocated") or 0) - float(d["actual"])
        for d in days
        if d.get("actual") is not None
    )

    # Estimate today's spend if today's actual isn't logged yet
    today_estimated_spend = max(0.0, ads_cost - logged_prior_actual)
    effective_spent = max(ads_cost, logged_total_actual)
    budget_remaining = max(0.0, monthly_budget - effective_spent)
    budget_used_pct = round((effective_spent / monthly_budget * 100.0) if monthly_budget else 0.0, 1)
    avg_remaining_daily_budget = budget_remaining / max(1, days_in_month - cur_day + 1)

    # Upcoming peak sale days
    upcoming_peaks = [
        {"day": d["day"], "allocated": d["allocated"], "days_away": int(d["day"]) - cur_day}
        for d in days
        if d.get("is_peak") and int(d["day"]) >= cur_day
    ]

    # Budget math for KPI 300tr & Extra Budget Request readiness
    budget_needed_at_roas9 = rev_target / target_roas
    budget_needed_at_roas10 = rev_target / stretch_roas
    max_daily_budget_at_12tr = daily_rev_target / target_roas
    can_request_extra = ads_roas >= target_roas
    extra_budget_advice = (
        f"ĐANG ĐẠT KPI (ROAS {ads_roas:.2f} ≥ {target_roas:.1f}, ACOS {ads_acos_pct:.1f}%) — đủ điều kiện trình xin thêm ngân sách để đẩy vượt mốc {fmt_vnd(rev_target)}!"
        if can_request_extra
        else f"ROAS hiện tại {ads_roas:.2f} (thiếu +{(target_roas - ads_roas):.2f} để chạm KPI {target_roas:.1f} / ACOS 11,1%). Kéo ROAS lên ≥ {target_roas:.1f} rồi mới nên xin thêm ngân sách."
    )

    enriched_days = []
    running_surplus = 0.0
    for d in days:
        alloc = float(d.get("allocated") or 0)
        act = float(d["actual"]) if d.get("actual") is not None else None
        surplus = (alloc - act) if act is not None else alloc
        if act is not None:
            running_surplus += surplus
        enriched_days.append({
            "day": int(d["day"]),
            "allocated": alloc,
            "actual": act,
            "surplus": surplus,
            "running_surplus": running_surplus if act is not None else None,
            "is_peak": bool(d.get("is_peak")),
            "is_today": int(d["day"]) == cur_day,
            "note": d.get("note", ""),
        })

    return {
        "month": budget_plan.get("month", 12),
        "year": budget_plan.get("year", 2026),
        "current_day": cur_day,
        "days_in_month": days_in_month,
        "days_remaining": days_remaining,
        "monthly_revenue_target": rev_target,
        "daily_revenue_target": daily_rev_target,
        "monthly_ads_budget": monthly_budget,
        "ads_vat_pct": round(ads_vat_pct, 2),
        "monthly_ads_budget_with_vat": round(monthly_budget * (1.0 + ads_vat_pct / 100.0), 0),
        "sum_allocated": sum_allocated,
        "allocation_diff": monthly_budget - sum_allocated,
        "shop_revenue": shop_rev,
        "rev_progress_pct": rev_progress_pct,
        "expected_progress_pct": expected_progress_pct,
        "avg_daily_rev": round(avg_daily_rev, 0),
        "rev_remaining": rev_remaining,
        "needed_daily_rev": round(needed_daily_rev, 0),
        "projected_month_rev": round(projected_month_rev, 0),
        "effective_spent": effective_spent,
        "effective_spent_with_vat": round(effective_spent * (1.0 + ads_vat_pct / 100.0), 0),
        "logged_total_actual": logged_total_actual,
        "today_estimated_spend": round(today_estimated_spend, 0),
        "logged_surplus": round(logged_surplus, 0),
        "budget_remaining": round(budget_remaining, 0),
        "budget_remaining_with_vat": round(budget_remaining * (1.0 + ads_vat_pct / 100.0), 0),
        "budget_used_pct": budget_used_pct,
        "avg_remaining_daily_budget": round(avg_remaining_daily_budget, 0),
        "budget_needed_at_roas9": round(budget_needed_at_roas9, 0),
        "budget_needed_at_roas10": round(budget_needed_at_roas10, 0),
        "max_daily_budget_at_12tr": round(max_daily_budget_at_12tr, 0),
        "can_request_extra": can_request_extra,
        "extra_budget_advice": extra_budget_advice,
        "upcoming_peaks": upcoming_peaks,
        "days": enriched_days,
    }


def _compute_recent_spend_check(
    cfg: dict[str, Any],
    tag: str,
    overview: dict[str, Any] | None,
    available_tags: list[dict[str, Any]],
    min_days: int = 2,
) -> dict[str, Any]:
    """Compare selected tag vs an earlier MTD tag 2-3 days prior to detect campaigns with 0đ recent spend."""
    cur_month = int(tag[2:4])
    cur_day = int(tag[:2])
    earlier = [t for t in available_tags if t["month"] == cur_month and (cur_day - t["day"]) >= min_days]
    if not earlier or not overview:
        return {"available": False, "ref_tag": None, "days_span": 0, "prev_cost_by_key": {}}

    # Prefer the closest tag at least 2 days earlier (ideally 2 or 3 days ago)
    earlier.sort(key=lambda t: cur_day - t["day"])
    ref = earlier[0]
    ref_files = locate_files(cfg, ref["tag"])
    if not ref_files["overview_file"]:
        return {"available": False, "ref_tag": None, "days_span": 0, "prev_cost_by_key": {}}

    prev_ov = parse_ads_overview_csv(ref_files["overview_file"])
    cur_range = overview.get("meta", {}).get("Khoảng thời gian", "")
    prev_range = prev_ov.get("meta", {}).get("Khoảng thời gian", "")
    cur_start = cur_range.split("-")[0].strip() if "-" in cur_range else ""
    prev_start = prev_range.split("-")[0].strip() if "-" in prev_range else ""
    if cur_start and prev_start and cur_start != prev_start:
        return {"available": False, "ref_tag": None, "days_span": 0, "prev_cost_by_key": {}}

    prev_cost: dict[tuple[str, str], float] = {}
    for pc in prev_ov.get("campaigns", []):
        prev_cost[(pc["campaign_name"].lower(), pc.get("bid_method", ""))] = float(pc["cost"])

    return {
        "available": True,
        "ref_tag": ref["tag"],
        "days_span": cur_day - ref["day"],
        "prev_cost_by_key": prev_cost,
    }


def _build_creative_brief(
    name: str,
    sku_hint: str,
    ctr: float,
    cr: float,
    need_thumb: bool,
    need_cr_sku: bool,
    inventory: dict[str, Any] | None,
    ret_info: dict[str, Any] | None,
) -> str:
    """Generate a data-driven Designer / Canva brief based on real photos, live inventory, CTR/CR & returns."""
    lines: list[str] = [f"BRIEF THIẾT KẾ ẢNH — {sku_hint or name[:42]}"]
    lines.append(f"• Sản phẩm: {name}")
    lines.append(f"• Chỉ số hiện tại: CTR {ctr:.2f}% (chuẩn ≥ 3%) · CR {cr:.2f}% (chuẩn ≥ 1,5%)")

    if inventory and inventory.get("is_severe"):
        lines.append(f"• ⛔ LƯU Ý TỒN KHO: {inventory['badge']} — {inventory['summary']}. KHOAN tốn công thiết kế lại cho tới khi về đủ size!")
    elif inventory and inventory.get("colors"):
        top_cols = [c for c in inventory["colors"] if not c["is_broken"]][:2]
        if not top_cols:
            top_cols = inventory["colors"][:2]
        col_str = ", ".join(f"{c['color']} (tồn {c['total_stock']}, {c['in_stock_count']}/{c['total_count']} size)" for c in top_cols)
        lines.append(f"• Màu ưu tiên chụp/lên ảnh bìa (tồn nhiều nhất): {col_str}")
        broken_cols = [c["color"] for c in inventory["colors"] if c["is_broken"]]
        if broken_cols:
            lines.append(f"• Tránh đưa lên ảnh bìa (đang thiếu/lẻ size): {', '.join(broken_cols[:3])}")

    if ret_info and (ret_info.get("cancel_lines", 0) + ret_info.get("return_lines", 0)) >= 2:
        bad_v = ", ".join(ret_info.get("top_bad_variants", [])[:2])
        lines.append(f"• Cảnh báo hoàn/hủy ({ret_info['bad_rate_pct']}%): phân loại hay bị nhất là {bad_v} -> cần làm rõ form dáng & bảng size.")

    if need_thumb:
        lines.append("")
        lines.append("1) ẢNH BÌA (THUMBNAIL — mục tiêu kéo CTR lên ≥ 3%):")
        lines.append("   - Dùng ẢNH CHỤP THẬT mẫu mặc đứng rõ form (không dùng ảnh AI vẽ lại làm sai chất vải/form).")
        lines.append("   - Nền sạch/sáng có độ tương phản cao với màu áo/quần; zoom sát đủ thấy phom & cổ/cạp ngay trên màn hình điện thoại.")
        lines.append("   - Tối đa 1 dòng text ngắn (≤ 5 chữ, vd tên chất vải/form như 'KAKI COTTON FORM SUÔNG') + 1 góc badge ưu đãi/đổi size, không nhồi chữ rối mắt.")

    if need_cr_sku:
        lines.append("")
        lines.append("2) BỘ ẢNH SKU & CHUYỂN ĐỔI (mục tiêu kéo CR lên ≥ 1,5%):")
        lines.append("   - Ảnh 2–3: Cận cảnh chất liệu vải, đường may, khóa/cúc/cạp thật dưới ánh sáng tự nhiên.")
        lines.append("   - Ảnh từng phân loại SKU: chụp đúng màu thực tế + ghi rõ mã/tên màu góc ảnh để khách chọn không nhầm.")
        lines.append("   - Ảnh bảng size rõ chiều cao + cân nặng + ghi chú thực tế của mẫu đang mặc (vd: 'Mẫu 1m75 - 68kg mặc size L rộng thoải mái').")
        lines.append("   - Thêm khung cam kết ngắn: Hỗ trợ đổi size tại nhà · Kiểm hàng chuẩn ảnh thật.")

    lines.append("")
    lines.append("3) CHUẨN HÓA DỮ LIỆU ĐỂ KHÁCH & AI TƯ VẤN CHỌN SHOP (2027):")
    lines.append("   - Bảng số đo chi tiết từng size (cm: dài, vai/eo, ống) — không ghi chung chung 'form chuẩn'.")
    lines.append("   - Ghi rõ chiều cao + cân nặng mẫu mặc thật trên ảnh (vd: 1m75 - 68kg mặc size L).")
    lines.append("   - Ghi rõ thành phần vải, độ co giãn, độ dày & hướng dẫn giặt ít co rút.")
    lines.append("   - Cập nhật đủ tồn kho từng màu/size để khách và trợ lý AI lọc là chốt được ngay.")

    return "\n".join(lines)


def _compute_creative_audit(
    campaigns: list[dict[str, Any]],
    rules: dict[str, Any],
    returns_audit: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Build prioritized per-SKU action list for Thumb (CTR < 3%) & Conversion/SKU Image (CR < 1.5%).

    Priority order:
      1. Separate campaigns (active first, then highest severity & highest ad spend)
      2. Products inside active Group ROAS campaigns (excluding split-history SKUs already on separate camps)
    """
    ctr_min = float(rules.get("ctr_thumb_threshold_pct", 3.0))
    cr_min = float(rules.get("cr_sku_threshold_pct", 1.5))

    ret_by_sku: dict[str, dict[str, Any]] = {}
    if returns_audit:
        for s in returns_audit.get("skus", []):
            ret_by_sku[s["sku"].upper()] = s
            hint = extract_sku_hint(s["sku"] + " " + s["product_name"])
            if hint:
                ret_by_sku[hint.upper()] = s

    def _find_ret(sku_hint: str) -> dict[str, Any] | None:
        if not sku_hint:
            return None
        su = sku_hint.upper()
        if su in ret_by_sku:
            return ret_by_sku[su]
        for k, v in ret_by_sku.items():
            if len(su) >= 5 and (su in k or k in su):
                return v
        return None

    def _eval_item(
        item_id: str,
        scope: str,
        scope_label: str,
        sku_hint: str,
        name: str,
        impr: float,
        clicks: float,
        ctr: float,
        conv: float,
        cr: float,
        cost: float,
        rev: float,
        roas: float,
        shopee_url: str,
        camp_id: str,
        camp_status: str,
        inventory: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        # Skip zero-traffic noise; require meaningful impressions (>= 200) or clicks (>= 10)
        if impr < 200 and clicks < 10:
            return None
        need_thumb = impr >= 200 and ctr < ctr_min
        need_cr_sku = clicks >= 10 and cr < cr_min
        if not need_thumb and not need_cr_sku:
            return None

        if need_thumb and need_cr_sku:
            issue_code = "BOTH"
            issue_label = "Đổi Thumb + Tối ưu Chuyển đổi & Ảnh SKU"
            issue_tone = "danger"
            severity_rank = 0
            action = (
                f"CTR {ctr:.2f}% (< {ctr_min:.0f}%) & CR {cr:.2f}% (< {cr_min:.1f}%): "
                "Đổi ảnh bìa (Thumb) nổi bật hơn để kéo click, đồng thời làm lại ảnh SKU/ảnh chi tiết/bảng size & voucher để tăng tỷ lệ chốt."
            )
        elif need_thumb:
            issue_code = "THUMB"
            issue_label = "Đổi Ảnh Thumb (CTR < 3%)"
            issue_tone = "warning"
            severity_rank = 1
            action = (
                f"Trang SP chốt ổn (CR {cr:.2f}% ≥ {cr_min:.1f}%) nhưng CTR chỉ {ctr:.2f}% (< {ctr_min:.0f}%) -> "
                "Ưu tiên đổi ảnh bìa (Thumb) bắt mắt hơn để tăng lượt bấm và giảm CPC."
            )
        else:
            issue_code = "CR_SKU"
            issue_label = "Tối ưu Chuyển đổi & Ảnh SKU (CR < 1,5%)"
            issue_tone = "info"
            severity_rank = 2
            action = (
                f"Ảnh bìa kéo click tốt (CTR {ctr:.2f}% ≥ {ctr_min:.0f}%) nhưng CR chỉ {cr:.2f}% (< {cr_min:.1f}%) -> "
                "Tối ưu bộ ảnh phân loại SKU, 3 ảnh đầu, bảng size, đánh giá có ảnh & mã giảm giá/combo."
            )

        if inventory and inventory.get("is_severe"):
            action = f"⚠️ {inventory['badge']} ({inventory['summary']}) — Lẻ size/hết hàng kéo CR tụt mạnh; kiểm tra tồn kho trước khi tốn công sửa ảnh! {action}"

        return {
            "id": item_id,
            "scope": scope,  # "SEPARATE" or "GROUP_PRODUCT"
            "scope_rank": 0 if scope == "SEPARATE" else 1,
            "scope_label": scope_label,
            "sku_hint": sku_hint,
            "name": name,
            "impressions": impr,
            "clicks": clicks,
            "ctr_pct": round(ctr, 2),
            "conversions": conv,
            "cr_pct": round(cr, 2),
            "cost": cost,
            "revenue": rev,
            "roas": round(roas, 2),
            "need_thumb": need_thumb,
            "need_cr_sku": need_cr_sku,
            "issue_code": issue_code,
            "issue_label": issue_label,
            "issue_tone": issue_tone,
            "severity_rank": severity_rank,
            "action": action,
            "shopee_url": shopee_url,
            "camp_id": camp_id,
            "camp_status": camp_status,
            "inventory": inventory,
            "design_brief": _build_creative_brief(
                name=name,
                sku_hint=sku_hint,
                ctr=ctr,
                cr=cr,
                need_thumb=need_thumb,
                need_cr_sku=need_cr_sku,
                inventory=inventory,
                ret_info=_find_ret(sku_hint),
            ),
        }

    results: list[dict[str, Any]] = []
    seen_group_pids: set[str] = set()

    # 1. Separate single-SKU campaigns first (ONLY effectively active ones!)
    for c in campaigns:
        if not c.get("is_effectively_active"):
            continue
        is_separate_sku = c["kind"] == "manual" or bool(c.get("product_id"))
        if not is_separate_sku:
            continue
        rec = _eval_item(
            item_id=f"creative_sep_{c['id']}",
            scope="SEPARATE",
            scope_label="Camp riêng",
            sku_hint=c.get("sku_hint") or "",
            name=c["campaign_name"],
            impr=c["impressions"],
            clicks=c["clicks"],
            ctr=c["ctr_pct"],
            conv=c["conversions"],
            cr=c["cr_pct"],
            cost=c["cost"],
            rev=c["revenue"],
            roas=c["roas"],
            shopee_url=c.get("shopee_url", ""),
            camp_id=c["id"],
            camp_status=c["status"],
            inventory=c.get("inventory"),
        )
        if rec:
            results.append(rec)

    # 2. Products inside active multi-SKU Group ROAS campaigns (skip split-history SKUs already on separate camps)
    for c in campaigns:
        if not c.get("is_effectively_active") or c["kind"] != "group_roas" or c.get("product_id"):
            continue
        for pr in c.get("group_products", []):
            if pr.get("is_split_history"):
                continue
            pid = pr.get("product_id") or re.sub(r"[^a-z0-9]+", "_", pr["name"].lower())[:28]
            if pid in seen_group_pids:
                continue
            rec = _eval_item(
                item_id=f"creative_grp_{pid}",
                scope="GROUP_PRODUCT",
                scope_label=f"Nhóm: {c['campaign_name']}",
                sku_hint=pr.get("sku_hint") or "",
                name=pr["name"],
                impr=pr["impressions"],
                clicks=pr["clicks"],
                ctr=pr["ctr_pct"],
                conv=pr["conversions"],
                cr=pr["cr_pct"],
                cost=pr["cost"],
                rev=pr["revenue"],
                roas=pr["roas"],
                shopee_url=c.get("shopee_url", ""),
                camp_id=c["id"],
                camp_status=c["status"],
                inventory=pr.get("inventory"),
            )
            if rec:
                seen_group_pids.add(pid)
                results.append(rec)

    # Strict priority: Separate camps first -> Group products second; within each: BOTH > THUMB > CR_SKU, then cost desc
    results.sort(key=lambda x: (x["scope_rank"], x["severity_rank"], -x["cost"]))
    return results


def _compute_scale_plan(
    campaigns: list[dict[str, Any]],
    ptbh_products: list[dict[str, Any]],
    returns_audit: dict[str, Any] | None,
    pace: dict[str, Any],
) -> dict[str, Any]:
    """Identify safest high-ROAS campaigns and organic winners to scale from ~6.2tr to 12tr/day."""
    ret_by_sku: dict[str, dict[str, Any]] = {}
    if returns_audit:
        for s in returns_audit.get("skus", []):
            ret_by_sku[s["sku"].upper()] = s
            hint = extract_sku_hint(s["sku"] + " " + s["product_name"])
            if hint:
                ret_by_sku[hint.upper()] = s

    winners = []
    blocked_by_recent = []
    for c in campaigns:
        if not c.get("is_effectively_active"):
            continue
        if c["roas"] >= 9.0 and c["conversions"] >= 2:
            sku_key = (c.get("sku_hint") or "").upper()
            ret_info = ret_by_sku.get(sku_key)
            if not ret_info and sku_key:
                # Match suffix like 26370MF inside 030126370MF
                for k, v in ret_by_sku.items():
                    if sku_key in k or k in sku_key:
                        ret_info = v
                        break
            ret_warn = ""
            if ret_info and (ret_info["cancel_lines"] + ret_info["return_lines"]) >= 2 and ret_info["bad_rate_pct"] >= 25:
                ret_warn = f"Lưu ý hủy/hoàn {ret_info['bad_rate_pct']}% ({ret_info['cancel_lines']} hủy, {ret_info['return_lines']} hoàn — size hay bị: {', '.join(ret_info['top_bad_variants'][:2])}). Kiểm tra tồn size trước khi bơm mạnh."

            rt = c.get("recent_trend") or {}
            r7 = c.get("recent_7d")
            cn = c.get("camp_note") or {}
            inv = c.get("inventory")
            low_stock = bool(cn.get("low_stock")) or bool(inv and inv.get("is_severe"))

            # HARD GUARD: Never recommend scaling a campaign that is dead/crashing over the last ~7 days OR out-of-stock / severely broken size!
            if rt.get("is_severe") or (inv and inv.get("is_severe")):
                reasons = []
                if rt.get("is_severe") and rt.get("summary"):
                    reasons.append(rt["summary"])
                if inv and inv.get("is_severe"):
                    reasons.append(f"Tồn kho thực tế: {inv['summary']}")
                if cn.get("note"):
                    reasons.append(f"Ghi chú: {cn['note']}")
                blocked_by_recent.append({
                    "id": c["id"],
                    "campaign_name": c["campaign_name"],
                    "sku_hint": c.get("sku_hint", ""),
                    "shopee_url": c.get("shopee_url", ""),
                    "mtd_roas": c["roas"],
                    "mtd_cost": c["cost"],
                    "mtd_revenue": c["revenue"],
                    "recent_7d": r7,
                    "recent_trend": rt,
                    "inventory": inv,
                    "camp_note": cn,
                    "reason": " · ".join(reasons),
                })
                continue

            caution = False
            recent_warn = ""
            stock_warn = inv["summary"] if (inv and inv.get("status") == "PARTIAL_SIZE") else ""
            if low_stock:
                caution = True
                tier_label = "⚠️ LẺ SIZE — KHOAN SCALE"
                recent_warn = f"Đang đánh dấu lẻ size / thiếu tồn{': ' + cn['note'] if cn.get('note') else ''}. Không đẩy ngân sách cho đến khi về đủ size."
                suggestion = "Giữ ngân sách tối thiểu hoặc chỉ chạy kênh còn hiệu quả, không tăng bid/ngân sách khi đang lẻ size."
            elif rt.get("status") == "SLIPPING_RECENT":
                caution = True
                tier_label = "⚠️ KHOAN SCALE (Tuần qua tụt < 9)"
                recent_warn = rt.get("summary", "")
                suggestion = (
                    f"Tổng tháng đạt ROAS {c['roas']:.2f} nhưng tuần gần nhất tụt còn {r7['roas']:.2f} "
                    f"(chi {fmt_vnd(r7['cost'])}, {int(r7['conversions'])} đơn). Kiểm tra lại tồn size / lọc từ khóa hoặc SP đốt tiền trước khi bơm tiền."
                )
            elif c["roas"] >= 12.0 or (r7 and r7["cost"] >= 150000 and r7["roas"] >= 12.0):
                tier_label = "SCALE MẠNH (ROAS ≥ 12)"
                r_txt = f" (tuần qua ROAS {r7['roas']:.2f}, {int(r7['conversions'])} đơn)" if r7 and r7["cost"] > 0 else ""
                suggestion = (
                    f"ROAS tháng {c['roas']:.2f}{r_txt} rất khỏe, mới tiêu {fmt_vnd(c['cost'])}. "
                    + ("Tăng ngân sách lên 150k–250k/ngày và nhích +10–15% bid các từ Chính xác / Khám phá đang thắng."
                       if c["kind"] == "manual"
                       else "Nâng ngân sách ngày (+30–50%) hoặc hạ nhẹ Target ROAS 0.5–1 điểm để mở rộng volume ngày Sale.")
                )
            else:
                tier_label = "TĂNG TỐC AN TOÀN (ROAS 9–12)"
                suggestion = (
                    f"ROAS {c['roas']:.2f} đạt KPI ACOS ≤ 11%. "
                    + ("Giữ ổn định, đúc thêm từ Chính xác từ cột D để tăng lượng hiển thị."
                       if c["kind"] == "manual"
                       else "Giữ Target ROAS 9.5–10.5, tăng nhẹ ngân sách vào ngày Sale Đỏ.")
                )

            winners.append({
                "id": c["id"],
                "campaign_name": c["campaign_name"],
                "sku_hint": c.get("sku_hint", ""),
                "kind": c["kind"],
                "shopee_url": c.get("shopee_url", ""),
                "cost": c["cost"],
                "revenue": c["revenue"],
                "conversions": c["conversions"],
                "roas": c["roas"],
                "acos_pct": c["acos_pct"],
                "recent_7d": r7,
                "recent_trend": rt,
                "inventory": inv,
                "camp_note": cn,
                "caution": caution,
                "tier_label": tier_label,
                "suggestion": suggestion,
                "recent_warning": recent_warn,
                "stock_warning": stock_warn,
                "return_warning": ret_warn,
            })

    winners.sort(key=lambda x: (1 if x.get("caution") else 0, -(x["recent_7d"]["roas"] if x.get("recent_7d") and x["recent_7d"].get("cost", 0) >= 100000 else x["roas"])))

    organic_candidates = []
    for p in ptbh_products:
        if not p["has_separate_camp"] and p["revenue"] >= 1500000 and p["orders"] >= 3:
            sku_key = (p.get("sku_hint") or "").upper()
            ret_info = ret_by_sku.get(sku_key)
            if not ret_info and sku_key:
                for k, v in ret_by_sku.items():
                    if sku_key in k or k in sku_key:
                        ret_info = v
                        break
            inv_p = p.get("inventory")
            organic_note = (
                f"Bán tốt {fmt_vnd(p['revenue'])} ({int(p['orders'])} đơn, CR {p['cr_pct']}%)"
                + (
                    f" — ⛔ Khoan tách camp riêng vì {inv_p['badge']} ({inv_p['summary']})"
                    if inv_p and inv_p.get("is_severe")
                    else " — cân nhắc test tách camp riêng nếu chưa nằm trong kế hoạch camp nhóm."
                )
            )
            organic_candidates.append({
                "product_id": p["product_id"],
                "product_name": p["product_name"],
                "sku_hint": p["sku_hint"],
                "revenue": p["revenue"],
                "orders": p["orders"],
                "ctr_pct": p["ctr_pct"],
                "cr_pct": p["cr_pct"],
                "bad_rate_pct": ret_info["bad_rate_pct"] if ret_info else 0.0,
                "inventory": inv_p,
                "note": organic_note,
            })

    next_peak = pace["upcoming_peaks"][0] if pace.get("upcoming_peaks") else None
    return {
        "gap_daily_rev": max(0.0, pace["daily_revenue_target"] - pace["avg_daily_rev"]),
        "needed_daily_rev": pace["needed_daily_rev"],
        "next_peak": next_peak,
        "winners": winners,
        "blocked_by_recent": blocked_by_recent,
        "organic_candidates": organic_candidates[:10],
    }


def _load_campaign_url_entries(root_dir: Path) -> list[dict[str, Any]]:
    p = root_dir / "data" / "campaign_urls.json"
    if not p.exists():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("campaigns", [])
    except Exception:
        return []


def _resolve_campaign_shopee_url(
    camp_name: str,
    sku_hint: str,
    status: str,
    kind: str,
    entries: list[dict[str, Any]],
    product_id: str = "",
) -> str:
    """Find best matching direct Shopee Ads URL for a product or group campaign."""
    if not entries:
        return ""
    cn_low = camp_name.lower().strip()
    sku_low = (sku_hint or "").lower().strip()
    # Multi-product groups have no single product_id and use /product/manual-mpd/;
    # single-SKU campaigns (both Manual & Auto ROAS) use /product/manual/!
    want_group_mpd = (kind == "group_roas") and not bool(product_id)

    scored: list[tuple[int, str]] = []
    for e in entries:
        en_low = (e.get("name") or "").lower().strip()
        en_clean = en_low.rstrip(".").strip()
        is_grp_url = "mpd" in (e.get("kind_path") or "") or (e.get("kind_path") == "group")
        if want_group_mpd != is_grp_url:
            continue

        score = 0
        if en_low == cn_low:
            score += 100
        elif en_clean and len(en_clean) >= 12 and (cn_low.startswith(en_clean) or en_clean in cn_low):
            score += 80
        elif sku_low and len(sku_low) >= 4 and sku_low in en_low:
            score += 60
        else:
            continue

        if status and e.get("status") == status:
            score += 20
        elif e.get("status") == "Đang diễn ra":
            score += 5
        scored.append((score, e.get("url", "")))

    if not scored:
        return ""
    scored.sort(key=lambda x: -x[0])
    return scored[0][1]


def _build_executive_brief(
    tag: str,
    summary: dict[str, Any],
    pace_and_budget: dict[str, Any],
    recent_7d: dict[str, Any],
    intraday_pace: dict[str, Any],
    campaigns: list[dict[str, Any]],
    scale_plan: dict[str, Any],
    cross_camp_waste: list[dict[str, Any]],
    waste_done: dict[str, str],
    mined_keywords: list[dict[str, Any]],
    creative_audit: list[dict[str, Any]],
    cskh_data: dict[str, Any],
    returns_audit: dict[str, Any] | None,
    shop_pnl: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a crisp 30-second natural-Vietnamese Executive Summary for top of Dashboard & Zalo sharing."""
    day_lbl = f"{tag[:2]}/{tag[2:]}"
    target_roas = 9.0
    m_roas = float(summary.get("ads_roas") or 0.0)
    m_acos = float(summary.get("ads_acos_pct") or 0.0)
    shop_rev = float(summary.get("shop_revenue") or 0.0)
    rev_target = float(pace_and_budget.get("monthly_revenue_target") or 300000000)
    needed_daily = float(pace_and_budget.get("needed_daily_rev") or 0.0)
    bud_rem = float(pace_and_budget.get("budget_remaining") or 0.0)
    bud_tot = float(pace_and_budget.get("monthly_ads_budget") or 37000000)

    bullets: list[dict[str, str]] = []

    # 1. Tổng quan KPI, Pace & Thực thu P&L (đồng bộ ACOS Thực sau 8% VAT + Hoàn/Hủy PTBH)
    r7_part = (
        f", {recent_7d['days_span']} ngày qua ROAS {recent_7d['ads_roas']:.2f}"
        if recent_7d.get("available")
        else ""
    )
    real_acos = float(summary.get("real_acos_pct") or m_acos)
    target_real_acos = float(summary.get("target_real_acos_pct") or 11.0)
    target_shopee_acos = float(summary.get("target_shopee_acos_for_11_pct") or 11.0)
    target_roas_real = float(summary.get("target_roas_for_11_pct") or target_roas)
    loss_pct = float(summary.get("ptbh_loss_rate_pct") or 0.0)
    shop_net_rev = float(summary.get("shop_net_revenue") or shop_rev)
    bud_tot_vat = float(pace_and_budget.get("monthly_ads_budget_with_vat") or bud_tot)
    bud_rem_vat = float(pace_and_budget.get("budget_remaining_with_vat") or bud_rem)
    real_ok = real_acos <= target_real_acos
    kpi_gap = (
        f"ĐẠT ACOS Thực ≤ {target_real_acos:.0f}%"
        if real_ok
        else f"VƯỢT ACOS Thực {target_real_acos:.0f}% (cần ROAS ≥ {target_roas_real:.2f} / ACOS Shopee ≤ {target_shopee_acos:.2f}%)"
    )
    pnl_part = ""
    if shop_pnl and shop_pnl.get("shop_revenue", 0) > 0:
        if shop_pnl.get("has_cogs"):
            be_s = f", ROAS hòa vốn {shop_pnl['breakeven_roas_ads']:.2f}" if shop_pnl.get("breakeven_roas_ads") else ""
            r_np = float(shop_pnl.get("realized_net_profit", shop_pnl["net_profit"]))
            r_np_pct = float(shop_pnl.get("realized_net_profit_pct", shop_pnl["net_profit_pct"]))
            pnl_part = (
                f" Lãi ròng thực nhận (sau Hủy/Hoàn, phí sàn, Ads+VAT & Giá vốn): "
                f"{r_np / 1e6:.1f}tr ({r_np_pct:.1f}% DT thực{be_s})."
            )
        else:
            r_nbc = float(shop_pnl.get("realized_net_before_cogs", shop_pnl["net_before_cogs"]))
            pnl_part = (
                f" Thực thu sau Hủy/Hoàn, phí sàn & Ads+VAT: "
                f"{r_nbc / 1e6:.1f}tr (trước giá vốn)."
            )
    b1_text = (
        f"ACOS Thực {real_acos:.2f}% (ACOS Shopee {m_acos:.1f}% · ROAS {m_roas:.2f}) — {kpi_gap}{r7_part}. "
        f"Doanh số PTBH {shop_rev / 1e6:.1f}tr / {rev_target / 1e6:.0f}tr, thực nhận {shop_net_rev / 1e6:.1f}tr (Hủy+Hoàn -{loss_pct:.1f}%, cần {needed_daily / 1e6:.1f}tr/ngày); "
        f"ngân sách {bud_tot / 1e6:.0f}tr (~{bud_tot_vat / 1e6:.1f}tr gồm VAT) còn {bud_rem / 1e6:.1f}tr ({bud_rem_vat / 1e6:.1f}tr thực).{pnl_part}"
    )
    bullets.append({
        "icon": "📊",
        "label": "Tổng quan, Pace & P&L",
        "tone": "success" if real_ok else "warning",
        "text": b1_text,
    })

    # 2. Báo động gốc (Ads + Tồn kho + 7 ngày)
    severe_notes: list[str] = []
    for c in campaigns:
        if not c.get("is_effectively_active"):
            continue
        sku = c.get("sku_hint") or c["campaign_name"][:24]
        rt = c.get("recent_trend") or {}
        r7 = c.get("recent_7d")
        inv = c.get("inventory")
        if rt.get("status") == "DEAD_RECENT":
            inv_s = f" do {inv['badge']}" if inv and inv.get("is_severe") else ""
            severe_notes.append(
                f"{sku} đốt {fmt_vnd(r7['cost'])}/{recent_7d.get('days_span', 5)} ngày (0 đơn){inv_s} — đã chặn Scale"
            )
        elif c["kpi"]["tier"] == "DROP":
            inv_s = f" do {inv['badge']}" if inv and inv.get("is_severe") else ""
            severe_notes.append(f"{sku} ROAS {c['roas']:.2f}{inv_s} — nên tạm dừng hoặc tắt kênh lỗ")
        elif inv and inv.get("status") == "OUT_OF_STOCK":
            severe_notes.append(f"{sku} HẾT SẠCH HÀNG nhưng Ads còn chạy — TẮT NGAY")
    slip_skus = [
        f"{c.get('sku_hint') or c['campaign_name'][:20]} (tuần qua {(c.get('recent_7d') or {}).get('roas', 0):.2f})"
        for c in campaigns
        if c.get("is_effectively_active") and (c.get("recent_trend") or {}).get("status") == "SLIPPING_RECENT"
    ]
    grp_brk_cnt = sum(
        len([x for x in c.get("group_broken_stock", []) if x.get("roas", 0) < 9.0])
        for c in campaigns
        if c.get("is_effectively_active") and c["kind"] == "group_roas"
    )
    if severe_notes or slip_skus or grp_brk_cnt:
        parts = list(severe_notes[:2])
        if slip_skus:
            parts.append(f"Tụt phong độ tuần qua: {', '.join(slip_skus[:2])}")
        if grp_brk_cnt:
            parts.append(f"{grp_brk_cnt} mã lẻ size đang đốt trong Camp Nhóm cần lọc bỏ")
        bullets.append({
            "icon": "🚨",
            "label": "Báo động gốc (Ads + Kho)",
            "tone": "danger" if severe_notes else "warning",
            "text": "; ".join(parts) + ".",
        })
    else:
        bullets.append({
            "icon": "✅",
            "label": "Sức khỏe Camp & Kho",
            "tone": "success",
            "text": "Không có camp đang chạy nào bị hết hàng hay đốt 0 đơn trong tuần qua.",
        })

    # 3. Điều phối ngân sách & Cơ hội Scale
    ready_winners = [w for w in scale_plan.get("winners", []) if not w.get("caution")]
    if ready_winners:
        top_w = ", ".join(
            f"{w.get('sku_hint') or w['campaign_name'][:22]} (tuần {(w.get('recent_7d') or {}).get('roas', w['roas']):.2f})"
            for w in ready_winners[:3]
        )
        sale_tag = f"Ngày Sale Đỏ ({fmt_vnd(intraday_pace['today_allocated'])}) — " if intraday_pace.get("is_peak_today") else ""
        bleed_pct = float(intraday_pace.get("bleed_pct") or 0.0)
        bleed_part = f"Hãm nhóm đốt ({bleed_pct:.0f}% chi tiêu gần nhất) và ưu tiên " if bleed_pct >= 12.0 else "Ưu tiên "
        bullets.append({
            "icon": "🚀",
            "label": "Điều phối & Scale",
            "tone": "emerald",
            "text": f"{sale_tag}{bleed_part}dồn ngân sách vào: {top_w}.",
        })

    # 4. Từ khóa Cột D & Ảnh Thumb/SKU
    pending_waste = [w for w in cross_camp_waste if not waste_done.get(w["key"])]
    waste_cost = sum(w["total_cost"] for w in pending_waste)
    active_mined = [m for m in mined_keywords if m.get("camp_status") == "Đang diễn ra"]
    sep_creative = [x for x in creative_audit if x["scope"] == "SEPARATE"]
    bullets.append({
        "icon": "🛠️",
        "label": "Từ khóa & Ảnh SP",
        "tone": "info",
        "text": (
            f"Cột D còn {len(pending_waste)} cụm đốt {fmt_vnd(waste_cost)} (0 đơn) cần ép sàn 720đ · "
            f"{len(active_mined)} từ mới chờ đúc Chính xác · "
            f"{len(sep_creative)} camp riêng cần đổi Ảnh Thumb/SKU (đã tạo sẵn Brief theo màu tồn cao)."
        ),
    })

    # 5. CSKH & Khách mua lại
    cskh_orders = cskh_data.get("orders") or []
    cskh_pending = sum(1 for o in cskh_orders if not o.get("is_done"))
    returning_cnt = sum(1 for o in cskh_orders if o.get("is_returning_customer"))
    rep = (returns_audit or {}).get("repeat_metrics") or {}
    rep_str = (
        f" · Tỷ lệ khách quay lại mua lần 2+: {rep['repeat_rate_pct']}% ({rep['repeat_buyers']}/{rep['unique_buyers']} khách)"
        if rep.get("unique_buyers")
        else ""
    )
    bullets.append({
        "icon": "💬",
        "label": "CSKH & Khách mua lại",
        "tone": "info",
        "text": (
            f"Còn {cskh_pending} khách chưa nhắn hôm nay (đã gộp trùng {cskh_data.get('dedup_removed_count', 0)} đơn, "
            f"có {returning_cnt} khách quen tự đổi giọng tri ân){rep_str}."
        ),
    })

    copy_lines = [f"📌 BẢN TIN CARE ADS GENEROS ({day_lbl})"] + [
        f"{b['icon']} {b['label']}: {b['text']}" for b in bullets
    ]
    return {
        "day_label": day_lbl,
        "bullets": bullets,
        "copy_text": "\n".join(copy_lines),
    }


def build_dashboard_payload(
    root_dir: Path,
    tag: str | None = None,
    budget_plan: dict[str, Any] | None = None,
    camp_notes: dict[str, Any] | None = None,
    changelog: list[dict[str, Any]] | None = None,
    cskh_done: dict[str, str] | None = None,
    cskh_buyer_done: dict[str, str] | None = None,
    waste_done: dict[str, str] | None = None,
    pnl_settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble full Care Ads workbench JSON payload for the selected DDMM tag."""
    cfg = load_config(root_dir)
    rules = cfg["kpi_rules"]
    pnl_cfg = normalize_pnl_settings(pnl_settings, root_dir)
    cogs_map, cogs_meta = _load_sku_cogs(root_dir)
    available_tags = discover_available_tags(cfg)
    camp_notes_map = camp_notes or {}

    if not tag:
        tag = available_tags[0]["tag"] if available_tags else datetime.now().strftime("%d%m")

    files = locate_files(cfg, tag)
    ptbh = parse_ptbh_xlsx(files["ptbh_file"]) if files["ptbh_file"] else None
    overview = parse_ads_overview_csv(files["overview_file"]) if files["overview_file"] else None
    recent_7d = _compute_recent_window(cfg, tag, overview, ptbh, available_tags, target_days=7)

    # Load live Shopee inventory ('Thông tin Bán hàng') if available
    inv_file = _find_inventory_file(cfg)
    inventory_parsed = parse_inventory_sales_xlsx(inv_file) if inv_file else None
    inv_by_pid = (inventory_parsed or {}).get("by_pid", {})
    inv_by_sku = (inventory_parsed or {}).get("by_sku", {})

    def _lookup_inventory(pid: str = "", sku_hint: str = "") -> dict[str, Any] | None:
        if pid and str(pid).strip() in inv_by_pid:
            return inv_by_pid[str(pid).strip()]
        if sku_hint:
            su = sku_hint.strip().upper()
            if su in inv_by_sku:
                return inv_by_sku[su]
            for k, v in inv_by_sku.items():
                if len(su) >= 5 and (su in k or k in su):
                    return v
        return None

    manual_detail_by_pid: dict[str, dict[str, Any]] = {}
    manual_detail_by_name: dict[str, dict[str, Any]] = {}
    group_detail_by_name: dict[str, dict[str, Any]] = {}
    all_mined_keywords: list[dict[str, Any]] = []
    url_entries = _load_campaign_url_entries(root_dir)

    # Pre-index ALL existing search keywords + campaign status + 2-3 day zero-spend check from overview CSV
    recent_check = _compute_recent_spend_check(
        cfg, tag, overview, available_tags, min_days=int(rules.get("inactive_no_spend_days", 2))
    )
    prev_cost_by_key = recent_check["prev_cost_by_key"]

    def _is_no_spend_recent(cname: str, bid_method: str, cur_cost: float) -> bool:
        if not recent_check["available"]:
            return False
        k = (cname.lower(), bid_method)
        if k not in prev_cost_by_key:
            return False
        return (cur_cost - prev_cost_by_key[k]) <= 0.0

    overview_kws_by_pid: dict[str, set[str]] = defaultdict(set)
    overview_kws_by_name: dict[str, set[str]] = defaultdict(set)
    manual_status_by_name: dict[str, str] = {}
    manual_active_by_pid: dict[str, bool] = {}
    if overview:
        for row in overview.get("rows", []):
            if row.get("placement", "").lower() == "tìm kiếm":
                kw_n = _norm_kw(row.get("keyword_or_placement", ""))
                if kw_n and kw_n != "-":
                    if row.get("product_id"):
                        overview_kws_by_pid[row["product_id"]].add(kw_n)
                    overview_kws_by_name[row["campaign_name"].lower()].add(kw_n)
        for oc in overview.get("campaigns", []):
            if oc.get("bid_method") == "Giá thầu Thủ công":
                no_spend = _is_no_spend_recent(oc["campaign_name"], oc["bid_method"], oc["cost"])
                eff_status = "Tạm dừng" if (oc.get("status") != "Đang diễn ra" or no_spend) else "Đang diễn ra"
                manual_status_by_name[oc["campaign_name"].lower()] = eff_status
                if oc.get("product_id"):
                    manual_active_by_pid[oc["product_id"]] = (eff_status == "Đang diễn ra")

    for cf in files["campaign_files"]:
        parsed = parse_campaign_csv(cf)
        if parsed["kind"] == "manual_keyword":
            pid = parsed.get("product_id", "")
            cname_low = parsed["campaign_name"].lower()
            extra_kws = overview_kws_by_pid.get(pid, set()) | overview_kws_by_name.get(cname_low, set())
            if cname_low in manual_status_by_name:
                c_status = manual_status_by_name[cname_low]
            elif pid in manual_active_by_pid:
                c_status = "Đang diễn ra" if manual_active_by_pid[pid] else "Tạm dừng"
            else:
                c_status = "Tạm dừng"
            analyzed = analyze_manual_campaign(parsed, rules, extra_existing_keywords=extra_kws, camp_status=c_status)
            bundle = {**parsed, **analyzed}
            if pid:
                manual_detail_by_pid[pid] = bundle
            manual_detail_by_name[cname_low] = bundle
            camp_url = _resolve_campaign_shopee_url(
                parsed["campaign_name"], parsed.get("sku_hint", ""), c_status, "manual", url_entries, product_id=pid
            )
            for mk in analyzed["mined_candidates"]:
                mk["shopee_url"] = camp_url
            all_mined_keywords.extend(analyzed["mined_candidates"])
        elif parsed["kind"] == "group_roas":
            group_detail_by_name[parsed["campaign_name"].lower()] = parsed

    all_mined_keywords.sort(key=lambda x: (x["priority"], x["conversions"], x["revenue"], x["clicks"]), reverse=True)

    # Feature 2: Cross-camp Col D zero-order waste aggregation across ACTIVE manual camps (excluding disabled_search)
    ignore_terms = rules.get("ignore_brand_keywords", ["generos"])
    waste_agg: dict[str, dict[str, Any]] = {}
    seen_waste_camps: set[str] = set()
    for bundle in list(manual_detail_by_name.values()):
        pid = bundle.get("product_id", "")
        cname = bundle["campaign_name"]
        cname_low = cname.lower()
        if cname_low in seen_waste_camps:
            continue
        seen_waste_camps.add(cname_low)
        c_status = manual_status_by_name.get(
            cname_low, "Đang diễn ra" if manual_active_by_pid.get(pid) else "Tạm dừng"
        )
        if c_status != "Đang diễn ra":
            continue
        base_slug = pid or re.sub(r"[^a-z0-9]+", "_", cname_low).strip("_")
        cid = f"{base_slug}_manual"
        cn_for_waste = camp_notes_map.get(cid) or camp_notes_map.get(bundle.get("sku_hint") or "") or {}
        if cn_for_waste.get("disabled_search"):
            continue
        camp_url = _resolve_campaign_shopee_url(
            cname, bundle.get("sku_hint", ""), c_status, "manual", url_entries, product_id=pid
        )
        for r in bundle.get("keyword_rows", []):
            sq = (r.get("search_query") or "").strip()
            kw = (r.get("keyword") or "").strip()
            if not sq or sq == "-":
                continue
            sq_norm = _norm_kw(sq)
            if is_brand_keyword(sq_norm, ignore_terms):
                continue
            we = waste_agg.setdefault(sq_norm, {
                "query": sq,
                "cost": 0.0,
                "clicks": 0.0,
                "impressions": 0.0,
                "conversions": 0.0,
                "revenue": 0.0,
                "camps": {},
            })
            we["cost"] += r["cost"]
            we["clicks"] += r["clicks"]
            we["impressions"] += r["impressions"]
            we["conversions"] += r["conversions"]
            we["revenue"] += r["revenue"]
            if r["cost"] > 0:
                ce = we["camps"].setdefault(cid, {
                    "camp_id": cid,
                    "sku_hint": bundle.get("sku_hint") or cname[:26],
                    "campaign_name": cname,
                    "shopee_url": camp_url,
                    "cost": 0.0,
                    "clicks": 0.0,
                    "keywords": set(),
                })
                ce["cost"] += r["cost"]
                ce["clicks"] += r["clicks"]
                if kw and kw != "-":
                    is_br = "mở rộng" in (r.get("keyword_type") or "").lower()
                    ce["keywords"].add(f"{kw} ({'MR' if is_br else 'CX'})")

    cross_camp_waste: list[dict[str, Any]] = []
    for we in waste_agg.values():
        camps_list = [
            {
                **cv,
                "keywords": sorted(cv["keywords"])[:3],
            }
            for cv in we["camps"].values()
            if cv["cost"] > 0
        ]
        camps_list.sort(key=lambda x: -x["cost"])
        c_cnt = len(camps_list)
        if we["conversions"] == 0 and ((c_cnt >= 2 and we["cost"] >= 8000) or we["cost"] >= 12000):
            wc = len(we["query"].split())
            tip = (
                "Cụm quá chung chung rò tiền qua Mở rộng trên nhiều camp -> chuyển các từ Mở rộng nguồn sang Chính xác hoặc ép bid sàn 720đ (Shopee không có phủ định)."
                if c_cnt >= 2
                else (
                    "Từ ngắn/quá rộng đốt tiền 0 đơn -> tắt từ Mở rộng nguồn hoặc chuyển sang Chính xác & hạ bid về 720đ."
                    if wc <= 2
                    else "Đốt tiền 0 đơn ở Cột D -> kiểm tra lại từ Mở rộng nguồn, cân nhắc tắt hoặc hạ bid sàn 720đ."
                )
            )
            cross_camp_waste.append({
                "key": _norm_kw(we["query"]),
                "query": we["query"],
                "camp_count": c_cnt,
                "is_cross_camp": c_cnt >= 2,
                "total_cost": we["cost"],
                "total_clicks": we["clicks"],
                "total_impressions": we["impressions"],
                "ctr_pct": round((we["clicks"] / we["impressions"] * 100.0) if we["impressions"] else 0.0, 2),
                "cpc": round((we["cost"] / we["clicks"]) if we["clicks"] else 0.0, 0),
                "tip": tip,
                "camps": camps_list,
            })
    cross_camp_waste.sort(key=lambda x: (1 if x["is_cross_camp"] else 0, x["total_cost"]), reverse=True)

    # Set of product_ids that have a separate single-SKU campaign (Manual or active ROAS Auto) to enforce no-parallel rule
    separate_manual_pids = set(manual_detail_by_pid.keys())
    if overview:
        for oc in overview["campaigns"]:
            if oc.get("product_id") and (
                oc.get("bid_method") == "Giá thầu Thủ công"
                or oc.get("status") == "Đang diễn ra"
            ):
                separate_manual_pids.add(oc["product_id"])

    # Merge overview campaigns with their deep details
    campaigns_merged: list[dict[str, Any]] = []
    if overview:
        for oc in overview["campaigns"]:
            if oc["status"] == "Đã dừng" and oc["cost"] == 0:
                continue
            is_manual = oc["bid_method"] == "Giá thầu Thủ công"
            no_spend_recent = _is_no_spend_recent(oc["campaign_name"], oc["bid_method"], oc["cost"])
            is_eff_active = (oc["status"] == "Đang diễn ra") and (not no_spend_recent)
            eff_status = oc["status"]
            if oc["status"] == "Đang diễn ra" and no_spend_recent:
                eff_status = f"Tạm dừng (0đ/{recent_check['days_span']} ngày)"
            kpi = classify_campaign_kpi(oc["cost"], oc["roas"], oc["conversions"], rules)

            detail = None
            if is_manual:
                detail = manual_detail_by_name.get(oc["campaign_name"].lower()) or manual_detail_by_pid.get(oc["product_id"])
            else:
                detail = group_detail_by_name.get(oc["campaign_name"].lower())

            base_slug = oc["product_id"] or re.sub(r"[^a-z0-9]+", "_", oc["campaign_name"].lower()).strip("_")
            unique_id = f"{base_slug}_{'manual' if is_manual else 'roas'}"
            if any(x["id"] == unique_id for x in campaigns_merged):
                unique_id = f"{unique_id}_{len(campaigns_merged) + 1}"

            ckey = f"{oc['campaign_name'].lower()}||{oc.get('bid_method', '')}"
            c_recent = recent_7d["by_campaign"].get(ckey) if recent_7d.get("available") else None
            c_note = camp_notes_map.get(unique_id) or camp_notes_map.get(oc.get("sku_hint") or "") or {}
            c_inv = _lookup_inventory(oc.get("product_id", ""), oc.get("sku_hint", "")) if (is_manual or oc.get("product_id")) else None

            entry: dict[str, Any] = {
                "id": unique_id,
                "campaign_name": oc["campaign_name"],
                "sku_hint": oc["sku_hint"],
                "product_id": oc["product_id"],
                "status": eff_status,
                "raw_status": oc["status"],
                "is_effectively_active": is_eff_active,
                "no_spend_recent": no_spend_recent,
                "bid_method": oc["bid_method"],
                "kind": "manual" if is_manual else "group_roas",
                "shopee_url": _resolve_campaign_shopee_url(
                    oc["campaign_name"],
                    oc["sku_hint"],
                    oc["status"],
                    "manual" if is_manual else "group_roas",
                    url_entries,
                    product_id=oc["product_id"],
                ),
                "impressions": oc["impressions"],
                "clicks": oc["clicks"],
                "ctr_pct": round(oc["ctr_pct"], 2),
                "conversions": oc["conversions"],
                "cr_pct": round(oc["cr_pct"], 2),
                "units_sold": oc["units_sold"],
                "revenue": oc["revenue"],
                "direct_revenue": oc["direct_revenue"],
                "cost": oc["cost"],
                "cpc": round(oc["cpc"], 0),
                "roas": round(oc["roas"], 2),
                "direct_roas": round(oc["direct_roas"], 2),
                "acos_pct": round(oc["acos_pct"], 2),
                "kpi": kpi,
                "recent_7d": c_recent,
                "camp_note": c_note,
                "inventory": c_inv,
                "buckets": oc["buckets"] if is_manual else None,
                "has_detail_file": detail is not None,
            }
            entry["recent_trend"] = _classify_recent_trend(
                entry,
                c_recent,
                days_span=int(recent_7d.get("days_span") or 0),
                short_range=str(recent_7d.get("short_range") or ""),
                target_roas=float(rules.get("target_roas", 9.0)),
            )

            if is_manual:
                if detail:
                    entry["buckets"] = detail["buckets"]
                    entry["diagnosis"] = diagnose_manual_buckets(
                        buckets=detail["buckets"],
                        total_cost=oc["cost"],
                        total_rev=oc["revenue"],
                        total_clicks=oc["clicks"],
                        total_conv=oc["conversions"],
                        rules=rules,
                        camp_note=c_note,
                        inventory=c_inv,
                    )
                    entry["keywords"] = detail["keywords"]
                    entry["discovery_rows"] = detail["discovery_rows"]
                    entry["brand_summary"] = detail["brand_summary"]
                    entry["mined_count"] = len(detail["mined_candidates"])
                else:
                    entry["diagnosis"] = diagnose_manual_buckets(
                        buckets=oc["buckets"],
                        total_cost=oc["cost"],
                        total_rev=oc["revenue"],
                        total_clicks=oc["clicks"],
                        total_conv=oc["conversions"],
                        rules=rules,
                        camp_note=c_note,
                        inventory=c_inv,
                    )
                    entry["keywords"] = []
                    entry["discovery_rows"] = []
                    entry["brand_summary"] = None
                    entry["mined_count"] = 0
            else:
                # Group ROAS product breakdown respecting "không chạy song song camp riêng & nhóm" + live stock
                prods_out = []
                grp_broken_active = []
                if detail:
                    for pr in detail.get("products", []):
                        is_split_history = bool(pr.get("product_id") and pr["product_id"] in separate_manual_pids)
                        pr_inv = _lookup_inventory(pr.get("product_id", ""), pr.get("sku_hint", ""))
                        flag = "OK"
                        flag_note = ""
                        if is_split_history:
                            flag = "SPLIT_HISTORY"
                            flag_note = "Đã tách ra camp riêng (số liệu ở đây là lịch sử trước ngày tách, không chạy song song)."
                        elif pr["cost"] >= 50000 and pr["conversions"] == 0:
                            flag = "BURN_ZERO"
                            flag_note = f"Đốt {fmt_vnd(pr['cost'])} ({int(pr['clicks'])} click) nhưng 0 đơn -> cân nhắc loại khỏi nhóm hoặc đổi ảnh/giá."
                        elif pr["cost"] >= 100000 and pr["roas"] < 5.0:
                            flag = "LOW_ROAS"
                            flag_note = f"Chi {fmt_vnd(pr['cost'])}, ROAS {pr['roas']:.2f} kéo tụt nhóm -> kiểm tra trang SP hoặc loại bớt."
                        elif pr["roas"] >= 9.0 and pr["conversions"] >= 2:
                            flag = "WINNER"
                            flag_note = f"Mã kéo ROAS tốt ({pr['roas']:.2f}, {int(pr['conversions'])} đơn) -> giữ làm trụ cột nhóm."
                        if not is_split_history and pr_inv and pr_inv.get("is_severe") and pr["cost"] >= 30000:
                            flag_note = f"{flag_note} [{pr_inv['badge']}]".strip()
                            grp_broken_active.append({
                                "sku": pr.get("sku_hint") or pr["name"][:24],
                                "cost": pr["cost"],
                                "roas": pr["roas"],
                                "badge": pr_inv["badge"],
                                "status": pr_inv["status"],
                            })
                        prods_out.append({
                            **pr,
                            "is_split_history": is_split_history,
                            "flag": flag,
                            "flag_note": flag_note,
                            "inventory": pr_inv,
                        })
                entry["group_products"] = prods_out
                entry["group_broken_stock"] = sorted(grp_broken_active, key=lambda x: -x["cost"])

            c_cogs, c_cogs_src = _lookup_unit_cogs(oc.get("sku_hint", ""), cogs_map)
            entry["pnl"] = _compute_campaign_pnl(entry, c_cogs, c_cogs_src, pnl_cfg, cogs_map=cogs_map)

            # Traffic Funnel (Halo Effect): % of revenue coming from cross-product purchases in shop
            rev_tot = float(oc["revenue"] or 0.0)
            rev_dir = float(oc["direct_revenue"] or 0.0)
            halo_rev = max(0.0, rev_tot - rev_dir)
            halo_pct = round((halo_rev / rev_tot * 100.0) if rev_tot > 0 else 0.0, 1)
            is_traffic_funnel = (
                rev_tot >= 500000.0
                and halo_pct >= 30.0
                and oc["clicks"] >= 40
            )
            entry["funnel"] = {
                "direct_revenue": round(rev_dir, 0),
                "halo_revenue": round(halo_rev, 0),
                "halo_pct": halo_pct,
                "is_traffic_funnel": is_traffic_funnel,
            }

            campaigns_merged.append(entry)

    # Load Shop+ live snapshot
    shop_plus_path = root_dir / "data" / "shop_plus_latest.json"
    shop_plus_raw = json.loads(shop_plus_path.read_text(encoding="utf-8")) if shop_plus_path.exists() else None
    shop_plus = analyze_shop_plus_snapshot(shop_plus_raw, rules)

    # Load 7-day x 24h Hourly Ads snapshot (if scanned)
    hourly_path = root_dir / "data" / "hourly_ads_latest.json"
    hourly_raw = json.loads(hourly_path.read_text(encoding="utf-8")) if hourly_path.exists() else None
    hourly_ads = analyze_hourly_snapshot(hourly_raw, budget_plan or default_budget_plan_december(), rules)

    # Build Prioritized Daily Care Checklist (Action Queue)
    checklist: list[dict[str, Any]] = []

    # 1. Shop+ Urgent Alerts (today's live issues!)
    for al in shop_plus.get("alerts", []):
        if al["severity"] in ("danger", "warning"):
            checklist.append({
                "id": f"shopplus_{al['campaign_id']}_{al['code']}",
                "priority": "P1_URGENT" if al["severity"] == "danger" else "P3_SHOP_PLUS",
                "category": "Shop+ Ads",
                "target": al["campaign_name"],
                "title": al["message"],
                "action": al["action"],
                "nav_tab": "shop_plus",
                "camp_id": al["campaign_id"],
            })

    # 2. Campaign-level Urgent / Optimize items (ONLY effectively active campaigns — exclude paused & 2-3d zero-spend!)
    for c in campaigns_merged:
        tier = c["kpi"]["tier"]
        is_ongoing = bool(c.get("is_effectively_active"))
        short_label = c["sku_hint"] or c["campaign_name"][:38]
        rt = c.get("recent_trend") or {}
        r7 = c.get("recent_7d")
        cn = c.get("camp_note") or {}
        inv = c.get("inventory")
        disabled_search = bool(cn.get("disabled_search"))
        low_stock = bool(cn.get("low_stock")) or bool(inv and inv.get("is_severe"))

        # 2.0 Live Stock critical alert: OUT_OF_STOCK on an active campaign!
        if is_ongoing and inv and inv.get("status") == "OUT_OF_STOCK":
            checklist.append({
                "id": f"stock_oos_{c['id']}",
                "priority": "P1_URGENT",
                "category": "📦 Hết sạch hàng",
                "target": short_label,
                "title": f"{short_label}: HẾT SẠCH TỒN KHO (0 sp) nhưng Ads vẫn đang chạy!",
                "action": "TẮT CAMP NGAY để ngừng đốt tiền cho sản phẩm đã hết hàng.",
                "nav_tab": "campaigns",
                "camp_id": c["id"],
            })

        # 2a. Recent 5-7d severe alerts (catches MTD-illusion traps like MF060125001: MTD 16.26 but 0 orders in 5 days!)
        if is_ongoing and rt.get("status") == "DEAD_RECENT":
            inv_desc = f" · Tồn thực tế: {inv['summary']}" if inv else ""
            note_desc = f" ({cn['note']})" if cn.get("note") else ""
            if low_stock and disabled_search:
                dead_action = f"Đang lẻ size & đã tắt Tìm kiếm{note_desc}{inv_desc}. Theo dõi riêng Khám phá thêm 2–3 ngày ở bid thấp (720–950đ); nếu tiếp tục 0 đơn thì tạm dừng giữ ngân sách — TUYỆT ĐỐI KHÔNG SCALE."
            elif low_stock:
                dead_action = f"Đang lẻ size{note_desc}{inv_desc}. Tắt kênh đang đốt (Tìm kiếm/Khám phá) hoặc tạm dừng hẳn cho tới khi về đủ size — TUYỆT ĐỐI KHÔNG SCALE."
            else:
                dead_action = "Cảnh báo ảo MTD! Kiểm tra ngay tồn kho / lẻ size, đối thủ giảm giá hoặc tắt kênh đang đốt (Tìm kiếm/Khám phá) — TUYỆT ĐỐI KHÔNG SCALE dù ROAS tháng cao."
            checklist.append({
                "id": f"recent_dead_{c['id']}",
                "priority": "P1_URGENT",
                "category": "⚠️ Cảnh báo 7 ngày",
                "target": short_label,
                "title": f"{short_label}: {rt['summary']}",
                "action": dead_action,
                "nav_tab": "campaigns",
                "camp_id": c["id"],
            })
        elif is_ongoing and rt.get("status") == "CRASH_RECENT" and tier != "DROP":
            checklist.append({
                "id": f"recent_crash_{c['id']}",
                "priority": "P1_URGENT",
                "category": "⚠️ Cảnh báo 7 ngày",
                "target": short_label,
                "title": f"{short_label}: {rt['summary']}",
                "action": "Phong độ tuần qua tụt mạnh (< 5.0). Kiểm tra ngay lẻ size / ảnh bìa / tắt vị trí đốt tiền (Tìm kiếm hoặc Khám phá) trước khi lỗ thêm.",
                "nav_tab": "campaigns",
                "camp_id": c["id"],
            })
        elif is_ongoing and rt.get("status") == "SLIPPING_RECENT" and tier not in ("DROP", "OPTIMIZE"):
            stock_hint = f" ({inv['badge']} — nguyên nhân không phải do thiếu hàng, ưu tiên kiểm tra bid/từ khóa)" if (inv and inv.get("status") == "HEALTHY") else (f" ({inv['summary']})" if inv else "")
            checklist.append({
                "id": f"recent_slip_{c['id']}",
                "priority": "P2_OPTIMIZE",
                "category": "📉 Tụt phong độ 7 ngày",
                "target": short_label,
                "title": f"{short_label}: {rt['summary']}",
                "action": f"Tổng tháng vẫn đạt KPI nhưng tuần gần nhất tụt < 9 — khoan tăng ngân sách; kiểm tra tồn size, lọc từ khóa/SP yếu hoặc tắt kênh đang lỗ.{stock_hint}",
                "nav_tab": "campaigns",
                "camp_id": c["id"],
            })

        # 2b. Incremental P&L Loss alert (Mục 4: MTD looks OK or active spend is losing net money in last 5-7d)
        c_pnl = c.get("pnl") or {}
        if is_ongoing and c_pnl.get("incremental_loss") and rt.get("status") not in ("DEAD_RECENT", "CRASH_RECENT"):
            rp = c_pnl.get("recent") or {}
            loss_val = rp.get("net_profit") if c_pnl.get("has_cogs") else rp.get("net_before_cogs")
            loss_label = "Lãi ròng thật" if c_pnl.get("has_cogs") else "Thực thu sau phí & Ads (chưa tính giá vốn)"
            checklist.append({
                "id": f"pnl_inc_loss_{c['id']}",
                "priority": "P1_URGENT" if c_pnl.get("is_mtd_trap_loss") else "P2_OPTIMIZE",
                "category": "💸 Lỗ P&L 7 ngày",
                "target": short_label,
                "title": (
                    f"{short_label}: Chi {fmt_vnd(rp.get('ads_cost', 0))} trong {recent_7d.get('days_span', 6)} ngày qua "
                    f"→ {loss_label} ÂM {fmt_vnd(abs(loss_val or 0))} (ROAS tuần {rp.get('roas', 0):.2f} vs tháng {c['roas']:.2f})"
                ),
                "action": "Bẫy ROAS biên (Mục 4): Phần ngân sách tăng thêm/gần đây đang âm tiền thật sau phí sàn 30,6% + thuế 1,5% + 12,7k/đơn. Hạ ngân sách hoặc lọc kênh lỗ ngay!",
                "nav_tab": "campaigns",
                "camp_id": c["id"],
            })
        elif (
            is_ongoing
            and c_pnl.get("has_cogs")
            and c["cost"] >= 200000
            and c_pnl.get("net_profit", 0) < 0
            and tier != "DROP"
            and not c_pnl.get("incremental_loss")
        ):
            be_s = f" (cần ROAS hòa vốn ≥ {c_pnl['breakeven_roas']:.2f})" if c_pnl.get("breakeven_roas") else ""
            checklist.append({
                "id": f"pnl_mtd_loss_{c['id']}",
                "priority": "P2_OPTIMIZE",
                "category": "💸 Âm Lãi Ròng",
                "target": short_label,
                "title": f"{short_label}: ROAS {c['roas']:.2f} nhưng Lãi ròng thật đang ÂM {fmt_vnd(abs(c_pnl['net_profit']))}{be_s}",
                "action": "Giá bán chiết khấu sâu hoặc ACOS đang ăn hết biên lợi nhuận. Kiểm tra lại % chiết khấu so với Giá niêm yết hoặc kéo ROAS vượt ngưỡng hòa vốn.",
                "nav_tab": "campaigns",
                "camp_id": c["id"],
            })

        # Standalone BROKEN_SIZE alert if not already surfaced in DROP / DEAD_RECENT / CRASH_RECENT
        if (
            is_ongoing
            and inv
            and inv.get("status") == "BROKEN_SIZE"
            and tier != "DROP"
            and rt.get("status") not in ("DEAD_RECENT", "CRASH_RECENT")
        ):
            checklist.append({
                "id": f"stock_broken_{c['id']}",
                "priority": "P2_OPTIMIZE",
                "category": "📦 Lẻ size nặng",
                "target": short_label,
                "title": f"{short_label}: {inv['summary']}",
                "action": "Đang lẻ size nặng (< 50% phân loại còn hàng) — khoan scale ngân sách, cân nhắc chỉ giữ kênh còn hiệu quả hoặc tạm dừng.",
                "nav_tab": "campaigns",
                "camp_id": c["id"],
            })

        if tier == "DROP" and is_ongoing:
            diag_steps = c.get("diagnosis", {}).get("steps") or []
            toggle_step = next((s for s in diag_steps if "TẮT vị trí" in s), "")
            if inv and inv.get("is_severe"):
                drop_action = (
                    f"NGUYÊN NHÂN GỐC: {inv['summary']} "
                    + (f"Ưu tiên TẠM DỪNG để cắt lỗ hoặc {toggle_step}" if toggle_step else "Nên TẠM DỪNG ngay để cắt lỗ vì quá lẻ size.")
                )
            else:
                drop_action = (
                    f"{toggle_step} Nếu sau 2–3 ngày vẫn < 5 thì tạm dừng, gom về camp nhóm hoặc test đổi sang ROAS tự động."
                    if toggle_step
                    else "Tạm dừng để cắt lỗ; gom lại về camp nhóm hoặc test đổi sang ROAS tự động."
                )
            r7_suffix = (
                f" · {recent_7d['days_span']} ngày gần nhất ROAS {r7['roas']:.2f}"
                if r7 and recent_7d.get("days_span", 0) >= 3
                else ""
            )
            inv_suffix = f" · {inv['badge']}" if inv and inv.get("is_severe") else ""
            checklist.append({
                "id": f"camp_drop_{c['id']}",
                "priority": "P1_URGENT",
                "category": "Camp SP (Báo động)",
                "target": short_label,
                "title": f"{short_label}: Chi {fmt_vnd(c['cost'])}, ROAS {c['roas']:.2f} (< 5.0){r7_suffix}{inv_suffix}",
                "action": drop_action,
                "nav_tab": "campaigns",
                "camp_id": c["id"],
            })
        elif tier == "OPTIMIZE" and is_ongoing:
            if c["kind"] == "manual":
                top_step = (c.get("diagnosis", {}).get("steps") or ["Lọc từ khóa/vị trí đốt tiền để kéo ROAS lên ≥ 9.0."])[0]
            elif c.get("product_id"):
                top_step = "Camp ROAS tự động 1 SP: tăng nhẹ Target ROAS lên 9.5–10.5 hoặc tối ưu ảnh bìa / ảnh SKU để kéo chuyển đổi về ROAS ≥ 9.0."
            else:
                top_step = "Lọc bỏ mã SP đốt tiền 0 đơn trong camp nhóm & giữ Target ROAS 9.5–10.5 để kéo ROAS nhóm lên ≥ 9.0."
            if rt.get("status") == "RECOVERING_RECENT" and r7:
                top_step = f"{top_step} (Tín hiệu tốt: {recent_7d['days_span']} ngày gần nhất đã hồi lên ROAS {r7['roas']:.2f} ≥ KPI)."
            checklist.append({
                "id": f"camp_opt_{c['id']}",
                "priority": "P2_OPTIMIZE",
                "category": "Camp SP (Vùng 5–8.9)",
                "target": short_label,
                "title": f"{short_label}: ROAS {c['roas']:.2f} (ACOS {c['acos_pct']:.1f}% — chưa đạt KPI 9.0)",
                "action": top_step,
                "nav_tab": "campaigns",
                "camp_id": c["id"],
            })

        # Keyword actions inside active manual campaigns (skip if user already disabled Search placement!)
        if c["kind"] == "manual" and is_ongoing and not disabled_search:
            drop_kws = [k for k in c.get("keywords", []) if k["action"] in ("BỎ", "BỎ / CHUYỂN CX", "BỎ / ÉP SÀN", "ĐỔI CHÍNH XÁC")]
            if drop_kws:
                names = ", ".join(k["keyword"] for k in drop_kws[:3])
                more = f" (+{len(drop_kws) - 3} từ khác)" if len(drop_kws) > 3 else ""
                checklist.append({
                    "id": f"kw_cut_{c['id']}",
                    "priority": "P2_OPTIMIZE",
                    "category": "Tối ưu Từ khóa",
                    "target": short_label,
                    "title": f"{short_label}: {len(drop_kws)} từ khóa đốt tiền ({names}{more})",
                    "action": "Tắt hoặc chuyển sang Từ khóa chính xác & ép bid về 720đ (Shopee không có phủ định).",
                    "nav_tab": "campaigns",
                    "camp_id": c["id"],
                })
            if c.get("brand_summary") and c["brand_summary"].get("still_broad"):
                checklist.append({
                    "id": f"brand_broad_{c['id']}",
                    "priority": "P2_OPTIMIZE",
                    "category": "Từ thương hiệu",
                    "target": short_label,
                    "title": f"{short_label}: Từ thương hiệu vẫn đang Mở rộng ({', '.join(c['brand_summary']['still_broad'])})",
                    "action": "Đổi sang Từ khóa chính xác (900–950đ) cho đồng bộ toàn shop.",
                    "nav_tab": "campaigns",
                    "camp_id": c["id"],
                })

        # Group ROAS burning SKUs & broken-size SKUs
        if c["kind"] == "group_roas" and is_ongoing:
            burns = [p for p in c.get("group_products", []) if p["flag"] == "BURN_ZERO"]
            if burns:
                top_b = ", ".join((p["sku_hint"] or p["name"][:28]) for p in burns[:3])
                checklist.append({
                    "id": f"grp_burn_{c['id']}",
                    "priority": "P2_OPTIMIZE",
                    "category": "Lọc Camp Nhóm",
                    "target": c["campaign_name"],
                    "title": f"Nhóm '{c['campaign_name']}': {len(burns)} mã đốt ≥50k chưa có đơn ({top_b})",
                    "action": "Kiểm tra ảnh bìa/giá/voucher hoặc loại mã yếu khỏi nhóm để kéo ROAS nhóm lên ≥ 9.0.",
                    "nav_tab": "campaigns",
                    "camp_id": c["id"],
                })
            grp_broken = [x for x in c.get("group_broken_stock", []) if x["roas"] < 9.0]
            if grp_broken:
                top_brk = ", ".join(f"{x['sku']} ({x['badge']})" for x in grp_broken[:3])
                checklist.append({
                    "id": f"grp_stock_{c['id']}",
                    "priority": "P2_OPTIMIZE",
                    "category": "📦 Lẻ size nhóm",
                    "target": c["campaign_name"],
                    "title": f"Nhóm '{c['campaign_name']}': {len(grp_broken)} mã đang lẻ size/hết hàng có chi phí ≥30k ({top_brk})",
                    "action": "Mở chi tiết nhóm để lọc bỏ các mã đã lẻ size nặng / hết hàng khỏi camp nhóm tránh kéo tụt ROAS.",
                    "nav_tab": "campaigns",
                    "camp_id": c["id"],
                })

    # 3. Keyword Mining opportunities (top converting Search Queries from ACTIVE campaigns only)
    top_conv_mined = [
        m for m in all_mined_keywords
        if m["priority"] >= 2 and m.get("camp_status") == "Đang diễn ra"
    ]
    if top_conv_mined:
        sample_q = ", ".join(m["query"] for m in top_conv_mined[:4])
        checklist.append({
            "id": f"mine_exact_{tag}",
            "priority": "P4_MINE_SCALE",
            "category": "Đúc Từ Khóa",
            "target": f"{len(top_conv_mined)} cụm cột D",
            "title": f"Có {len(top_conv_mined)} lệnh tìm kiếm có đơn/giỏ hàng chưa tạo Chính xác ({sample_q}...)",
            "action": "Mở tab 'Đúc Từ Khóa', copy và thêm làm Từ khóa chính xác mới.",
            "nav_tab": "miner",
            "camp_id": "",
        })

    waste_done_map = waste_done or {}
    pending_waste = [w for w in cross_camp_waste if not waste_done_map.get(w["key"])]
    if pending_waste:
        tot_w = sum(w["total_cost"] for w in pending_waste)
        sample_w = ", ".join(w["query"] for w in pending_waste[:3])
        x_cnt = sum(1 for w in pending_waste if w["is_cross_camp"])
        checklist.append({
            "id": f"cross_waste_{tag}",
            "priority": "P2_OPTIMIZE",
            "category": "🔥 Đốt xuyên camp",
            "target": f"{len(pending_waste)} cụm Cột D",
            "title": f"Cột D đốt {fmt_vnd(tot_w)} (0 đơn) trên {len(pending_waste)} cụm tìm kiếm" + (f" ({x_cnt} cụm rò xuyên nhiều camp: {sample_w})" if x_cnt else f" ({sample_w})"),
            "action": "Mở tab 'Đúc Từ Khóa' → mục '🔥 Đốt Tiền Xuyên Camp' để chuyển các từ Mở rộng nguồn sang Chính xác hoặc ép bid sàn 720đ.",
            "nav_tab": "miner_waste",
            "camp_id": "",
        })

    # 4. Returns & Cancellations Audit (Order.all.*.xlsx)
    ret_file = _find_returns_file(cfg)
    returns_audit = parse_orders_returns_xlsx(ret_file) if ret_file else None
    active_ads_skus = {
        (c.get("sku_hint") or "").upper()
        for c in campaigns_merged
        if c.get("is_effectively_active") and c.get("sku_hint")
    }
    if returns_audit:
        for s in returns_audit["skus"]:
            su = s["sku"].upper()
            in_ads = any(ak and (ak in su or su in ak) for ak in active_ads_skus)
            s["in_active_ads"] = in_ads
            if in_ads and (s["cancel_lines"] + s["return_lines"]) >= 3 and s["bad_rate_pct"] >= 25.0:
                checklist.append({
                    "id": f"ret_warn_{re.sub(r'[^a-z0-9]+', '_', su.lower())}",
                    "priority": "P2_OPTIMIZE",
                    "category": "Hoàn / Hủy Size",
                    "target": s["sku"],
                    "title": f"{s['sku']}: Tỷ lệ hủy/hoàn {s['bad_rate_pct']}% ({s['cancel_lines']} hủy, {s['return_lines']} hoàn)",
                    "action": f"Kiểm tra tồn size & tư vấn form cho phân loại hay bị: {', '.join(s['top_bad_variants'][:2])} trước khi đẩy mạnh Ads.",
                    "nav_tab": "scale",
                    "camp_id": "",
                })

    # Global KPI summary
    total_ads_cost = sum(c["cost"] for c in campaigns_merged)
    total_ads_rev = sum(c["revenue"] for c in campaigns_merged)
    total_ads_orders = sum(c["conversions"] for c in campaigns_merged)
    total_ads_roas = (total_ads_rev / total_ads_cost) if total_ads_cost else 0.0
    total_ads_acos = (total_ads_cost / total_ads_rev * 100.0) if total_ads_rev else 0.0

    ptbh_confirmed = (ptbh or {}).get("summary", {}).get("confirmed", {})
    shop_rev = ptbh_confirmed.get("revenue", 0.0)
    ads_rev_share = (total_ads_rev / shop_rev * 100.0) if shop_rev else 0.0
    tac_pct = (total_ads_cost / shop_rev * 100.0) if shop_rev else 0.0

    # Shop-level P&L (30.6% platform + 3% Live + 1.5% tax + 12.7k/order + Ads + exact SKU COGS)
    shop_pnl = _compute_shop_pnl(
        ptbh=ptbh,
        total_ads_cost=total_ads_cost,
        pnl_cfg=pnl_cfg,
        cogs_map=cogs_map,
        cogs_meta=cogs_meta,
    )

    # 5. Monthly KPI Pace (300tr) & Editable Budget (37tr)
    plan = budget_plan or default_budget_plan_december()
    pace_and_budget = compute_pace_and_budget(
        budget_plan=plan,
        tag=tag,
        shop_rev=shop_rev,
        ads_cost=total_ads_cost,
        ads_roas=total_ads_roas,
        ads_acos_pct=total_ads_acos,
        ads_vat_pct=float(pnl_cfg.get("ads_vat_pct", 8.0)),
    )

    # 6. 24h Delta Tracker (Today minus Yesterday MTD)
    delta_24h = _compute_delta_24h(cfg, tag, overview, ptbh, available_tags)
    if delta_24h.get("available"):
        for c in campaigns_merged:
            ckey = f"{c['campaign_name'].lower()}||{c.get('bid_method', '')}"
            c["delta_24h"] = delta_24h["by_campaign"].get(ckey)

    # PTBH organic vs Ads opportunities
    ptbh_opportunities = []
    if ptbh:
        for p in ptbh.get("products_confirmed", [])[:35]:
            in_manual = p["product_id"] in separate_manual_pids
            ptbh_opportunities.append({
                "product_id": p["product_id"],
                "product_name": p["product_name"],
                "sku_hint": p["sku_hint"],
                "revenue": p["total_revenue"],
                "orders": p["total_orders"],
                "clicks": p["total_clicks"],
                "ctr_pct": round(p["ctr_pct"], 2),
                "cr_pct": round(p["cr_pct"], 2),
                "has_separate_camp": in_manual,
                "inventory": _lookup_inventory(p["product_id"], p["sku_hint"]),
                "channels": p["channels"],
            })

    scale_plan = _compute_scale_plan(campaigns_merged, ptbh_opportunities, returns_audit, pace_and_budget)
    creative_audit = _compute_creative_audit(campaigns_merged, rules, returns_audit=returns_audit)
    report_gen_at = (overview or {}).get("meta", {}).get("Thời gian tạo báo cáo", "")
    intraday_pace = _compute_intraday_pace(pace_and_budget, delta_24h, campaigns_merged, report_gen_at, tag)
    enriched_changelog = _enrich_changelog_impact(cfg, changelog or [], available_tags, tag)

    if intraday_pace["pace_status"] == "BLEED_ALERT" or (intraday_pace["is_peak_today"] and intraday_pace["bleed_campaigns"]):
        checklist.append({
            "id": f"intraday_pace_{tag}",
            "priority": "P1_URGENT" if intraday_pace["is_peak_today"] and intraday_pace["bleed_pct"] >= 20.0 else "P2_OPTIMIZE",
            "category": "🔥 Pace Ngày Sale" if intraday_pace["is_peak_today"] else "💰 Phân Bổ Chi Tiêu",
            "target": f"Ngày {intraday_pace['day']:02d}/{intraday_pace['month']:02d}",
            "title": intraday_pace["pace_label"],
            "action": intraday_pace["pace_advice"],
            "nav_tab": "budget",
            "camp_id": "",
        })

    if pace_and_budget["upcoming_peaks"]:
        nxt = pace_and_budget["upcoming_peaks"][0]
        if nxt["days_away"] <= 3:
            healthy_winners = [
                (w["sku_hint"] or w["campaign_name"][:24])
                for w in scale_plan.get("winners", [])
                if not w.get("caution")
            ][:4]
            win_str = ", ".join(healthy_winners) if healthy_winners else "các camp đang đạt ROAS ≥ 9 cả tháng lẫn tuần gần nhất"
            checklist.append({
                "id": f"peak_prep_d{nxt['day']}",
                "priority": "P4_MINE_SCALE",
                "category": "Chuẩn Bị Ngày Sale",
                "target": f"Ngày {nxt['day']:02d}/{pace_and_budget['month']:02d}",
                "title": f"Còn {nxt['days_away']} ngày tới ngày Sale Đỏ {nxt['day']:02d}/{pace_and_budget['month']:02d} (ngân sách {fmt_vnd(nxt['allocated'])})",
                "action": f"Ưu tiên dồn ngân sách vào các camp phong độ khỏe cả tháng & tuần gần nhất ({win_str}) & kiểm tra đủ tồn kho size chủ lực.",
                "nav_tab": "budget",
                "camp_id": "",
            })

    # Attach direct shopee_url onto checklist items where applicable
    camp_url_by_id = {c["id"]: c.get("shopee_url", "") for c in campaigns_merged if c.get("shopee_url")}
    shop_plus_url_by_id = {c["campaign_id"]: c.get("url", "") for c in shop_plus.get("active_campaigns", [])}
    for chk in checklist:
        cid = chk.get("camp_id") or ""
        if chk.get("nav_tab") == "shop_plus" and cid in shop_plus_url_by_id:
            chk["shopee_url"] = shop_plus_url_by_id[cid]
        elif cid in camp_url_by_id:
            chk["shopee_url"] = camp_url_by_id[cid]
        else:
            chk["shopee_url"] = ""

    prio_order = {"P1_URGENT": 0, "P2_OPTIMIZE": 1, "P3_SHOP_PLUS": 2, "P4_MINE_SCALE": 3}
    checklist.sort(key=lambda x: prio_order.get(x["priority"], 9))

    tier_counts = defaultdict(int)
    for c in campaigns_merged:
        tier_counts[c["kpi"]["tier"]] += 1

    # 7. Real-time CSKH & Order Retention snapshot
    cskh_path = root_dir / "data" / "cskh_orders_latest.json"
    cskh_raw = json.loads(cskh_path.read_text(encoding="utf-8")) if cskh_path.exists() else None
    risk_skus_from_ret = set()
    if returns_audit:
        for s in returns_audit.get("skus", []):
            if (s["cancel_lines"] + s["return_lines"]) >= 2 and s["bad_rate_pct"] >= 20.0:
                risk_skus_from_ret.add(s["sku"].upper())
    raw_cskh_orders = (cskh_raw or {}).get("orders", [])
    cskh_orders = enrich_cskh_orders(
        raw_cskh_orders,
        high_risk_skus=risk_skus_from_ret,
        cfg=cfg,
        cskh_done=cskh_done,
        cskh_buyer_done=cskh_buyer_done,
        today_tag=tag,
        buyer_history=(returns_audit or {}).get("buyer_history"),
    )
    abandoned_cart = (cskh_raw or {}).get("abandoned_cart") or {
        "scanned_at": (cskh_raw or {}).get("scanned_at"),
        "buyer_count": None,
        "quota_remaining": "",
        "last_sent_at": "",
        "create_url": "https://banhang.shopee.vn/portal/crm/broadcast/create/shopping-cart",
        "broadcast_url": "https://banhang.shopee.vn/portal/crm/broadcast",
    }
    cskh_data = {
        "scanned_at": (cskh_raw or {}).get("scanned_at"),
        "counts": (cskh_raw or {}).get("counts", {"unpaid": 0, "toship": 0, "cancelled": 0}),
        "raw_order_count": len(raw_cskh_orders),
        "unique_buyer_count": len(cskh_orders),
        "dedup_removed_count": max(0, len(raw_cskh_orders) - len(cskh_orders)),
        "returning_customer_count": sum(1 for o in cskh_orders if o.get("is_returning_customer")),
        "orders": cskh_orders,
        "abandoned_cart": {
            **abandoned_cart,
            "templates": get_abandoned_cart_templates(),
        },
    }

    ads_vat_pct = float(pnl_cfg.get("ads_vat_pct", 8.0))
    vat_mult = 1.0 + ads_vat_pct / 100.0
    loss_rate_pct = float(shop_pnl.get("ptbh_loss_rate_pct") or 0.0)
    realize_factor = max(0.1, 1.0 - loss_rate_pct / 100.0)
    target_real_acos_pct = 11.0
    target_shopee_acos_for_11_pct = target_real_acos_pct * realize_factor / vat_mult
    target_roas_for_11_pct = (100.0 / target_shopee_acos_for_11_pct) if target_shopee_acos_for_11_pct > 0 else 0.0
    real_acos_pct = total_ads_acos * vat_mult / realize_factor

    # Annotate each campaign with Real ACOS tier (2-tier: 9.0 floor vs Real ACOS 11% ceiling)
    min_test_spend = float(rules.get("min_test_spend_vnd", 200000))
    pass_real_11_camps: list[str] = []
    buffer_9_to_real_camps: list[str] = []
    below_9_camps: list[str] = []
    for c in campaigns_merged:
        c_acos = float(c.get("acos_pct") or 0.0)
        c_roas = float(c.get("roas") or 0.0)
        c_cost = float(c.get("cost") or 0.0)
        c["real_acos_pct"] = round(c_acos * vat_mult / realize_factor, 2) if c_acos > 0 else 0.0
        if not c.get("is_effectively_active") or c_cost < min_test_spend:
            c["real_acos_tier"] = "WAIT"
        elif c_roas >= target_roas_for_11_pct:
            c["real_acos_tier"] = "PASS_REAL_11"
            pass_real_11_camps.append(c.get("sku_hint") or c["campaign_name"][:22])
        elif c_roas >= float(rules.get("target_roas", 9.0)):
            c["real_acos_tier"] = "BUFFER_9_TO_REAL"
            buffer_9_to_real_camps.append(f"{c.get('sku_hint') or c['campaign_name'][:20]} ({c_roas:.2f})")
        else:
            c["real_acos_tier"] = "BELOW_9"
            below_9_camps.append(f"{c.get('sku_hint') or c['campaign_name'][:20]} ({c_roas:.2f})")

    if real_acos_pct > target_real_acos_pct and buffer_9_to_real_camps:
        checklist.append({
            "id": f"real_acos_buffer_{tag}",
            "priority": "P2_OPTIMIZE",
            "category": "ACOS Thực 11%",
            "target": f"{len(buffer_9_to_real_camps)} camp vùng đệm 9.0–{target_roas_for_11_pct:.2f}",
            "title": f"ACOS Thực đang {real_acos_pct:.2f}% (> 11%): {len(buffer_9_to_real_camps)} camp đạt ROAS ≥ 9.0 nhưng chưa tới mốc {target_roas_for_11_pct:.2f}",
            "action": f"Giữ ngân sách vừa phải (không dồn mạnh), ép bid nhẹ & lọc từ khóa đốt ở: {', '.join(buffer_9_to_real_camps[:5])}{'…' if len(buffer_9_to_real_camps) > 5 else ''}.",
            "nav_tab": "campaigns",
            "camp_id": "",
            "shopee_url": "",
        })
        checklist.sort(key=lambda x: prio_order.get(x["priority"], 9))

    roas_if_loss_20 = round(100.0 / (target_real_acos_pct * 0.80 / vat_mult), 2)
    roas_if_loss_18 = round(100.0 / (target_real_acos_pct * 0.82 / vat_mult), 2)

    summary_out = {
        "shop_revenue": shop_rev,
        "shop_net_revenue": shop_pnl.get("shop_net_revenue", shop_rev),
        "cancelled_orders": shop_pnl.get("cancelled_orders", 0),
        "cancelled_revenue": shop_pnl.get("cancelled_revenue", 0.0),
        "returned_orders": shop_pnl.get("returned_orders", 0),
        "returned_revenue": shop_pnl.get("returned_revenue", 0.0),
        "ptbh_loss_revenue": shop_pnl.get("ptbh_loss_revenue", 0.0),
        "ptbh_loss_rate_pct": round(loss_rate_pct, 2),
        "shop_orders": ptbh_confirmed.get("orders", 0.0),
        "shop_aov": ptbh_confirmed.get("aov", 0.0),
        "shop_cr_pct": ptbh_confirmed.get("cr_pct", 0.0),
        "ads_cost": total_ads_cost,
        "ads_vat_pct": round(ads_vat_pct, 2),
        "ads_cost_with_vat": shop_pnl.get("ads_cost_with_vat", total_ads_cost * vat_mult),
        "ads_revenue": total_ads_rev,
        "ads_orders": total_ads_orders,
        "ads_roas": round(total_ads_roas, 2),
        "ads_acos_pct": round(total_ads_acos, 2),
        "real_acos_pct": round(real_acos_pct, 2),
        "target_real_acos_pct": target_real_acos_pct,
        "target_shopee_acos_for_11_pct": round(target_shopee_acos_for_11_pct, 2),
        "target_roas_for_11_pct": round(target_roas_for_11_pct, 2),
        "real_acos_plan": {
            "pass_real_11_count": len(pass_real_11_camps),
            "buffer_9_to_real_count": len(buffer_9_to_real_camps),
            "below_9_count": len(below_9_camps),
            "roas_needed_if_loss_20_pct": roas_if_loss_20,
            "roas_needed_if_loss_18_pct": roas_if_loss_18,
        },
        "ads_rev_share_pct": round(ads_rev_share, 1),
        "tacos_pct": round(tac_pct, 2),
        "real_tacos_pct": shop_pnl.get("real_tacos_pct", 0.0),
        "tier_counts": {
            "SCALE": tier_counts["SCALE"],
            "KEEP": tier_counts["KEEP"],
            "OPTIMIZE": tier_counts["OPTIMIZE"],
            "DROP": tier_counts["DROP"],
            "WAIT": tier_counts["WAIT"],
        },
        "total_campaigns": len(campaigns_merged),
        "active_campaigns": sum(1 for c in campaigns_merged if c.get("is_effectively_active")),
        "recent_7d_warnings": sum(1 for c in campaigns_merged if (c.get("recent_trend") or {}).get("is_warning")),
        "broken_stock_active_campaigns": sum(
            1 for c in campaigns_merged
            if c.get("is_effectively_active") and (c.get("inventory") or {}).get("is_severe")
        ),
    }

    executive_brief = _build_executive_brief(
        tag=tag,
        summary=summary_out,
        pace_and_budget=pace_and_budget,
        recent_7d=recent_7d,
        intraday_pace=intraday_pace,
        campaigns=campaigns_merged,
        scale_plan=scale_plan,
        cross_camp_waste=cross_camp_waste,
        waste_done=waste_done_map,
        mined_keywords=all_mined_keywords,
        creative_audit=creative_audit,
        cskh_data=cskh_data,
        returns_audit=returns_audit,
        shop_pnl=shop_pnl,
    )

    returns_audit_public = (
        {k: v for k, v in returns_audit.items() if k != "buyer_history"}
        if returns_audit
        else None
    )

    return {
        "tag": tag,
        "available_tags": available_tags,
        "date_range": (overview or {}).get("meta", {}).get("Khoảng thời gian") or (ptbh or {}).get("date_range") or tag,
        "report_generated_at": (overview or {}).get("meta", {}).get("Thời gian tạo báo cáo", ""),
        "kpi_rules": rules,
        "summary": summary_out,
        "shop_pnl": shop_pnl,
        "pnl_settings": pnl_cfg,
        "sku_cogs": cogs_map,
        "executive_brief": executive_brief,
        "inventory": {
            "available": inventory_parsed is not None,
            "file": (inventory_parsed or {}).get("file", ""),
            "updated_at": (inventory_parsed or {}).get("updated_at", ""),
            "total_products": (inventory_parsed or {}).get("total_products", 0),
            "status_counts": (inventory_parsed or {}).get("status_counts", {}),
        },
        "pace_and_budget": pace_and_budget,
        "intraday_pace": intraday_pace,
        "delta_24h": delta_24h,
        "recent_7d": recent_7d,
        "scale_plan": scale_plan,
        "creative_audit": creative_audit,
        "returns_audit": returns_audit_public,
        "cskh": cskh_data,
        "campaigns": campaigns_merged,
        "mined_keywords": all_mined_keywords,
        "cross_camp_waste": cross_camp_waste,
        "shop_plus": shop_plus,
        "hourly_ads": hourly_ads,
        "changelog_enriched": enriched_changelog,
        "ptbh": {
            "summary": (ptbh or {}).get("summary", {}),
            "traffic_channels": (ptbh or {}).get("traffic_channels", {}),
            "products": ptbh_opportunities,
            "hourly": (ptbh or {}).get("hourly_confirmed", []),
        },
        "checklist": checklist,
    }
