"""100% READ-ONLY real-time order scanner for Shopee Seller Center (Unpaid / To-Ship / Cancelled)."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from app.parsers import extract_sku_hint, parse_vn_currency
from app.paths import get_chrome_launch_kwargs, get_chrome_profile_dir


def _parse_order_card(text: str, href: str, group: str) -> dict[str, Any] | None:
    """Parse one <a href='/portal/sale/order/...'> card text into structured order info."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return None

    # Order SN: either "Mã đơn hàng 261208..." or two lines ["Mã đơn hàng", "261208..."]
    order_sn = ""
    for i, ln in enumerate(lines):
        m = re.search(r"Mã đơn hàng\s+([A-Z0-9]{10,})", ln)
        if m:
            order_sn = m.group(1)
            break
        if ln == "Mã đơn hàng" and i + 1 < len(lines) and re.fullmatch(r"[A-Z0-9]{10,}", lines[i + 1]):
            order_sn = lines[i + 1]
            break
    if not order_sn:
        return None

    buyer = lines[0] if lines[0] != "Mã đơn hàng" and not lines[0].startswith("Mã đơn hàng") else ""

    # Parse product items: look for lines starting with "Variation:" and pair with preceding product name
    items: list[dict[str, Any]] = []
    for i, ln in enumerate(lines):
        if ln.lower().startswith("variation:"):
            prod_name = lines[i - 1] if i >= 1 else ""
            if prod_name == order_sn or prod_name.startswith("Mã đơn hàng"):
                prod_name = ""
            sku_m = re.search(r"\[([A-Z0-9]+)", ln)
            sku = sku_m.group(1) if sku_m else extract_sku_hint(prod_name)
            qty = 1
            if i + 1 < len(lines) and re.fullmatch(r"x\d+", lines[i + 1].lower()):
                qty = int(lines[i + 1][1:])
            items.append({
                "product_name": prod_name,
                "variation": ln,
                "sku": sku,
                "qty": qty,
            })

    # Fallback if product had no variation line
    if not items:
        for ln in lines:
            if "generos" in ln.lower() or len(ln) > 35:
                items.append({
                    "product_name": ln,
                    "variation": "",
                    "sku": extract_sku_hint(ln),
                    "qty": 1,
                })
                break

    # Extract monetary amount (first ₫... line)
    amount = 0.0
    for ln in lines:
        if ln.startswith("₫"):
            amount = parse_vn_currency(ln)
            break

    # Extract reason & date for cancelled tab, or payment/ship info for toship/unpaid
    reason = ""
    date_note = ""
    payment = ""
    known_reasons = (
        "Chưa được Thanh Toán",
        "Thay đổi đơn hàng",
        "Muốn thay đổi sản phẩm",
        "Đổi ý",
        "Lý do khác",
        "Tôi không tìm thấy lý do",
        "Thay đổi địa chỉ",
        "Người mua",
    )
    for ln in lines:
        if any(r.lower() in ln.lower() for r in known_reasons) and not ln.startswith("Shopee đã chấp thuận"):
            if not reason:
                reason = ln
        if re.search(r"\d{2}/\d{2}/\d{4}", ln):
            date_note = ln
        if any(p in ln for p in ("Thanh toán khi nhận hàng", "Thẻ Tín dụng", "SPayLater", "ShopeePay", "Chuyển khoản")):
            payment = ln

    return {
        "order_sn": order_sn,
        "order_url": href,
        "buyer": buyer,
        "group": group,
        "items": items,
        "amount": amount,
        "payment": payment,
        "reason": reason,
        "date_note": date_note,
    }


def scan_orders_realtime(root_dir: Path, max_cancelled: int = 20) -> dict[str, Any]:
    """Open Shopee Seller Center Order Management in 100% READ-ONLY mode and collect target orders."""
    from playwright.sync_api import sync_playwright

    cfg = json.loads((root_dir / "config.json").read_text(encoding="utf-8"))
    profile_dir = get_chrome_profile_dir(root_dir, cfg)
    if not profile_dir.exists():
        raise FileNotFoundError(f"Chưa đăng nhập Shopee trên máy này ({profile_dir}). Vui lòng chạy 01_dang_nhap_shopee trước.")

    collected: list[dict[str, Any]] = []
    seen_sn: set[str] = set()
    counts = {"unpaid": 0, "toship": 0, "cancelled": 0}

    def _extract_cards(pg) -> list[dict[str, str]]:
        return pg.evaluate("""() => {
            return Array.from(document.querySelectorAll('a[href*="/portal/sale/order/"]'))
              .map(a => ({t: (a.innerText || '').trim(), h: a.href}))
              .filter(x => x.t.includes('Mã đơn hàng'));
        }""")

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(**get_chrome_launch_kwargs(profile_dir))
        try:
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()

            # 1. Chờ xác nhận / Chưa thanh toán (unpaid)
            pg.goto("https://banhang.shopee.vn/portal/sale/order?type=unpaid", wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(3500)
            if "login" in pg.url.lower() or "signin" in pg.url.lower():
                raise RuntimeError("Phiên đăng nhập Shopee đã hết hạn. Vui lòng chạy 01_dang_nhap_shopee.bat để đăng nhập lại.")
            for card in _extract_cards(pg):
                parsed = _parse_order_card(card["t"], card["h"], "unpaid")
                if parsed and parsed["order_sn"] not in seen_sn:
                    seen_sn.add(parsed["order_sn"])
                    collected.append(parsed)
                    counts["unpaid"] += 1

            # 2. Chờ lấy hàng (toship - all: both Chưa xử lý & Đã xử lý)
            pg.goto("https://banhang.shopee.vn/portal/sale/order?type=toship&source=all", wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(3800)
            for card in _extract_cards(pg):
                parsed = _parse_order_card(card["t"], card["h"], "toship")
                if parsed and parsed["order_sn"] not in seen_sn:
                    seen_sn.add(parsed["order_sn"])
                    collected.append(parsed)
                    counts["toship"] += 1

            # 3. Đơn chưa hoàn tất gần đây (returnrefundcancel -> tab Đơn Hủy)
            pg.goto("https://banhang.shopee.vn/portal/sale/returnrefundcancel", wait_until="domcontentloaded", timeout=60000)
            pg.wait_for_timeout(3200)
            got_it = pg.locator("button:has-text('Đã hiểu')").first
            if got_it.count() > 0 and got_it.is_visible():
                got_it.click()
                pg.wait_for_timeout(600)
            cancel_tab = pg.locator(".eds-tabs__nav-tab:has-text('Đơn Hủy')").first
            if cancel_tab.count() > 0:
                cancel_tab.click(force=True)
                pg.wait_for_timeout(3200)
            for card in _extract_cards(pg)[:max_cancelled]:
                parsed = _parse_order_card(card["t"], card["h"], "cancelled")
                if parsed and parsed["order_sn"] not in seen_sn:
                    seen_sn.add(parsed["order_sn"])
                    collected.append(parsed)
                    counts["cancelled"] += 1

            # 4. Read-only check of Abandoned Cart Broadcast audience & quota
            abandoned_cart = _scan_abandoned_cart_in_session(pg)
        finally:
            ctx.close()

    snapshot = {
        "scanned_at": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "counts": counts,
        "orders": collected,
        "abandoned_cart": abandoned_cart,
    }
    out_path = root_dir / "data" / "cskh_orders_latest.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    return snapshot


def _scan_abandoned_cart_in_session(pg) -> dict[str, Any]:
    """Read-only scan of Shopee Chat Broadcast -> Khách hàng đã thêm vào giỏ hàng (never clicks Send)."""
    info: dict[str, Any] = {
        "scanned_at": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "buyer_count": None,
        "quota_remaining": "",
        "last_sent_at": "",
        "auto_cancel_notice": "",
        "create_url": "https://banhang.shopee.vn/portal/crm/broadcast/create/shopping-cart",
        "broadcast_url": "https://banhang.shopee.vn/portal/crm/broadcast",
    }
    try:
        pg.goto("https://banhang.shopee.vn/portal/crm/broadcast", wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(3000)
        txt = pg.evaluate("() => document.body.innerText")
        # Grab last sent date of 'Khách hàng đã thêm vào giỏ hàng' if present
        m_last = re.search(r"Khách hàng đã thêm vào giỏ hàng[\s\S]{0,180}?(\d{2}:\d{2}\s+\d{2}-\d{2}-\d{4})", txt)
        if m_last:
            info["last_sent_at"] = m_last.group(1)

        # Open dropdown to read quota remaining
        create_btn = pg.locator("button:has-text('Tạo')").first
        if create_btn.count() > 0 and create_btn.is_visible():
            create_btn.click()
            pg.wait_for_timeout(1200)
            txt2 = pg.evaluate("() => document.body.innerText")
            m_q = re.search(r"Khách hàng đã thêm vào giỏ hàng[\s\S]{0,140}?Lượt Quảng Bá còn lại:\s*(\d+\s*/\s*\d+)", txt2)
            if m_q:
                info["quota_remaining"] = m_q.group(1).replace(" ", "")

        # Navigate directly to shopping-cart broadcast creation page (read-only) to read exact buyer count
        pg.goto("https://banhang.shopee.vn/portal/crm/broadcast/create/shopping-cart", wait_until="domcontentloaded", timeout=60000)
        pg.wait_for_timeout(3200)
        txt3 = pg.evaluate("() => document.body.innerText")
        m_cnt = re.search(r"Số khách hàng\s*:\s*(\d+)", txt3)
        if m_cnt:
            info["buyer_count"] = int(m_cnt.group(1))
    except Exception:
        pass
    return info
