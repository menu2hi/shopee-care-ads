"""Generos CSKH Message Engine following C:\\Users\\Admin\\.gemini\\antigravity\\scratch\\shopee-chat-cskh rules."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.parsers import extract_sku_hint
from app.paths import get_size_image_dir, get_size_mapping_path

ROOT_DIR = Path(__file__).resolve().parent.parent

# SKUs that historically showed higher cancel/return rates or size sensitivity
HIGH_RISK_SIZE_SKUS = {
    "010126421MF",
    "010126422MF",
    "MF060125001",
    "030126370MF",
    "030126371MF",
    "030126375MF",
    "020125363MF",
    "020126318MF",
    "020124352MF",
    "010125321MF",
    "26375",
    "26370MF",
    "26371",
}


def load_size_chart_map(cfg: dict[str, Any] | None = None) -> dict[str, str]:
    """Parse SKU -> size chart image filename from size-mapping.md (Windows workspace or bundled data/)."""
    mapping: dict[str, str] = {}
    sm_path = get_size_mapping_path(ROOT_DIR, cfg or {})
    if not sm_path.exists():
        return mapping
    for line in sm_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.startswith("|"):
            continue
        parts = [p.strip() for p in line.strip("|").split("|")]
        if len(parts) < 3 or parts[0].lower() in ("sku", "---"):
            continue
        skus = re.findall(r"`([^`]+)`", parts[0])
        img_m = re.search(r"`([^`]+)`", parts[2])
        if not img_m:
            continue
        img_file = img_m.group(1).strip()
        for sku in skus:
            mapping[sku.strip().upper()] = img_file
    return mapping


def lookup_size_chart(sku: str, product_name: str, size_map: dict[str, str]) -> str:
    candidates = [sku.upper()] if sku else []
    hint = extract_sku_hint(product_name)
    if hint:
        candidates.append(hint.upper())
    for c in candidates:
        if not c:
            continue
        if c in size_map:
            return size_map[c]
        for k, v in size_map.items():
            if len(c) >= 5 and (c in k or k in c):
                return v
    return ""


def clean_product_short_name(product_name: str) -> str:
    """Shorten noisy Shopee SEO product title cleanly at Vietnamese SEO stop-phrases."""
    name = re.sub(r"^Generos\s+", "", product_name.strip(), flags=re.IGNORECASE)
    name = re.sub(r"\b(?:MF\d{6,}|(?:LD)?\d{6,}MF(?:CL|D|C|ON)?|\d{5}MF|\d{5})\b", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\[[^\]]+\]", "", name)
    # Trim at common Shopee SEO suffix markers so we never cut mid-phrase
    cut_pattern = r"\s+(?:Form\s|Thiết\s+kế\b|Chất\s+liệu\b|Phong\s+cách\b|Trẻ\s+trung\b|Cao\s+cấp\b|Vải\s|Basic\b|Hàn\s+quốc\b|Bộ\s+nam\s+dài\s+tay\s+thu\s+đông\b|cạp\s+chun\b|kẻ\s+vải\b|Ghi\s+LD)"
    m = re.search(cut_pattern, name, flags=re.IGNORECASE)
    if m and m.start() >= 10:
        name = name[: m.start()]
    name = re.sub(r"\s+", " ", name).strip(" -–,")
    words = name.split()
    if len(words) > 9:
        name = " ".join(words[:9])
    return name or "sản phẩm"


def clean_variation(variation: str) -> tuple[str, str]:
    """Convert raw Shopee variation like 'Nâu đậm MI026,M' or '2. Trắng,30' -> ('màu nâu đậm size M', 'M')."""
    v = re.sub(r"\[[^\]]+\]", "", variation or "").strip()
    v = re.sub(r"^Variation\s*:\s*", "", v, flags=re.IGNORECASE).strip()
    if not v:
        return "", ""

    parts = [p.strip() for p in v.split(",") if p.strip()]
    color_raw = parts[0] if parts else ""
    size_raw = parts[-1] if len(parts) >= 2 else ""

    # Clean color: strip leading '1.', '2. -', '#1', and internal codes like MI026, LD012, TM01, FI60, AM164, ATF072
    color = re.sub(r"^(?:#?\d+\s*[\.\-]*\s*)+", "", color_raw).strip()
    color = re.sub(r"\b(?:MI|LD|TM|FI|AM|AK|AD|AT|AH|VC)\d+[A-Z]*\b", "", color, flags=re.IGNORECASE)
    color = re.sub(r"\bmàu\s+", "", color, flags=re.IGNORECASE)
    color = re.sub(r"\s+", " ", color).strip(" -–").lower()

    size_token = re.sub(r"\bsize\s+", "", size_raw, flags=re.IGNORECASE).strip()

    if color and size_token:
        return f"màu {color} size {size_token}", size_token
    if color:
        return f"màu {color}", ""
    if size_token:
        return f"size {size_token}", size_token
    return v, ""


def sanitize_cskh_message(text: str) -> str:
    """Enforce Generos CSKH rules: no forbidden word 'hủy'/'huỷ', always start with 'Generos xin chào ạ'."""
    out = re.sub(r"\b(?:hủy|huỷ)\b", "chưa hoàn tất", text, flags=re.IGNORECASE)
    if not out.startswith("Generos xin chào ạ"):
        out = "Generos xin chào ạ\n" + out
    return out.strip()


def generate_generos_message(order: dict[str, Any], is_returning: bool = False) -> str:
    """Draft personalized Generos CSKH message strictly obeying shopee-chat-cskh standards.

    Rules enforced:
    - Mandatory opener: 'Generos xin chào ạ'
    - Address buyer as 'anh' (NO buyer username/name)
    - NO order ID inside message
    - Polite, concise Vietnamese with 'Dạ...' and 'ạ / nha ạ / nhé ạ', NO emojis
    - NEVER use forbidden word 'hủy' / 'huỷ'
    - NEVER mention external links, phone, Zalo, or Facebook
    """
    group = order.get("group", "toship")
    items = order.get("items") or []
    first = items[0] if items else {}
    short_prod = clean_product_short_name(first.get("product_name", "sản phẩm"))
    var_clean, size_only = clean_variation(first.get("variation", ""))
    var_phrase = f" ({var_clean})" if var_clean else ""
    extra_note = f" cùng {len(items) - 1} sản phẩm khác" if len(items) > 1 else ""
    reason_low = (order.get("reason") or "").lower()

    if group == "unpaid":
        if is_returning:
            msg = (
                "Generos xin chào ạ\n"
                f"Dạ em cảm ơn anh đã tiếp tục quay lại quan tâm mẫu {short_prod}{var_phrase}{extra_note} bên shop ạ. "
                "Nếu anh cần em kiểm tra lại size theo form quen thuộc hoặc tư vấn thêm về chất liệu, anh nhắn em ngay nha ạ."
            )
        else:
            msg = (
                "Generos xin chào ạ\n"
                f"Dạ anh còn đang quan tâm mẫu {short_prod}{var_phrase}{extra_note} bên shop không ạ? "
                "Nếu anh cần em tư vấn thêm về size, chất liệu, anh nhắn em ngay nha ạ."
            )
    elif group == "toship":
        if is_returning:
            msg = (
                "Generos xin chào ạ\n"
                f"Dạ em cảm ơn anh đã tiếp tục tin tưởng quay lại ủng hộ mẫu {short_prod}{var_phrase}{extra_note} tại Generos ạ. "
                "Shop sẽ gửi hàng sớm nhất có thể ạ."
            )
        else:
            msg = (
                "Generos xin chào ạ\n"
                f"Dạ em cảm ơn anh đã đặt mẫu {short_prod}{var_phrase}{extra_note} tại shop ạ. "
                "Shop sẽ gửi hàng sớm nhất có thể ạ."
            )
    else:
        # group == "cancelled" — NEVER use the word "hủy", keep it natural & tactful
        if is_returning:
            msg = (
                "Generos xin chào ạ\n"
                f"Dạ em cảm ơn anh đã quay lại quan tâm mẫu {short_prod}{var_phrase}{extra_note} bên shop ạ. "
                "Nếu anh cần em kiểm tra lại size theo form mình hay mặc hoặc chọn thêm màu khác, anh nhắn em hỗ trợ ngay nha ạ."
            )
        elif "thanh toán" in reason_low:
            msg = (
                "Generos xin chào ạ\n"
                f"Dạ anh còn đang quan tâm mẫu {short_prod}{var_phrase}{extra_note} bên shop không ạ? "
                "Nếu anh cần em tư vấn thêm về size, chất liệu, anh nhắn em ngay nha ạ."
            )
        elif "thay đổi" in reason_low or "đổi" in reason_low:
            msg = (
                "Generos xin chào ạ\n"
                f"Dạ anh đang muốn chọn lại màu hoặc size khác cho mẫu {short_prod}{var_phrase}{extra_note} không ạ? "
                "Anh nhắn chiều cao, cân nặng để em tư vấn chuẩn size và hỗ trợ anh đặt lại trên Shopee nha ạ."
            )
        else:
            msg = (
                "Generos xin chào ạ\n"
                f"Dạ không biết mẫu {short_prod}{var_phrase}{extra_note} có điểm nào chưa phù hợp để em hỗ trợ tư vấn thêm cho anh không ạ? "
                "Nếu cần chọn lại size hoặc xem thêm mẫu khác, anh nhắn em nha ạ."
            )

    return sanitize_cskh_message(msg)


def _extract_order_day_tag(order_sn: str, fallback_tag: str = "") -> str:
    """Extract DDMM from Shopee order_sn like '261214T92BNRP1' (YYMMDD...) -> '1412'."""
    m = re.match(r"^\d{2}(\d{2})(\d{2})", (order_sn or "").strip())
    if m:
        mm, dd = m.group(1), m.group(2)
        return f"{dd}{mm}"
    return fallback_tag


def enrich_cskh_orders(
    raw_orders: list[dict[str, Any]],
    high_risk_skus: set[str] | None = None,
    cfg: dict[str, Any] | None = None,
    cskh_done: dict[str, str] | None = None,
    cskh_buyer_done: dict[str, str] | None = None,
    today_tag: str = "",
    buyer_history: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Attach priority, Generos-compliant message, size chart, and DEDUPLICATE to 1 card per buyer.

    Deduplication rules (prevents spamming when a buyer places -> cancels -> re-places):
    - Group all orders in the scan by buyer_username.
    - If buyer has any active `unpaid` order -> keep newest `unpaid`.
    - Else if buyer has any active `toship` order -> keep newest `toship` (and absorb older cancelled/duplicate toship orders; never message cancelled duplicates if they already re-ordered!).
    - Else (only `cancelled` orders) -> keep ONLY the single newest `cancelled` order (highest order_sn).
    - Also honors daily buyer cooldown (`cskh_buyer_done[f"{buyer}::{today_tag}"]`) so each buyer receives at most 1 message per day.
    """
    size_map = load_size_chart_map(cfg)
    size_img_dir = get_size_image_dir(cfg or {})
    risk_set = {s.upper() for s in (high_risk_skus or set())} | HIGH_RISK_SIZE_SKUS
    done_orders = cskh_done or {}
    buyer_done_map = cskh_buyer_done or {}
    history_map = buyer_history or {}

    # Build buyer_done lookup also inferred from already-ticked orders on the same day
    inferred_buyer_done: dict[str, str] = dict(buyer_done_map)
    for o in raw_orders:
        sn = o.get("order_sn") or ""
        b_low = (o.get("buyer") or "").strip().lower()
        if sn and b_low and sn in done_orders:
            # Done timestamp looks like "13:32 14/12" -> extract DDMM if present
            ts = str(done_orders[sn])
            m_ts = re.search(r"(\d{2})/(\d{2})", ts)
            d_tag = f"{m_ts.group(1)}{m_ts.group(2)}" if m_ts else _extract_order_day_tag(sn, today_tag)
            if d_tag:
                inferred_buyer_done.setdefault(f"{b_low}::{d_tag}", ts)

    # Step 1: Group raw orders by buyer (fallback to order_sn if buyer missing)
    by_buyer: dict[str, list[dict[str, Any]]] = {}
    for o in raw_orders:
        b_low = (o.get("buyer") or "").strip().lower()
        key = b_low or f"__anon_{o.get('order_sn', id(o))}"
        by_buyer.setdefault(key, []).append(o)

    selected_bundles: list[tuple[dict[str, Any], list[dict[str, Any]], bool]] = []
    for _bkey, group_orders in by_buyer.items():
        # Sort newest order first (order_sn starts with YYMMDD...)
        ordered = sorted(group_orders, key=lambda x: str(x.get("order_sn") or ""), reverse=True)
        unpaids = [x for x in ordered if x.get("group") == "unpaid"]
        toships = [x for x in ordered if x.get("group") == "toship"]
        cancels = [x for x in ordered if x.get("group") == "cancelled"]

        had_replaced_cancel = False
        if unpaids:
            primary = unpaids[0]
        elif toships:
            primary = toships[0]
            had_replaced_cancel = len(cancels) > 0
        else:
            primary = ordered[0]
        selected_bundles.append((primary, ordered, had_replaced_cancel))

    enriched = []
    for o, all_buyer_orders, had_replaced_cancel in selected_bundles:
        items = list(o.get("items") or [])
        # If buyer has multiple active toship orders on the SAME day, combine their extra items into one clean summary
        if o.get("group") == "toship":
            p_day = _extract_order_day_tag(o.get("order_sn", ""), today_tag)
            for other in all_buyer_orders:
                if other.get("order_sn") != o.get("order_sn") and other.get("group") == "toship":
                    if _extract_order_day_tag(other.get("order_sn", ""), today_tag) == p_day:
                        items.extend(other.get("items") or [])

        size_charts = []
        is_risk_size = False
        skus = []
        for it in items:
            sku = (it.get("sku") or extract_sku_hint(it.get("product_name", ""))).upper()
            if sku:
                skus.append(sku)
            chart = lookup_size_chart(sku, it.get("product_name", ""), size_map)
            if chart and chart not in size_charts:
                size_charts.append(chart)
            if any(r and (r in sku or sku in r) for r in risk_set if sku):
                is_risk_size = True

        group = o.get("group", "toship")
        reason_low = (o.get("reason") or "").lower()
        buyer_low = (o.get("buyer") or "").strip().lower()
        merged_sns = [x.get("order_sn", "") for x in all_buyer_orders if x.get("order_sn")]
        merged_count = len(merged_sns)
        is_repeat_buyer = merged_count >= 2
        order_day_tag = _extract_order_day_tag(o.get("order_sn", ""), today_tag)
        effective_day_tag = today_tag or order_day_tag
        buyer_day_key = f"{buyer_low}::{effective_day_tag}" if buyer_low and effective_day_tag else ""

        # Check if this order OR any merged order OR this buyer today was already messaged
        done_at = done_orders.get(o.get("order_sn", ""), "")
        if not done_at and buyer_day_key and buyer_day_key in inferred_buyer_done:
            done_at = inferred_buyer_done[buyer_day_key]
        if not done_at:
            for sn in merged_sns:
                if sn in done_orders:
                    done_at = done_orders[sn]
                    break

        if group == "unpaid":
            prio = 1
            action_lane = "retain"
            group_label = "Chưa thanh toán"
            group_tone = "danger"
            why = "Đơn chưa thanh toán — nhắn sớm để giữ đơn & tư vấn size."
        elif group == "cancelled":
            action_lane = "retain"
            if "thay đổi" in reason_low or "thanh toán" in reason_low:
                prio = 2
                group_tone = "warning"
                why = f"Đơn chưa hoàn tất ({o.get('reason') or 'Khách đổi phân loại'}) — khả năng đặt lại cao."
            else:
                prio = 3
                group_tone = "slate"
                why = f"Đơn chưa hoàn tất ({o.get('reason') or 'Lý do khác'}) — nhắn hỏi thăm tư vấn form/size."
            if merged_count >= 2:
                why = f"Đã gộp {merged_count} đơn chưa hoàn tất cùng tài khoản thành 1 tin duy nhất. {why}"
            group_label = "Đơn chưa hoàn tất"
        else:
            action_lane = "thank_you"
            prio = 2 if is_risk_size else 4
            group_label = "Chờ lấy hàng (Cảm ơn · Mã hay lệch size)" if is_risk_size else "Chờ lấy hàng (Cảm ơn)"
            group_tone = "warning" if is_risk_size else "info"
            if had_replaced_cancel:
                why = f"Khách đã đặt lại thành công (đã tự gộp {merged_count - 1} đơn cũ chưa hoàn tất) — chỉ cần gửi 1 tin cảm ơn đơn mới này."
            elif merged_count >= 2:
                why = f"Khách đặt {merged_count} đơn — đã tự gộp để chỉ gửi 1 tin cảm ơn duy nhất trong ngày."
            elif is_risk_size:
                why = "Thuộc nhóm mã hay hoàn/lệch size — gửi 1 tin cảm ơn (có thể kèm bảng size nếu khách hỏi)."
            else:
                why = "Gửi 1 tin cảm ơn duy nhất trong ngày cho tài khoản này."

        # Check Order.all buyer history to identify returning VIP buyers (bought valid order previously!)
        bh = history_map.get(buyer_low) if buyer_low else None
        merged_set = set(merged_sns)
        past_valid_ids = [oid for oid in (bh.get("valid_order_ids") or []) if oid not in merged_set] if bh else []
        past_order_count = len(past_valid_ids)
        is_returning_customer = past_order_count >= 1
        past_skus = (bh.get("skus") or [])[:3] if (bh and is_returning_customer) else []

        if is_returning_customer:
            why = f"⭐ Khách quen (đã có {past_order_count} đơn trước đó tại shop) — đã tự đổi sang giọng tri ân khách cũ. {why}"

        o_for_msg = {**o, "items": items}
        msg = generate_generos_message(o_for_msg, is_returning=is_returning_customer)
        enriched.append({
            **o,
            "items": items,
            "skus": skus,
            "action_lane": action_lane,
            "is_risk_size": is_risk_size,
            "is_returning_customer": is_returning_customer,
            "past_order_count": past_order_count,
            "past_skus": past_skus,
            "has_active_replacement": False,
            "had_replaced_cancel": had_replaced_cancel,
            "is_repeat_buyer": is_repeat_buyer,
            "merged_order_count": merged_count,
            "merged_order_sns": merged_sns,
            "buyer_day_key": buyer_day_key,
            "order_day_tag": order_day_tag,
            "done_at": done_at,
            "is_done": bool(done_at),
            "size_charts": size_charts,
            "size_chart_dir": size_img_dir,
            "priority": prio,
            "group_label": group_label,
            "group_tone": group_tone,
            "why": why,
            "message": msg,
        })

    enriched.sort(key=lambda x: (x["priority"], -float(x.get("amount", 0))))
    return enriched


def get_abandoned_cart_templates() -> list[dict[str, Any]]:
    """4 Generos-compliant Broadcast templates for Abandoned Cart (strictly <= 250 chars per Shopee limit)."""
    templates = [
        {
            "id": "cart_voucher",
            "label": "Nhắc giỏ + Voucher (Ngày thường)",
            "text": (
                "Generos xin chào ạ\n"
                "Dạ em thấy anh có sản phẩm yêu thích trong giỏ hàng ạ. Shop gửi tặng anh mã giảm giá ưu đãi bên dưới, "
                "anh bấm lưu mã đặt sớm kẻo hết size đẹp nha ạ. Cần tư vấn size anh nhắn chiều cao, cân nặng em hỗ trợ ngay ạ."
            ),
        },
        {
            "id": "cart_sale",
            "label": "Trước ngày Sale Đỏ (11/12, 14/12...)",
            "text": (
                "Generos xin chào ạ\n"
                "Dạ đợt Sale lớn sắp tới rồi, shop gửi tặng riêng anh mã giảm giá ưu đãi cho sản phẩm anh đang lưu trong giỏ hàng ạ. "
                "Anh lưu mã đặt sớm để giữ đúng màu và size mình thích nha ạ. Cần tư vấn size anh cứ nhắn em ạ."
            ),
        },
        {
            "id": "cart_size",
            "label": "Nhắc nhẹ + Tư vấn chọn size",
            "text": (
                "Generos xin chào ạ\n"
                "Dạ anh còn đang phân vân chọn size cho sản phẩm trong giỏ hàng không ạ? "
                "Anh nhắn em chiều cao, cân nặng để em kiểm tra chuẩn size cho anh nha ạ. Shop cũng gửi kèm mã giảm giá ưu đãi ngay bên dưới cho anh ạ."
            ),
        },
        {
            "id": "cart_short",
            "label": "Ngắn gọn chốt nhanh",
            "text": (
                "Generos xin chào ạ\n"
                "Dạ shop gửi tặng anh mã giảm giá ưu đãi cho sản phẩm anh đã thêm vào giỏ hàng ạ. "
                "Anh bấm lưu mã áp ngay kẻo hết size mình chọn nha ạ."
            ),
        },
        {
            "id": "repeat_vip",
            "label": "⭐ Tri ân khách cũ (Mua lại lần 2)",
            "text": (
                "Generos xin chào ạ\n"
                "Dạ em cảm ơn anh đã tin tưởng ủng hộ Generos thời gian qua ạ. "
                "Shop gửi tặng riêng anh mã giảm giá khách quen cho đơn tiếp theo, "
                "anh lưu mã chọn thêm màu mới hoặc mẫu phối kèm nha ạ."
            ),
        },
    ]
    out = []
    for t in templates:
        clean = sanitize_cskh_message(t["text"])
        out.append({
            **t,
            "text": clean,
            "char_count": len(clean),
            "within_limit": len(clean) <= 250,
        })
    return out
