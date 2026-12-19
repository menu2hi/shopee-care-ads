"""100% READ-ONLY Playwright reader for Shopee Shop+ Ads (Dịch vụ Hiển thị Shop+)."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from app.parsers import parse_vn_currency
from app.paths import get_chrome_launch_kwargs, get_chrome_profile_dir


def _parse_shop_detail_text(
    url: str,
    camp_id: str,
    name: str,
    text: str,
    rows: list[list[str]],
    list_metrics: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Extract clean structured fields from a Shop+ Ads detail page DOM + list-table metrics."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    def _after(label: str, default: str = "") -> str:
        for i, ln in enumerate(lines):
            if ln == label and i + 1 < len(lines):
                return lines[i + 1]
        return default

    lm = list_metrics or {}
    budget = lm.get("budget_daily") or parse_vn_currency(_after("Hàng ngày", "0"))
    bid_method = _after("Phương thức đặt giá thầu", "Giá thầu Thủ công")
    competitive_bid = _after("Giá thầu cạnh tranh", "Đã tắt")
    impressions = lm.get("impressions") if "impressions" in lm else parse_vn_currency(_after("Số lượt xem", "0"))
    clicks = lm.get("clicks") if "clicks" in lm else parse_vn_currency(_after("Số lượt click", "0"))
    orders = lm.get("orders") if "orders" in lm else parse_vn_currency(_after("Sản phẩm đã bán", "0"))
    revenue = lm.get("revenue") if "revenue" in lm else parse_vn_currency(_after("Doanh Số", "0"))
    cost = lm.get("cost") if "cost" in lm else parse_vn_currency(_after("Chi phí Dịch vụ Hiển thị", "0"))
    headline = _after("Ứng dụng Shopee", "")

    keywords = []
    # In Shop+ detail table, first N rows are [checkbox, keyword, match_type, "₫1.500 Mức gợi ý ₫..."]
    # followed by N metric rows ["0% -", "₫8.100 -", "0,00 -"]
    kw_rows = [r for r in rows if len(r) >= 4 and r[2] in ("Từ khóa mở rộng", "Từ khóa chính xác")]
    metric_rows = [r for r in rows if len(r) == 3 and (r[0].endswith("-") or "%" in r[0])]

    for idx, r in enumerate(kw_rows):
        bid_str = r[3]
        bid_match = re.search(r"₫[\d\.]+", bid_str)
        sug_match = re.search(r"Mức gợi ý\s*(₫[\d\.]+)", bid_str)
        bid_val = parse_vn_currency(bid_match.group(0)) if bid_match else 0.0
        sug_val = parse_vn_currency(sug_match.group(1)) if sug_match else 0.0

        kw_cost = 0.0
        kw_roas = 0.0
        if idx < len(metric_rows):
            kw_cost = parse_vn_currency(metric_rows[idx][1])
            kw_roas = parse_vn_currency(metric_rows[idx][2])

        keywords.append({
            "keyword": r[1],
            "match_type": r[2],
            "bid": bid_val,
            "suggested_bid": sug_val,
            "cost": kw_cost,
            "roas": kw_roas,
        })

    return {
        "campaign_id": camp_id,
        "name": name,
        "url": url,
        "status": "Đang diễn ra",
        "budget_daily": budget,
        "bid_method": bid_method,
        "competitive_bid": competitive_bid,
        "headline": headline,
        "impressions": impressions,
        "clicks": clicks,
        "orders": orders,
        "revenue": revenue,
        "cost": cost,
        "keywords": keywords,
    }


def scan_shop_plus_live(root_dir: Path) -> dict[str, Any]:
    """Open Shopee Seller Center Shop+ Ads in READ-ONLY mode and capture active campaigns."""
    from playwright.sync_api import sync_playwright

    cfg = json.loads((root_dir / "config.json").read_text(encoding="utf-8"))
    profile_dir = get_chrome_profile_dir(root_dir, cfg)
    if not profile_dir.exists():
        raise FileNotFoundError(f"Chưa đăng nhập Shopee trên máy này ({profile_dir}). Vui lòng chạy 01_dang_nhap_shopee trước.")

    now = datetime.now()
    # Today 00:00 -> 23:59 local timestamp
    start_ts = int(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    end_ts = start_ts + 86399
    index_url = (
        f"https://banhang.shopee.vn/portal/marketing/pas/index"
        f"?type=shop_homepage&from={start_ts}&to={end_ts}&group=today&view_mode=classic"
    )

    active_campaigns: list[dict[str, Any]] = []
    ended_count = 0

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(**get_chrome_launch_kwargs(profile_dir))
        try:
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()
            pg.goto(index_url, wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(4000)

            if "login" in pg.url.lower() or "signin" in pg.url.lower():
                raise RuntimeError("Phiên đăng nhập Shopee đã hết hạn. Vui lòng đăng nhập lại trước khi quét live.")

            shop_tab = pg.locator("text=Dịch vụ Hiển thị Shop+").first
            if shop_tab.count() > 0 and shop_tab.is_visible():
                pg.evaluate("document.querySelectorAll('.eds-modal, .eds-modal__mask').forEach(el => el.remove())")
                shop_tab.click(force=True)
                pg.wait_for_timeout(3000)

            list_data = pg.evaluate("""() => {
                const trs = Array.from(document.querySelectorAll('.eds-table__body tr, table tbody tr'))
                  .filter(tr => tr.offsetParent !== null);
                const leftRows = [];
                const rightRows = [];
                for (const tr of trs) {
                  const links = Array.from(tr.querySelectorAll('a'))
                    .map(a => ({text: a.innerText.trim(), href: a.href}))
                    .filter(a => a.href.includes('/pas/shop/detail/'));
                  const cells = Array.from(tr.querySelectorAll('td')).map(td => td.innerText.replace(/\\s+/g, ' ').trim());
                  if (links.length > 0) {
                    leftRows.push({text: tr.innerText.replace(/\\s+/g, ' ').trim(), links});
                  } else if (cells.length >= 10) {
                    rightRows.push(cells);
                  }
                }
                return {leftRows, rightRows};
            }""")

            active_links = []
            seen_hrefs = set()
            left_rows = list_data["leftRows"]
            right_rows = list_data["rightRows"]
            for idx, r in enumerate(left_rows):
                href = r["links"][0]["href"]
                if href in seen_hrefs:
                    continue
                seen_hrefs.add(href)
                if "Đang diễn ra" in r["text"]:
                    name = next((l["text"] for l in r["links"] if l["text"]), r["text"].split("Dịch vụ")[0].strip())
                    cid_m = re.search(r"/detail/(\d+)", href)
                    lm = {}
                    if idx < len(right_rows):
                        rc = right_rows[idx]
                        lm = {
                            "budget_daily": parse_vn_currency(rc[0]),
                            "cost": parse_vn_currency(rc[2]),
                            "revenue": parse_vn_currency(rc[3]),
                            "impressions": parse_vn_currency(rc[5]),
                            "clicks": parse_vn_currency(rc[6]),
                            "orders": parse_vn_currency(rc[8]),
                        }
                    active_links.append({
                        "campaign_id": cid_m.group(1) if cid_m else "",
                        "name": name,
                        "href": f"{href}?from={start_ts}&to={end_ts}&group=today",
                        "list_metrics": lm,
                    })
                else:
                    ended_count += 1

            for item in active_links:
                pg2 = ctx.new_page()
                pg2.goto(item["href"], wait_until="domcontentloaded", timeout=60000)
                pg2.wait_for_timeout(3200)
                info = pg2.evaluate("""() => {
                    const rows = Array.from(document.querySelectorAll('.eds-table__body tr, table tbody tr'))
                      .filter(tr => tr.offsetParent !== null)
                      .map(tr => Array.from(tr.querySelectorAll('td')).map(td => td.innerText.replace(/\\s+/g, ' ').trim()))
                      .filter(cells => cells.length > 0);
                    return {url: location.href, text: document.body.innerText, rows};
                }""")
                active_campaigns.append(
                    _parse_shop_detail_text(
                        info["url"], item["campaign_id"], item["name"], info["text"], info["rows"], item["list_metrics"]
                    )
                )
                pg2.close()
        finally:
            ctx.close()

    snapshot = {
        "scanned_at": now.strftime("%d/%m/%Y %H:%M"),
        "date_label": f"Hôm nay ({now.strftime('%d/%m/%Y')})",
        "active_campaigns": active_campaigns,
        "ended_count": ended_count,
    }
    out_path = root_dir / "data" / "shop_plus_latest.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    return snapshot
