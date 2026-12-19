"""100% READ-ONLY ultra-fast 7-day x 24-hour Shopee Ads reader via in-tab get_time_graph API."""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.parsers import extract_sku_hint
from app.paths import get_chrome_launch_kwargs, get_chrome_profile_dir

TZ7 = timezone(timedelta(hours=7))


def _load_active_campaign_targets(
    root_dir: Path,
    top_campaigns: int = 10,
    target_campaign_id: str | None = None,
    spend_by_name: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Select active campaigns from data/campaign_urls.json prioritized by MTD ad spend."""
    url_file = root_dir / "data" / "campaign_urls.json"
    if not url_file.exists():
        return []
    try:
        entries = json.loads(url_file.read_text(encoding="utf-8")).get("campaigns", [])
    except Exception:
        return []

    spend_map = spend_by_name or {}
    seen_ids: set[str] = set()
    candidates: list[dict[str, Any]] = []

    for e in entries:
        cid = str(e.get("id") or "").strip()
        if not cid or not cid.isdigit() or cid in seen_ids:
            continue
        is_target = bool(target_campaign_id and cid == str(target_campaign_id).strip())
        if not is_target and e.get("status") != "Đang diễn ra":
            continue
        seen_ids.add(cid)
        name = str(e.get("name") or "").strip()
        sku = extract_sku_hint(name)
        is_group = bool(e.get("is_group")) or ("mpd" in str(e.get("kind_path") or ""))
        spend = spend_map.get(name.lower(), 0.0)
        if spend <= 0 and sku:
            for k, v in spend_map.items():
                if sku.lower() in k:
                    spend = max(spend, v)
        candidates.append({
            "campaign_id": cid,
            "name": name,
            "sku_hint": sku,
            "is_group": is_group,
            "campaign_type": "product_mpd" if is_group else "product",
            "url": str(e.get("url") or ""),
            "status": str(e.get("status") or ""),
            "mtd_spend_hint": spend,
            "is_explicit_target": is_target,
        })

    if target_campaign_id:
        return [c for c in candidates if c["is_explicit_target"]]

    candidates.sort(key=lambda x: (1 if x["is_explicit_target"] else 0, x["mtd_spend_hint"]), reverse=True)
    return candidates[: max(0, int(top_campaigns))]


def _parse_time_graph_response(js: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Parse get_time_graph JSON into {hour_str '00'..'23': metrics}."""
    by_hour: dict[str, dict[str, Any]] = {
        f"{h:02d}": {
            "impressions": 0,
            "clicks": 0,
            "cost": 0.0,
            "revenue": 0.0,
            "orders": 0,
            "direct_revenue": 0.0,
            "direct_orders": 0,
        }
        for h in range(24)
    }
    if not isinstance(js, dict) or js.get("code") != 0:
        return by_hour
    pts = (js.get("data") or {}).get("report_by_time") or []
    for pt in pts:
        ts_raw = pt.get("key")
        if not ts_raw:
            continue
        try:
            h = datetime.fromtimestamp(int(ts_raw), tz=TZ7).hour
        except Exception:
            continue
        hk = f"{h:02d}"
        m = pt.get("metrics") or {}
        slot = by_hour[hk]
        slot["impressions"] += int(m.get("impression") or 0)
        slot["clicks"] += int(m.get("click") or 0)
        slot["cost"] += round(float(m.get("cost") or 0) / 100000.0, 2)
        slot["revenue"] += round(float(m.get("broad_gmv") or 0) / 100000.0, 2)
        slot["orders"] += int(m.get("broad_order") or 0)
        slot["direct_revenue"] += round(float(m.get("direct_gmv") or 0) / 100000.0, 2)
        slot["direct_orders"] += int(m.get("direct_order") or 0)
    return by_hour


def scan_hourly_ads_live(
    root_dir: Path,
    days: int = 7,
    top_campaigns: int = 10,
    target_campaign_id: str | None = None,
    include_today: bool = False,
    spend_by_name: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Scan last N full days (24h/day) for Whole Shop + Top active campaigns via 100% READ-ONLY in-tab fetch."""
    from playwright.sync_api import sync_playwright

    t0 = time.time()
    cfg = json.loads((root_dir / "config.json").read_text(encoding="utf-8"))
    profile_dir = get_chrome_profile_dir(root_dir, cfg)
    if not profile_dir.exists():
        raise FileNotFoundError(
            f"Chưa đăng nhập Shopee trên máy này ({profile_dir}). Vui lòng chạy 01_dang_nhap_shopee trước."
        )

    days = max(1, min(14, int(days)))
    now_vn = datetime.now(TZ7)
    end_dt = now_vn if include_today else (now_vn - timedelta(days=1))
    date_list: list[dict[str, Any]] = []
    for offset in range(days - 1, -1, -1):
        d = (end_dt - timedelta(days=offset)).replace(hour=0, minute=0, second=0, microsecond=0)
        ts0 = int(d.timestamp())
        ts1 = ts0 + 86399
        date_list.append({
            "date_iso": d.strftime("%Y-%m-%d"),
            "label": d.strftime("%d/%m"),
            "day_num": d.day,
            "month_num": d.month,
            "start_time": ts0,
            "end_time": ts1,
            "is_today": d.date() == now_vn.date(),
        })

    camp_targets = _load_active_campaign_targets(
        root_dir=root_dir,
        top_campaigns=top_campaigns,
        target_campaign_id=target_campaign_id,
        spend_by_name=spend_by_name,
    )

    # Build entity scan queue: Whole Shop first (unless scanning a single specific campaign)
    entities: list[dict[str, Any]] = []
    if not target_campaign_id:
        entities.append({
            "id": "__shop__",
            "campaign_id": "",
            "name": "Toàn Shop (Tất cả Dịch vụ Hiển thị)",
            "sku_hint": "TOÀN SHOP",
            "is_shop": True,
            "is_group": False,
            "campaign_type": "new_cpc_homepage",
            "url": "https://banhang.shopee.vn/portal/marketing/pas/index?type=all",
        })
    for c in camp_targets:
        entities.append({
            "id": c["campaign_id"],
            "campaign_id": c["campaign_id"],
            "name": c["name"],
            "sku_hint": c["sku_hint"] or c["name"][:28],
            "is_shop": False,
            "is_group": c["is_group"],
            "campaign_type": c["campaign_type"],
            "url": c["url"],
        })

    out_path = root_dir / "data" / "hourly_ads_latest.json"
    existing_entities: dict[str, dict[str, Any]] = {}
    if target_campaign_id and out_path.exists():
        try:
            old = json.loads(out_path.read_text(encoding="utf-8"))
            existing_entities = old.get("entities", {})
        except Exception:
            existing_entities = {}

    results_entities: dict[str, dict[str, Any]] = dict(existing_entities)

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(**get_chrome_launch_kwargs(profile_dir))
        try:
            pg = ctx.pages[0] if ctx.pages else ctx.new_page()
            first_req: dict[str, str] = {}

            def _on_req(req) -> None:
                if "get_time_graph" in req.url and not first_req:
                    first_req["url"] = req.url
                    first_req["body"] = req.post_data or "{}"

            pg.on("request", _on_req)
            probe_day = date_list[-1]
            index_url = (
                f"https://banhang.shopee.vn/portal/marketing/pas/index"
                f"?type=all&from={probe_day['start_time']}&to={probe_day['end_time']}&group=custom"
            )
            pg.goto(index_url, wait_until="domcontentloaded", timeout=45000)

            for _ in range(45):
                if first_req:
                    break
                if "accounts.shopee.vn" in pg.url or "/login" in pg.url.lower():
                    raise RuntimeError(
                        "Phiên đăng nhập Shopee trong Chrome của tool đã hết hạn. Vui lòng đăng nhập lại trước khi quét khung giờ."
                    )
                pg.wait_for_timeout(300)
            pg.remove_listener("request", _on_req)

            if not first_req:
                raise RuntimeError("Không bắt được API get_time_graph từ trang Dịch vụ Hiển thị Shopee.")

            api_url = first_req["url"]
            base_body = json.loads(first_req["body"] or "{}")
            fingerprint = base_body.get("device_sz_fingerprint", "")

            # Build all read-only fetch jobs and execute cleanly in parallel batches of 5 inside the live tab
            for ent in entities:
                jobs = []
                for dt_info in date_list:
                    if ent["is_shop"]:
                        payload = {
                            "agg_interval": 4,
                            "campaign_type": "new_cpc_homepage",
                            "start_time": dt_info["start_time"],
                            "end_time": dt_info["end_time"],
                            "need_roi_target_setting": False,
                            "filter_params": {"campaign_type": "new_cpc_homepage"},
                            "device_sz_fingerprint": fingerprint,
                        }
                    else:
                        payload = {
                            "agg_interval": 4,
                            "campaign_type": ent["campaign_type"],
                            "start_time": dt_info["start_time"],
                            "end_time": dt_info["end_time"],
                            "need_roi_target_setting": False,
                            "need_product_npa_setting": False,
                            "filter_params": {"campaign_id": int(ent["campaign_id"])},
                            "device_sz_fingerprint": fingerprint,
                        }
                    jobs.append({"date_iso": dt_info["date_iso"], "label": dt_info["label"], "payload": payload})

                # Run all 7 days for this entity in one clean JS Promise.all (7 fast read-only POSTs)
                responses = pg.evaluate(
                    """async ({url, jobs}) => {
                        const out = [];
                        for (let i = 0; i < jobs.length; i += 4) {
                            const chunk = jobs.slice(i, i + 4);
                            const resList = await Promise.all(chunk.map(async (j) => {
                                try {
                                    const r = await fetch(url, {
                                        method: 'POST',
                                        credentials: 'include',
                                        headers: {'content-type': 'application/json'},
                                        body: JSON.stringify(j.payload),
                                    });
                                    const js = await r.json();
                                    return {date_iso: j.date_iso, label: j.label, ok: true, json: js};
                                } catch (e) {
                                    return {date_iso: j.date_iso, label: j.label, ok: false, error: String(e)};
                                }
                            }));
                            out.push(...resList);
                        }
                        return out;
                    }""",
                    {"url": api_url, "jobs": jobs},
                )

                days_map: dict[str, dict[str, dict[str, Any]]] = {}
                for r in responses:
                    days_map[r["date_iso"]] = _parse_time_graph_response(r.get("json") or {})

                results_entities[ent["id"]] = {
                    "id": ent["id"],
                    "campaign_id": ent["campaign_id"],
                    "name": ent["name"],
                    "sku_hint": ent["sku_hint"],
                    "is_shop": ent["is_shop"],
                    "is_group": ent["is_group"],
                    "url": ent["url"],
                    "days": days_map,
                }
        finally:
            ctx.close()

    elapsed_sec = round(time.time() - t0, 1)
    snapshot = {
        "scanned_at": datetime.now(TZ7).strftime("%H:%M %d/%m/%Y"),
        "elapsed_sec": elapsed_sec,
        "days_count": len(date_list),
        "date_range": f"{date_list[0]['label']} → {date_list[-1]['label']}",
        "dates": date_list,
        "entities": results_entities,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    return snapshot
