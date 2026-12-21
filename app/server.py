"""FastAPI server for the Generos Shopee Care Ads Workbench (100% read-only on Shopee)."""

from __future__ import annotations

import json
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.backup_sync import sync_portable_zip_to_drive
from app.downloader import download_inventory_live, run_full_sync, today_files_present
from app.engine import (
    analyze_hourly_snapshot,
    build_dashboard_payload,
    default_budget_plan_december,
    default_pnl_settings,
    discover_available_tags,
    load_config,
    normalize_pnl_settings,
)
from app.hourly_reader import scan_hourly_ads_live
from app.order_live_reader import scan_orders_realtime
from app.shop_live_reader import scan_shop_plus_live

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
STATE_FILE = DATA_DIR / "care_state.json"
WEB_DIR = ROOT_DIR / "web"

_sync_lock = threading.Lock()
_sync_state: dict[str, Any] = {
    "running": False,
    "mode": None,
    "step": 0,
    "total": 0,
    "message": "",
    "started_at": None,
    "finished_at": None,
    "error": None,
    "result": None,
}


def _start_background_sync(only_missing: bool = False, include_shop_plus: bool = True, trigger: str = "manual") -> bool:
    with _sync_lock:
        if _sync_state["running"]:
            return False
        _sync_state.update({
            "running": True,
            "mode": trigger,
            "step": 0,
            "total": 21,
            "message": "Đang khởi động trình duyệt tải báo cáo Shopee...",
            "started_at": datetime.now().strftime("%H:%M:%S %d/%m"),
            "finished_at": None,
            "error": None,
            "result": None,
        })

    def _worker() -> None:
        def _on_progress(step: int, total: int, msg: str) -> None:
            with _sync_lock:
                _sync_state["step"] = step
                _sync_state["total"] = max(1, total)
                _sync_state["message"] = msg

        try:
            res = run_full_sync(
                ROOT_DIR,
                only_missing=only_missing,
                include_shop_plus=include_shop_plus,
                progress_cb=_on_progress,
            )
            with _sync_lock:
                _sync_state["result"] = res
                _sync_state["finished_at"] = datetime.now().strftime("%H:%M:%S %d/%m")
                _sync_state["running"] = False
        except Exception as exc:
            with _sync_lock:
                _sync_state["error"] = str(exc)
                _sync_state["message"] = f"Lỗi tải báo cáo: {exc}"
                _sync_state["finished_at"] = datetime.now().strftime("%H:%M:%S %d/%m")
                _sync_state["running"] = False

    threading.Thread(target=_worker, daemon=True).start()
    return True


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Auto-download today's Excel/CSV + Shop+ if configured AND today's files don't exist yet!
    cfg = load_config(ROOT_DIR)
    if cfg.get("auto_download_if_missing_today", True) and not today_files_present(ROOT_DIR):
        _start_background_sync(only_missing=True, include_shop_plus=True, trigger="auto_startup")
    yield


app = FastAPI(title="Generos Shopee Care Ads Workbench", version="1.1.0", lifespan=lifespan)


def _load_state() -> dict[str, Any]:
    if not STATE_FILE.exists():
        st = {"checklist_done": {}, "changelog": [], "budget_plan": default_budget_plan_december()}
        _save_state(st)
        return st
    try:
        st = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if "budget_plan" not in st or not st["budget_plan"].get("days"):
            st["budget_plan"] = default_budget_plan_december()
            _save_state(st)
        return st
    except Exception:
        return {"checklist_done": {}, "changelog": [], "budget_plan": default_budget_plan_december()}


def _save_state(state: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


class ChecklistToggleReq(BaseModel):
    tag: str
    item_id: str
    done: bool


class ChangeLogReq(BaseModel):
    date: str | None = None
    target: str
    change_type: str
    note: str


class SyncReq(BaseModel):
    only_missing: bool = False
    include_shop_plus: bool = True


class BudgetSettingsReq(BaseModel):
    monthly_revenue_target: float | None = None
    daily_revenue_target: float | None = None
    monthly_ads_budget: float | None = None
    rebalance_remaining: bool = False
    current_day: int = 9


class BudgetDayReq(BaseModel):
    day: int
    allocated: float | None = None
    actual: float | None = None
    clear_actual: bool = False
    is_peak: bool | None = None
    note: str | None = None


class BudgetAutofillReq(BaseModel):
    day: int
    actual: float


class CskhDoneReq(BaseModel):
    order_sn: str
    done: bool
    buyer: str | None = None
    buyer_day_key: str | None = None
    merged_order_sns: list[str] | None = None


class CskhMarkSentReq(BaseModel):
    order_sn: str = ""
    buyer_username: str = ""
    buyer_day_key: str = ""
    merged_order_sns: list[str] | None = None
    sent: bool = True


class WasteDoneReq(BaseModel):
    query_key: str
    done: bool


class MinerDoneReq(BaseModel):
    key: str
    done: bool


class MinerBatchDoneReq(BaseModel):
    keys: list[str]
    done: bool


class CampNoteReq(BaseModel):
    camp_id: str
    low_stock: bool = False
    disabled_search: bool = False
    disabled_discovery: bool = False
    note: str = ""


class PnlSettingsReq(BaseModel):
    platform_fee_pct: float = 30.6
    livestream_extra_fee_pct: float = 3.0
    tax_pct: float = 1.5
    ads_vat_pct: float = 8.0
    fixed_order_fee_vnd: float = 5700.0
    packaging_fee_vnd: float = 7000.0
    cogs_mode: str = "pct_list_price"
    cogs_pct: float = 0.0


class SkuCogsUpdateReq(BaseModel):
    sku: str
    cogs: float


class HourlyScanReq(BaseModel):
    days: int = 7
    top_campaigns: int = 10
    campaign_id: str | None = None
    include_today: bool = False


@app.get("/api/tags")
def api_tags() -> dict[str, Any]:
    cfg = load_config(ROOT_DIR)
    return {"tags": discover_available_tags(cfg), "today_present": today_files_present(ROOT_DIR)}


@app.get("/api/dashboard")
def api_dashboard(tag: str | None = Query(default=None)) -> dict[str, Any]:
    state = _load_state()
    payload = build_dashboard_payload(
        ROOT_DIR,
        tag=tag,
        budget_plan=state.get("budget_plan"),
        camp_notes=state.get("camp_notes", {}),
        changelog=state.get("changelog", []),
        cskh_done=state.get("cskh_done", {}),
        cskh_buyer_done=state.get("cskh_buyer_done", {}),
        waste_done=state.get("waste_done", {}),
        pnl_settings=state.get("pnl_settings"),
    )
    selected_tag = payload["tag"]
    payload["checklist_done"] = state.get("checklist_done", {}).get(selected_tag, {})
    payload["cskh_done"] = state.get("cskh_done", {})
    payload["cskh_buyer_done"] = state.get("cskh_buyer_done", {})
    payload["mined_done"] = state.get("mined_done", {})
    payload["waste_done"] = state.get("waste_done", {})
    payload["camp_notes"] = state.get("camp_notes", {})
    payload["changelog"] = payload.pop("changelog_enriched", state.get("changelog", []))
    payload["last_backup_at"] = state.get("last_backup_at", "")
    payload["today_files_present"] = today_files_present(ROOT_DIR)
    return payload


@app.post("/api/pnl/settings")
def api_pnl_settings(req: PnlSettingsReq) -> dict[str, Any]:
    """Save editable Shopee operating fee structure & optional COGS % (never touches monthly_ads_budget)."""
    state = _load_state()
    cleaned = normalize_pnl_settings(req.model_dump(), ROOT_DIR)
    state["pnl_settings"] = cleaned
    _save_state(state)
    return {"ok": True, "pnl_settings": cleaned}


@app.post("/api/pnl/cogs")
def api_pnl_cogs_update(req: SkuCogsUpdateReq) -> dict[str, Any]:
    """Add or update an individual SKU's COGS (Giá vốn + VAT) in data/sku_list_prices.json."""
    sku_clean = req.sku.strip().upper()
    if not sku_clean:
        raise HTTPException(status_code=400, detail="Mã SKU không được để trống.")
    cogs_val = max(0.0, round(float(req.cogs)))
    cogs_file = DATA_DIR / "sku_list_prices.json"
    if cogs_file.exists():
        data = json.loads(cogs_file.read_text(encoding="utf-8"))
    else:
        data = {"updated_at": datetime.now().strftime("%d/%m/%Y"), "source": "Bảng Giá vốn + VAT", "prices": {}}
    prices = data.setdefault("prices", {})
    if cogs_val == 0:
        prices.pop(sku_clean, None)
    else:
        prices[sku_clean] = int(cogs_val)
    data["updated_at"] = datetime.now().strftime("%d/%m/%Y")
    cogs_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "sku": sku_clean, "cogs": int(cogs_val), "total_skus": len(prices)}


@app.post("/api/budget/settings")
def api_budget_settings(req: BudgetSettingsReq) -> dict[str, Any]:
    state = _load_state()
    bp = state["budget_plan"]
    if req.monthly_revenue_target is not None:
        bp["monthly_revenue_target"] = max(0.0, float(req.monthly_revenue_target))
    if req.daily_revenue_target is not None:
        bp["daily_revenue_target"] = max(0.0, float(req.daily_revenue_target))
    if req.monthly_ads_budget is not None:
        new_total = max(0.0, float(req.monthly_ads_budget))
        bp["monthly_ads_budget"] = new_total
        if req.rebalance_remaining:
            days = bp.get("days", [])
            fixed_sum = sum(
                float(d["actual"]) if d.get("actual") is not None else float(d["allocated"])
                for d in days
                if int(d["day"]) < req.current_day or d.get("is_peak")
            )
            rem_normal = [d for d in days if int(d["day"]) >= req.current_day and not d.get("is_peak") and d.get("actual") is None]
            if rem_normal and new_total > fixed_sum:
                per_day = round((new_total - fixed_sum) / len(rem_normal) / 10000) * 10000
                for d in rem_normal:
                    d["allocated"] = max(100000, per_day)
    _save_state(state)
    return {"ok": True, "budget_plan": bp}


@app.post("/api/budget/day")
def api_budget_day(req: BudgetDayReq) -> dict[str, Any]:
    state = _load_state()
    bp = state["budget_plan"]
    for d in bp.get("days", []):
        if int(d["day"]) == req.day:
            if req.allocated is not None:
                d["allocated"] = max(0.0, float(req.allocated))
            if req.clear_actual:
                d["actual"] = None
            elif req.actual is not None:
                d["actual"] = max(0.0, float(req.actual))
            if req.is_peak is not None:
                d["is_peak"] = bool(req.is_peak)
            if req.note is not None:
                d["note"] = req.note.strip()
            break
    # NOTE: Never overwrite monthly_ads_budget when editing individual days; monthly_ads_budget is the hard cap.
    _save_state(state)
    return {"ok": True, "budget_plan": bp}


@app.post("/api/budget/autofill-today")
def api_budget_autofill(req: BudgetAutofillReq) -> dict[str, Any]:
    state = _load_state()
    bp = state["budget_plan"]
    for d in bp.get("days", []):
        if int(d["day"]) == req.day:
            d["actual"] = max(0.0, round(float(req.actual)))
            break
    _save_state(state)
    return {"ok": True, "budget_plan": bp}


@app.post("/api/sync/full")
def api_sync_full(req: SyncReq) -> dict[str, Any]:
    started = _start_background_sync(
        only_missing=req.only_missing,
        include_shop_plus=req.include_shop_plus,
        trigger="manual",
    )
    if not started:
        return {"ok": False, "message": "Đang có tiến trình tải báo cáo đang chạy.", "status": _sync_state}
    return {"ok": True, "status": _sync_state}


@app.get("/api/sync/status")
def api_sync_status() -> dict[str, Any]:
    with _sync_lock:
        return dict(_sync_state)


@app.post("/api/stock/update-shopee")
def api_stock_update_shopee() -> dict[str, Any]:
    from .stock_updater import run_stock_update

    try:
        return run_stock_update()
    except Exception as exc:
        return {"ok": False, "message": str(exc)}


@app.post("/api/checklist/toggle")
def api_checklist_toggle(req: ChecklistToggleReq) -> dict[str, Any]:
    state = _load_state()
    by_tag = state.setdefault("checklist_done", {}).setdefault(req.tag, {})
    if req.done:
        by_tag[req.item_id] = datetime.now().strftime("%H:%M %d/%m")
    else:
        by_tag.pop(req.item_id, None)
    _save_state(state)
    return {"ok": True, "done_map": by_tag}


@app.get("/api/changelog")
def api_changelog_list() -> dict[str, Any]:
    state = _load_state()
    return {"changelog": state.get("changelog", [])}


@app.post("/api/changelog")
def api_changelog_add(req: ChangeLogReq) -> dict[str, Any]:
    state = _load_state()
    entry = {
        "id": uuid.uuid4().hex[:10],
        "date": req.date or datetime.now().strftime("%d/%m/%Y %H:%M"),
        "target": req.target.strip(),
        "change_type": req.change_type.strip(),
        "note": req.note.strip(),
    }
    state.setdefault("changelog", []).insert(0, entry)
    _save_state(state)
    return {"ok": True, "entry": entry, "changelog": state["changelog"]}


@app.delete("/api/changelog/{entry_id}")
def api_changelog_delete(entry_id: str) -> dict[str, Any]:
    state = _load_state()
    logs = state.get("changelog", [])
    state["changelog"] = [x for x in logs if x.get("id") != entry_id]
    _save_state(state)
    return {"ok": True, "changelog": state["changelog"]}


@app.post("/api/shop-plus/refresh")
def api_shop_plus_refresh() -> dict[str, Any]:
    """Trigger a 100% READ-ONLY live scan of active Shop+ Ads campaigns."""
    with _sync_lock:
        if _sync_state["running"]:
            raise HTTPException(status_code=409, detail="Đang tải báo cáo tổng, vui lòng chờ hoàn tất.")
    try:
        snapshot = scan_shop_plus_live(ROOT_DIR)
        return {"ok": True, "scanned_at": snapshot["scanned_at"], "active_count": len(snapshot["active_campaigns"])}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/hourly/refresh")
def api_hourly_refresh(req: HourlyScanReq | None = None) -> dict[str, Any]:
    """Trigger a 100% READ-ONLY fast 7-day x 24h scan for Whole Shop + Top active campaigns."""
    with _sync_lock:
        if _sync_state["running"]:
            raise HTTPException(status_code=409, detail="Đang tải báo cáo tổng, vui lòng chờ hoàn tất.")
    r = req or HourlyScanReq()
    try:
        # Prioritize top active campaigns by actual MTD spend from latest dashboard
        state = _load_state()
        dash = build_dashboard_payload(ROOT_DIR, budget_plan=state.get("budget_plan"))
        spend_map = {
            c["campaign_name"].lower(): float(c.get("cost") or 0.0)
            for c in dash.get("campaigns", [])
            if c.get("is_effectively_active")
        }
        snapshot = scan_hourly_ads_live(
            ROOT_DIR,
            days=r.days,
            top_campaigns=r.top_campaigns,
            target_campaign_id=r.campaign_id,
            include_today=r.include_today,
            spend_by_name=spend_map,
        )
        return {
            "ok": True,
            "scanned_at": snapshot["scanned_at"],
            "elapsed_sec": snapshot["elapsed_sec"],
            "date_range": snapshot["date_range"],
            "entity_count": len(snapshot.get("entities", {})),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/hourly/export-csv")
def api_hourly_export_csv(
    entity_id: str = Query(default="__shop__"),
    exclude_peak: bool = Query(default=False),
) -> Response:
    """Export 24-hour Golden Hours summary table as UTF-8 BOM CSV (opens cleanly in Excel)."""
    import csv
    import io

    hourly_path = DATA_DIR / "hourly_ads_latest.json"
    if not hourly_path.exists():
        raise HTTPException(status_code=404, detail="Chưa có dữ liệu khung giờ. Vui lòng bấm Quét Khung Giờ trước.")
    raw = json.loads(hourly_path.read_text(encoding="utf-8"))
    state = _load_state()
    cfg = load_config(ROOT_DIR)
    analyzed = analyze_hourly_snapshot(raw, state.get("budget_plan"), cfg["kpi_rules"])
    ent = analyzed["by_id"].get(entity_id) or (analyzed["entities"][0] if analyzed["entities"] else None)
    if not ent:
        raise HTTPException(status_code=404, detail="Không tìm thấy đối tượng báo cáo khung giờ.")

    rows = ent["hours_no_peak"] if exclude_peak else ent["hours_all"]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Giờ", "Đơn hàng", "% Đơn", "Chi phí (VNĐ)", "% Chi phí",
        "Doanh số (VNĐ)", "ROAS", "CPS (VNĐ/đơn)", "CPS bỏ Sale Đỏ",
        "CPM (VNĐ)", "Lượt xem", "Click", "CTR (%)", "CR (%)", "Đánh giá",
    ])
    for x in rows:
        writer.writerow([
            x["hour_label"], x["orders"], x["order_share_pct"], int(x["cost"]), x["cost_share_pct"],
            int(x["revenue"]), x["roas"], int(x["cps"]), int(x["cps_no_peak"]),
            int(x["cpm"]), x["impressions"], x["clicks"], x["ctr_pct"], x["cr_pct"], x["rating_badge"],
        ])
    csv_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    safe_slug = "".join(ch if ch.isalnum() else "_" for ch in (ent["sku_hint"] or "shop"))[:28]
    fname = f"khung_gio_24h_{safe_slug}_{datetime.now().strftime('%d%m')}.csv"
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.post("/api/inventory/refresh")
def api_inventory_refresh() -> dict[str, Any]:
    """Trigger a 100% READ-ONLY live export of Shopee 'Thông tin Bán hàng' inventory Excel."""
    with _sync_lock:
        if _sync_state["running"]:
            raise HTTPException(status_code=409, detail="Đang tải báo cáo tổng, vui lòng chờ hoàn tất.")
    try:
        res = download_inventory_live(ROOT_DIR)
        return res
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/cskh/refresh")
def api_cskh_refresh() -> dict[str, Any]:
    """Trigger a 100% READ-ONLY real-time scan of target Shopee orders for CSKH."""
    with _sync_lock:
        if _sync_state["running"]:
            raise HTTPException(status_code=409, detail="Đang tải báo cáo tổng, vui lòng chờ hoàn tất.")
    try:
        snapshot = scan_orders_realtime(ROOT_DIR)
        return {"ok": True, "scanned_at": snapshot["scanned_at"], "counts": snapshot["counts"], "total": len(snapshot["orders"])}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/cskh/toggle")
def api_cskh_toggle(req: CskhDoneReq) -> dict[str, Any]:
    state = _load_state()
    done_map = state.setdefault("cskh_done", {})
    buyer_done = state.setdefault("cskh_buyer_done", {})
    now_str = datetime.now().strftime("%H:%M %d/%m")
    today_tag = datetime.now().strftime("%d%m")
    all_sns = list(dict.fromkeys([req.order_sn] + (req.merged_order_sns or [])))
    b_key = req.buyer_day_key or (f"{req.buyer.strip().lower()}::{today_tag}" if req.buyer else "")

    if req.done:
        for sn in all_sns:
            if sn:
                done_map[sn] = now_str
        if b_key:
            buyer_done[b_key] = now_str
    else:
        for sn in all_sns:
            if sn:
                done_map.pop(sn, None)
        if b_key:
            buyer_done.pop(b_key, None)
    _save_state(state)
    return {"ok": True, "cskh_done": done_map, "cskh_buyer_done": buyer_done}


@app.get("/api/cskh/queue")
def api_cskh_queue(
    only_pending: bool = Query(default=True),
    lane: str = Query(default="all", description="all | thank_you | retain | unpaid | cancelled | toship"),
) -> dict[str, Any]:
    """Clean deduplicated CSKH message queue for external auto-chat Antigravity projects (1 buyer = max 1 msg/day)."""
    state = _load_state()
    payload = build_dashboard_payload(
        ROOT_DIR,
        budget_plan=state.get("budget_plan"),
        camp_notes=state.get("camp_notes", {}),
        cskh_done=state.get("cskh_done", {}),
        cskh_buyer_done=state.get("cskh_buyer_done", {}),
    )
    cskh = payload.get("cskh") or {}
    orders = cskh.get("orders") or []
    items = []
    for o in orders:
        if only_pending and o.get("is_done"):
            continue
        if lane == "thank_you" and o.get("action_lane") != "thank_you":
            continue
        if lane == "retain" and o.get("action_lane") != "retain":
            continue
        if lane in ("unpaid", "cancelled", "toship") and o.get("group") != lane:
            continue
        first_item = (o.get("items") or [{}])[0]
        items.append({
            "order_sn": o.get("order_sn", ""),
            "buyer_username": o.get("buyer", ""),
            "buyer_day_key": o.get("buyer_day_key", ""),
            "merged_order_count": o.get("merged_order_count", 1),
            "merged_order_sns": o.get("merged_order_sns", []),
            "lane": o.get("action_lane", "thank_you"),
            "group": o.get("group", "toship"),
            "group_label": o.get("group_label", ""),
            "is_risk_size": bool(o.get("is_risk_size")),
            "is_returning_customer": bool(o.get("is_returning_customer")),
            "past_order_count": int(o.get("past_order_count") or 0),
            "past_skus": o.get("past_skus", []),
            "amount": o.get("amount", 0),
            "product_name": first_item.get("product_name", ""),
            "variation": first_item.get("variation", ""),
            "size_charts": o.get("size_charts", []),
            "order_url": o.get("order_url", ""),
            "message": o.get("message", ""),
            "done": bool(o.get("is_done")),
            "done_at": o.get("done_at", ""),
        })
    return {
        "generated_at": datetime.now().strftime("%H:%M %d/%m/%Y"),
        "scanned_at": cskh.get("scanned_at"),
        "dedup_removed_count": cskh.get("dedup_removed_count", 0),
        "total": len(items),
        "items": items,
    }


@app.post("/api/cskh/queue/mark-sent")
def api_cskh_queue_mark_sent(req: CskhMarkSentReq) -> dict[str, Any]:
    """Webhook endpoint for external auto-chat projects to mark a buyer/order messaged (enforces 1 msg/buyer/day)."""
    today_tag = datetime.now().strftime("%d%m")
    b_key = req.buyer_day_key or (f"{req.buyer_username.strip().lower()}::{today_tag}" if req.buyer_username else "")
    toggle_req = CskhDoneReq(
        order_sn=req.order_sn,
        done=req.sent,
        buyer=req.buyer_username or None,
        buyer_day_key=b_key or None,
        merged_order_sns=req.merged_order_sns,
    )
    return api_cskh_toggle(toggle_req)


@app.post("/api/waste/toggle")
def api_waste_toggle(req: WasteDoneReq) -> dict[str, Any]:
    state = _load_state()
    done_map = state.setdefault("waste_done", {})
    if req.done:
        done_map[req.query_key] = datetime.now().strftime("%H:%M %d/%m")
    else:
        done_map.pop(req.query_key, None)
    _save_state(state)
    return {"ok": True, "waste_done": done_map}


@app.post("/api/miner/toggle")
def api_miner_toggle(req: MinerDoneReq) -> dict[str, Any]:
    state = _load_state()
    done_map = state.setdefault("mined_done", {})
    if req.done:
        done_map[req.key] = datetime.now().strftime("%H:%M %d/%m")
    else:
        done_map.pop(req.key, None)
    _save_state(state)
    return {"ok": True, "mined_done": done_map}


@app.post("/api/camp/note")
def api_camp_note(req: CampNoteReq) -> dict[str, Any]:
    state = _load_state()
    notes = state.setdefault("camp_notes", {})
    clean_note = req.note.strip()
    if not (req.low_stock or req.disabled_search or req.disabled_discovery or clean_note):
        notes.pop(req.camp_id, None)
    else:
        notes[req.camp_id] = {
            "low_stock": bool(req.low_stock),
            "disabled_search": bool(req.disabled_search),
            "disabled_discovery": bool(req.disabled_discovery),
            "note": clean_note,
            "updated_at": datetime.now().strftime("%H:%M %d/%m"),
        }
    _save_state(state)
    return {"ok": True, "camp_notes": notes}


@app.post("/api/backup/drive")
def api_backup_drive() -> dict[str, Any]:
    """Repackage portable zip (including latest care_state.json + live inventory) and sync to Google Drive."""
    res = sync_portable_zip_to_drive(ROOT_DIR)
    if res.get("drive_synced"):
        state = _load_state()
        state["last_backup_at"] = res.get("synced_at", "")
        _save_state(state)
    return res


@app.get("/api/state/export")
def api_state_export() -> JSONResponse:
    """Download complete care_state.json backup (budget plan, changelog, checklist ticks, camp notes)."""
    state = _load_state()
    fname = f"care_state_backup_{datetime.now().strftime('%d%m_%H%M')}.json"
    return JSONResponse(
        content=state,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.post("/api/state/import")
def api_state_import(payload: dict[str, Any]) -> dict[str, Any]:
    """Restore care_state.json from an exported JSON backup."""
    if not isinstance(payload, dict) or not any(
        k in payload for k in ("budget_plan", "changelog", "checklist_done", "camp_notes")
    ):
        raise HTTPException(status_code=400, detail="File JSON không đúng định dạng sao lưu Care Ads.")
    state = _load_state()
    for key in ("budget_plan", "changelog", "checklist_done", "cskh_done", "cskh_buyer_done", "mined_done", "waste_done", "camp_notes", "pnl_settings"):
        if key in payload and payload[key] is not None:
            state[key] = payload[key]
    _save_state(state)
    return {"ok": True, "message": "Đã khôi phục toàn bộ lịch sử, ngân sách 37tr, cấu hình P&L và ghi chú camp!"}


@app.post("/api/miner/toggle-batch")
def api_miner_toggle_batch(req: MinerBatchDoneReq) -> dict[str, Any]:
    state = _load_state()
    done_map = state.setdefault("mined_done", {})
    now_str = datetime.now().strftime("%H:%M %d/%m")
    for k in req.keys:
        if req.done:
            done_map[k] = now_str
        else:
            done_map.pop(k, None)
    _save_state(state)
    return {"ok": True, "mined_done": done_map}


app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(WEB_DIR / "index.html"))
