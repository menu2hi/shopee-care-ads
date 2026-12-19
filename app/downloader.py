"""100% READ-ONLY Shopee Seller Center downloader (PTBH .xlsx + Overview .csv + Individual Camps .csv + Shop+ live)."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlencode, urlparse

from playwright.sync_api import Download, Page, sync_playwright

from app.paths import get_chrome_launch_kwargs, get_chrome_profile_dir, get_download_root
from app.shop_live_reader import _parse_shop_detail_text

GMT7 = dt.timezone(dt.timedelta(hours=7))
ProgressFn = Callable[[int, int, str], None]


def load_config(root_dir: Path) -> dict[str, Any]:
    return json.loads((root_dir / "config.json").read_text(encoding="utf-8"))


def resolve_profile_dir(root_dir: Path, cfg: dict[str, Any]) -> Path:
    return get_chrome_profile_dir(root_dir, cfg)


def resolve_dates(date_mode: str, from_str: str | None = None, to_str: str | None = None) -> tuple[dt.date, dt.date, str]:
    now = dt.datetime.now(GMT7).date()
    if from_str and to_str:
        d_from = dt.datetime.strptime(from_str, "%d/%m/%Y").date()
        d_to = dt.datetime.strptime(to_str, "%d/%m/%Y").date()
    elif date_mode == "today":
        d_from = d_to = now
    elif date_mode == "yesterday":
        d_from = d_to = now - dt.timedelta(days=1)
    else:
        d_from = now.replace(day=1)
        d_to = now
    tag = f"{d_to.day:02d}{d_to.month:02d}"
    return d_from, d_to, tag


def today_files_present(root_dir: Path) -> bool:
    """Check whether today's PTBH xlsx and Tổng quan Ads csv already exist."""
    cfg = load_config(root_dir)
    _, d_to, tag = resolve_dates(cfg.get("date_mode", "month_to_date"))
    dl_root = get_download_root(root_dir, cfg)
    ptbh = dl_root / cfg["ptbh_folder_template"].format(month=d_to.month) / f"{tag}.xlsx"
    overview = dl_root / cfg["ads_folder_template"].format(month=d_to.month) / f"tổng quan {tag}.csv"
    return ptbh.exists() and overview.exists()


def _date_to_ts(d: dt.date, end_of_day: bool = False) -> int:
    if end_of_day:
        return int(dt.datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=GMT7).timestamp())
    return int(dt.datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=GMT7).timestamp())


def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\r\n\t]+', " ", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned[:90]


def _resolve_campaign_alias(camp_name: str, cfg: dict[str, Any]) -> str:
    aliases: dict[str, str] = cfg.get("campaign_aliases", {})
    low = camp_name.lower().strip()
    for key, alias in aliases.items():
        if low == key.lower().strip():
            return _sanitize_filename(alias)
    for key, alias in sorted(aliases.items(), key=lambda kv: len(kv[0]), reverse=True):
        if key.lower() in low and len(key) >= 4:
            if key.lower() in ("quần âu", "quần short"):
                continue
            return _sanitize_filename(alias)
    short = re.sub(r"^Generos\s+", "", camp_name, flags=re.IGNORECASE).strip()
    return _sanitize_filename(short) or _sanitize_filename(camp_name)


def _ensure_logged_in(page: Page, notify: ProgressFn, timeout_sec: int = 360) -> bool:
    page.goto("https://banhang.shopee.vn/datacenter/overview", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(3500)

    def _is_logged_in_url(url: str) -> bool:
        parsed = urlparse(url)
        if parsed.netloc.lower() != "banhang.shopee.vn":
            return False
        return not any(seg in parsed.path.lower() for seg in ("/account/signin", "/signin", "/login", "/verify"))

    def _find_logged_in() -> Page | None:
        for pg in page.context.pages:
            try:
                if _is_logged_in_url(pg.url):
                    return pg
            except Exception:
                pass
        return None

    if _find_logged_in() is not None:
        return True

    notify(0, 1, "Chưa đăng nhập Shopee — vui lòng đăng nhập trong cửa sổ Chrome vừa mở...")
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        page.wait_for_timeout(2000)
        if _find_logged_in() is not None:
            page.wait_for_timeout(2500)
            return True
    return False


def _save_download(dl: Download, dest_path: Path) -> Path:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if dest_path.exists():
        dest_path.unlink()
    dl.save_as(str(dest_path))
    return dest_path


def _select_datacenter_period(page: Page, d_from: dt.date, d_to: dt.date, date_mode: str) -> None:
    picker = page.locator(".page-filters__date-picker").first
    if picker.count() == 0:
        return
    picker.click()
    page.wait_for_timeout(800)

    today = dt.datetime.now(GMT7).date()
    if date_mode == "today" or (d_from == d_to == today):
        item = page.locator("li.eds-date-shortcut-item:has-text('Hôm nay')").first
        if item.count() > 0:
            item.click()
            page.wait_for_timeout(1800)
            return

    if date_mode == "yesterday" or (d_from == d_to and d_to == today - dt.timedelta(days=1)):
        item = page.locator("li.eds-date-shortcut-item:has-text('Hôm qua')").first
        if item.count() > 0:
            item.click()
            page.wait_for_timeout(1800)
            return

    if d_from.day == 1 and d_to.day > 1:
        theo_thang = page.locator("li.eds-date-shortcut-item:has-text('Theo tháng')").first
        if theo_thang.count() > 0:
            theo_thang.hover()
            page.wait_for_timeout(700)
            m_label = f"Tháng {d_to.month}"
            cell = page.locator(f".bi-date-picker__content :text-is('{m_label}') >> visible=true").last
            if cell.count() > 0:
                cell.click()
                page.wait_for_timeout(2500)
                return

    item = page.locator("li.eds-date-shortcut-item:has-text('Hôm nay')").first
    if item.count() > 0:
        item.click()
        page.wait_for_timeout(1800)


def _download_ptbh(page: Page, d_from: dt.date, d_to: dt.date, date_mode: str, dest_path: Path) -> bool:
    page.goto("https://banhang.shopee.vn/datacenter/overview", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(4000)
    _select_datacenter_period(page, d_from, d_to, date_mode)
    dl_btn = page.locator("button.track-click-normal-export, button:has-text('Tải dữ liệu')").first
    dl_btn.wait_for(state="visible", timeout=20000)
    try:
        with page.expect_download(timeout=45000) as dl_info:
            dl_btn.click()
        _save_download(dl_info.value, dest_path)
        return True
    except Exception:
        return False


def _paused_campaigns_with_spend(overview_csv: Path) -> set[str]:
    if not overview_csv.exists():
        return set()
    spent: dict[str, float] = {}
    statuses: dict[str, str] = {}
    with open(overview_csv, "r", encoding="utf-8-sig", errors="replace") as f:
        rows = list(csv.reader(f))
    header_idx = next((i for i, r in enumerate(rows[:20]) if r and r[0].strip() == "Thứ tự"), -1)
    if header_idx < 0:
        return set()
    headers = [h.strip() for h in rows[header_idx]]
    for r in rows[header_idx + 1:]:
        if not r or not any(x.strip() for x in r):
            continue
        rd = dict(zip(headers, r))
        name = rd.get("Tên Dịch vụ Hiển thị", "").strip()
        status = rd.get("Trạng thái", "").strip()
        if not name or status in ("", "-"):
            continue
        try:
            cost = float(str(rd.get("Chi phí", "0")).replace(",", "").strip() or 0)
        except ValueError:
            cost = 0.0
        spent[name] = spent.get(name, 0.0) + cost
        statuses[name] = status
    return {n for n, c in spent.items() if c > 0 and statuses.get(n) != "Đang diễn ra"}


def _collect_table_campaigns(
    page: Page, from_ts: int, to_ts: int, filter_names: set[str] | None = None
) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    while True:
        page.evaluate("window.scrollTo(0, document.body.scrollHeight * 0.7)")
        page.wait_for_timeout(1200)
        items = page.evaluate("""() => {
            return Array.from(document.querySelectorAll('.eds-table__body a[href*="/pas/"]'))
              .map(a => ({
                text: (a.innerText || '').replace(/\\s+/g, ' ').trim(),
                href: a.getAttribute('href') || ''
              }))
              .filter(x => (x.href.includes('/pas/product/') || x.href.includes('/pas/group/'))
                        && !x.href.includes('showDiagnosis')
                        && x.text && x.text !== '...');
        }""")
        for item in items:
            href = item["href"]
            m = re.search(r"/pas/(?:product/[^/]+|group)/(\d+)", href)
            cid = m.group(1) if m else href
            if cid in seen_ids:
                continue
            if filter_names is not None and item["text"] not in filter_names:
                continue
            seen_ids.add(cid)
            full_url = href if href.startswith("http") else f"https://banhang.shopee.vn{href}"
            full_url = re.sub(r"from=\d+", f"from={from_ts}", full_url)
            full_url = re.sub(r"to=\d+", f"to={to_ts}", full_url)
            if "from=" not in full_url:
                sep = "&" if "?" in full_url else "?"
                full_url = f"{full_url}{sep}from={from_ts}&to={to_ts}"
            results.append({"id": cid, "name": item["text"], "url": full_url})

        next_btn = page.locator("button.eds-pager__button-next:not(.eds-button--disabled):not([disabled])").first
        if next_btn.count() > 0 and next_btn.is_visible():
            next_btn.click()
            page.wait_for_timeout(2500)
        else:
            break
    return results


def _download_overview_and_collect(
    page: Page, d_from: dt.date, d_to: dt.date, dest_path: Path, skip_if_exists: bool = False
) -> list[dict[str, str]]:
    from_ts = _date_to_ts(d_from, end_of_day=False)
    to_ts = _date_to_ts(d_to, end_of_day=True)
    params = urlencode({
        "source_page_id": "1",
        "from": str(from_ts),
        "to": str(to_ts),
        "type": "new_cpc_homepage",
        "group": "custom",
        "view_mode": "classic",
    })
    url = f"https://banhang.shopee.vn/portal/marketing/pas/index?{params}"
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(4500)

    if not (skip_if_exists and dest_path.exists()):
        # Dismiss any Shopee promotional/announcement modal blocking pointer events
        for _ in range(3):
            mask = page.locator(".eds-modal__mask >> visible=true")
            if mask.count() == 0:
                break
            close_btn = page.locator(".eds-modal__close >> visible=true, .eds-modal button:has-text('Đóng') >> visible=true, .eds-modal button:has-text('Bỏ qua') >> visible=true").first
            if close_btn.count() > 0:
                try:
                    close_btn.click(timeout=2000)
                except Exception:
                    pass
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)
        page.evaluate("document.querySelectorAll('.eds-modal, .eds-modal__mask').forEach(el => el.remove())")

        dl_btn = page.locator("[data-testid='export-data-dropdown-trigger'], button:has-text('Tải dữ liệu')").first
        dl_btn.wait_for(state="visible", timeout=20000)
        dl_btn.click(force=True)
        page.wait_for_timeout(700)

        opt = page.locator(".eds-dropdown-item:has-text('Dữ liệu cấp độ Từ khóa và Vị trí') >> visible=true").first
        opt.wait_for(state="visible", timeout=10000)
        opt.click()
        page.wait_for_timeout(1000)

        confirm_btn = page.locator(".eds-modal button:has-text('Xác nhận') >> visible=true").first
        if confirm_btn.count() > 0:
            confirm_btn.click()
            page.wait_for_timeout(1500)

        deadline = time.time() + 120
        while time.time() < deadline:
            pop = page.locator(".export-button-popover >> visible=true").first
            if pop.count() == 0:
                queue_btn = page.locator("[data-testid='export-data-dropdown-trigger'] + button").first
                if queue_btn.count() > 0 and queue_btn.is_visible():
                    queue_btn.click()
                    page.wait_for_timeout(1000)
                    pop = page.locator(".export-button-popover >> visible=true").first
            if pop.count() > 0:
                first_item = pop.locator("[data-testid='export-data-result-item']").first
                if first_item.count() > 0:
                    item_dl_btn = first_item.locator("button:has-text('Tải dữ liệu')").first
                    if item_dl_btn.count() > 0 and item_dl_btn.is_visible():
                        try:
                            with page.expect_download(timeout=30000) as dl_info:
                                item_dl_btn.click()
                            _save_download(dl_info.value, dest_path)
                            break
                        except Exception:
                            pass
            page.wait_for_timeout(2000)

        page.keyboard.press("Escape")
        page.wait_for_timeout(400)

    tab = page.locator(".eds-tabs__nav-tab:has-text('Chiến Dịch Nhóm & Chiến Dịch Đơn')").first
    tab.scroll_into_view_if_needed()
    tab.click()
    page.wait_for_timeout(2500)

    campaigns: list[dict[str, str]] = []
    seen_cids: set[str] = set()

    ongoing_radio = page.locator(".eds-radio-button:has-text('Đang diễn ra')").first
    if ongoing_radio.count() > 0 and ongoing_radio.is_visible():
        ongoing_radio.click()
        page.wait_for_timeout(2500)
    for c in _collect_table_campaigns(page, from_ts, to_ts):
        if c["id"] not in seen_cids:
            seen_cids.add(c["id"])
            campaigns.append(c)

    paused_names = _paused_campaigns_with_spend(dest_path)
    if paused_names:
        paused_radio = page.locator(".eds-radio-button:has-text('Tạm dừng')").first
        if paused_radio.count() > 0 and paused_radio.is_visible():
            paused_radio.click()
            page.wait_for_timeout(2500)
            for c in _collect_table_campaigns(page, from_ts, to_ts, filter_names=paused_names):
                if c["id"] not in seen_cids:
                    seen_cids.add(c["id"])
                    campaigns.append(c)

    # Persist direct Shopee campaign URLs for 1-click access from the Care Ads dashboard
    try:
        url_cache_path = dest_path.parent
        # Resolve project data dir cleanly from this file's location
        proj_root = Path(__file__).resolve().parent.parent
        cache_file = proj_root / "data" / "campaign_urls.json"
        existing = []
        if cache_file.exists():
            existing = json.loads(cache_file.read_text(encoding="utf-8")).get("campaigns", [])
        by_id = {str(x["id"]): x for x in existing if x.get("id")}
        for c in campaigns:
            m = re.search(r"/pas/(product/[^/]+|group)/(\d+)", c["url"])
            if not m:
                continue
            kind_path, cid = m.group(1), m.group(2)
            by_id[cid] = {
                "id": cid,
                "name": c["name"],
                "kind_path": kind_path,
                "is_manual": kind_path == "product/manual",
                "is_group": "mpd" in kind_path or kind_path == "group",
                "status": "Tạm dừng" if c["name"] in paused_names else "Đang diễn ra",
                "url": f"https://banhang.shopee.vn/portal/marketing/pas/{kind_path}/{cid}",
            }
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(
            json.dumps(
                {"updated_at": dt.datetime.now(GMT7).strftime("%d/%m/%Y %H:%M"), "campaigns": list(by_id.values())},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except Exception:
        pass

    return campaigns


def _download_single_campaign(page: Page, camp: dict[str, str], dest_path: Path, max_attempts: int = 3) -> bool:
    for _ in range(1, max_attempts + 1):
        try:
            page.goto(camp["url"], wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(3800)
            dl_btn = page.locator("button.export-file-btn, button:has-text('Tải dữ liệu')").first
            dl_btn.wait_for(state="visible", timeout=20000)
            dl_btn.scroll_into_view_if_needed()
            page.wait_for_timeout(400)
            with page.expect_download(timeout=65000) as dl_info:
                dl_btn.click()
            _save_download(dl_info.value, dest_path)
            return True
        except Exception:
            page.wait_for_timeout(1800)
    return False


def _scan_shop_plus_in_session(page: Page, root_dir: Path) -> int:
    """Reuse the open read-only browser session to refresh Shop+ Ads snapshot."""
    now = dt.datetime.now(GMT7)
    start_ts = int(now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    end_ts = start_ts + 86399
    index_url = (
        f"https://banhang.shopee.vn/portal/marketing/pas/index"
        f"?type=shop_homepage&from={start_ts}&to={end_ts}&group=today&view_mode=classic"
    )
    page.goto(index_url, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(3500)
    shop_tab = page.locator("text=Dịch vụ Hiển thị Shop+").first
    if shop_tab.count() > 0 and shop_tab.is_visible():
        shop_tab.click()
        page.wait_for_timeout(2500)

    list_data = page.evaluate("""() => {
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

    from app.parsers import parse_vn_currency

    active_links = []
    ended_count = 0
    seen = set()
    left_rows = list_data["leftRows"]
    right_rows = list_data["rightRows"]
    for idx, r in enumerate(left_rows):
        href = r["links"][0]["href"]
        if href in seen:
            continue
        seen.add(href)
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

    active_campaigns = []
    for item in active_links:
        page.goto(item["href"], wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        info = page.evaluate("""() => {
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

    snapshot = {
        "scanned_at": now.strftime("%d/%m/%Y %H:%M"),
        "date_label": f"Hôm nay ({now.strftime('%d/%m/%Y')})",
        "active_campaigns": active_campaigns,
        "ended_count": ended_count,
    }
    out_path = root_dir / "data" / "shop_plus_latest.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(active_campaigns)


def _download_inventory_sales_info(page: Page, dest_path: Path, root_dir: Path) -> bool:
    """100% READ-ONLY export of 'Thông tin Bán hàng' (live inventory by variant) from Shopee Mass Update."""
    page.goto(
        "https://banhang.shopee.vn/portal/product-mass/mass-update/download",
        wait_until="domcontentloaded",
        timeout=60000,
    )
    page.wait_for_timeout(4000)

    def _get_rows() -> list[dict[str, Any]]:
        return page.evaluate("""() => {
            const rows = Array.from(document.querySelectorAll('table tbody tr, .eds-table__body tr'))
              .filter(tr => tr.offsetParent !== null);
            return rows.map((tr, idx) => {
              const cells = Array.from(tr.querySelectorAll('td')).map(td => td.innerText.replace(/\\s+/g, ' ').trim());
              const btn = tr.querySelector('button');
              return {
                idx,
                cells,
                hasBtn: !!btn,
                btnText: btn ? btn.innerText.trim() : '',
                btnDisabled: btn ? (btn.disabled || btn.className.includes('disabled')) : true
              };
            }).filter(r => r.cells.length >= 3);
        }""")

    before_rows = _get_rows()
    before_top_file = before_rows[0]["cells"][2] if before_rows else ""

    radio = page.locator("label:has-text('Thông tin Bán hàng'), .eds-radio:has-text('Thông tin Bán hàng')").first
    radio.wait_for(state="visible", timeout=15000)
    radio.click()
    page.wait_for_timeout(700)

    gen_btn = page.locator("button.eds-button--primary:has-text('Tải về')").first
    gen_btn.wait_for(state="visible", timeout=15000)
    gen_btn.click()
    page.wait_for_timeout(2000)

    today_str = dt.datetime.now(GMT7).strftime("%d/%m/%Y")
    deadline = time.time() + 90
    while time.time() < deadline:
        cur_rows = _get_rows()
        if cur_rows:
            top = cur_rows[0]
            top_date = top["cells"][0] if len(top["cells"]) > 0 else ""
            top_type = top["cells"][1] if len(top["cells"]) > 1 else ""
            top_file = top["cells"][2] if len(top["cells"]) > 2 else ""
            is_new = (top_file and top_file != "-" and top_file != before_top_file) or (
                today_str in top_date and top_file and top_file != "-" and top_file != before_top_file
            )
            if is_new and "Bán hàng" in top_type and top["hasBtn"] and not top["btnDisabled"] and "Tải" in top["btnText"]:
                row_btn = page.locator("table tbody tr, .eds-table__body tr").first.locator("button:has-text('Tải')").first
                with page.expect_download(timeout=45000) as dl_info:
                    row_btn.click()
                _save_download(dl_info.value, dest_path)
                bundled = root_dir / "data" / "inventory_latest.xlsx"
                bundled.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest_path, bundled)
                return True
        page.wait_for_timeout(2500)
    return False


def download_inventory_live(root_dir: Path, progress_cb: ProgressFn | None = None) -> dict[str, Any]:
    """Standalone 1-click read-only download of today's live Shopee inventory ('Thông tin Bán hàng')."""
    notify: ProgressFn = progress_cb or (lambda s, t, m: print(f"[{s}/{t}] {m}"))
    cfg = load_config(root_dir)
    now = dt.datetime.now(GMT7)
    tag = now.strftime("%d%m")
    dl_root = get_download_root(root_dir, cfg)
    inv_dir = dl_root / "tồn kho hoàn hủy"
    inv_dir.mkdir(parents=True, exist_ok=True)
    dest_path = inv_dir / f"ton_kho_{tag}.xlsx"

    profile_dir = resolve_profile_dir(root_dir, cfg)
    temp_dl_dir = root_dir / ".tmp_downloads"
    temp_dl_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            **get_chrome_launch_kwargs(profile_dir, accept_downloads=True, downloads_path=temp_dl_dir)
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            notify(0, 2, "Đang kiểm tra đăng nhập Shopee...")
            if not _ensure_logged_in(page, notify):
                raise RuntimeError("Hết thời gian chờ đăng nhập Shopee.")
            notify(1, 2, "Đang tạo & tải file tồn kho (Thông tin Bán hàng)...")
            ok = _download_inventory_sales_info(page, dest_path, root_dir)
            if not ok:
                raise RuntimeError("Hết thời gian chờ Shopee xuất file tồn kho (Thông tin Bán hàng).")
            notify(2, 2, f"Đã tải xong tồn kho: {dest_path.name}")
            return {
                "ok": True,
                "file": dest_path.name,
                "path": str(dest_path),
                "updated_at": now.strftime("%H:%M %d/%m/%Y"),
            }
        finally:
            ctx.close()


def run_full_sync(
    root_dir: Path,
    only_missing: bool = False,
    include_shop_plus: bool = True,
    include_inventory: bool = True,
    login_only: bool = False,
    from_str: str | None = None,
    to_str: str | None = None,
    progress_cb: ProgressFn | None = None,
) -> dict[str, Any]:
    """Download PTBH + Tổng quan Ads + all active/spent individual campaigns + scan Shop+ (100% read-only)."""
    notify: ProgressFn = progress_cb or (lambda s, t, m: print(f"[{s}/{t}] {m}"))

    cfg = load_config(root_dir)
    date_mode = cfg.get("date_mode", "month_to_date")
    d_from, d_to, tag = resolve_dates(date_mode, from_str, to_str)

    dl_root = get_download_root(root_dir, cfg)
    ptbh_dir = dl_root / cfg["ptbh_folder_template"].format(month=d_to.month)
    ads_dir = dl_root / cfg["ads_folder_template"].format(month=d_to.month)
    ptbh_dir.mkdir(parents=True, exist_ok=True)
    ads_dir.mkdir(parents=True, exist_ok=True)

    profile_dir = resolve_profile_dir(root_dir, cfg)
    temp_dl_dir = root_dir / ".tmp_downloads"
    temp_dl_dir.mkdir(parents=True, exist_ok=True)

    summary: dict[str, Any] = {
        "tag": tag,
        "from": d_from.strftime("%d/%m/%Y"),
        "to": d_to.strftime("%d/%m/%Y"),
        "downloaded": [],
        "skipped": [],
        "failed": [],
        "shop_plus_active": 0,
    }

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            **get_chrome_launch_kwargs(profile_dir, accept_downloads=True, downloads_path=temp_dl_dir)
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            notify(0, 21, "Đang kiểm tra đăng nhập Shopee Seller Center...")
            if not _ensure_logged_in(page, notify):
                raise RuntimeError("Hết thời gian chờ đăng nhập Shopee.")
            if login_only:
                notify(1, 1, "Đăng nhập thành công và đã lưu phiên Chrome.")
                return summary

            # 1. PTBH
            ptbh_dest = ptbh_dir / f"{tag}.xlsx"
            notify(1, 21, f"Đang tải PTBH ({ptbh_dest.name})...")
            if only_missing and ptbh_dest.exists():
                summary["skipped"].append(ptbh_dest.name)
            elif _download_ptbh(page, d_from, d_to, date_mode, ptbh_dest):
                summary["downloaded"].append(ptbh_dest.name)
            else:
                summary["failed"].append("PTBH overview")

            # 2. Tổng quan Ads + collect campaigns
            overview_dest = ads_dir / f"tổng quan {tag}.csv"
            notify(2, 21, f"Đang tải Tổng quan Ads ({overview_dest.name}) & gom danh sách camp...")
            campaigns = _download_overview_and_collect(page, d_from, d_to, overview_dest, skip_if_exists=only_missing)
            if overview_dest.exists():
                if only_missing and overview_dest.name not in summary["downloaded"]:
                    summary["skipped"].append(overview_dest.name)
                else:
                    summary["downloaded"].append(overview_dest.name)
            else:
                summary["failed"].append("Tổng quan Ads")

            total_steps = 2 + len(campaigns) + (1 if include_shop_plus else 0) + (1 if include_inventory else 0)
            used_names: set[str] = set()
            for idx, camp in enumerate(campaigns, start=3):
                alias = _resolve_campaign_alias(camp["name"], cfg)
                if alias.lower() in used_names:
                    alias = f"{alias} {camp['id']}"
                used_names.add(alias.lower())
                camp_dest = ads_dir / f"{alias} {tag}.csv"
                notify(idx, total_steps, f"Đang tải ({idx}/{total_steps}): {camp_dest.name}")
                if only_missing and camp_dest.exists():
                    summary["skipped"].append(camp_dest.name)
                    continue
                if _download_single_campaign(page, camp, camp_dest):
                    summary["downloaded"].append(camp_dest.name)
                else:
                    summary["failed"].append(camp["name"])

            cur_step = 2 + len(campaigns)
            if include_shop_plus:
                cur_step += 1
                notify(cur_step, total_steps, "Đang quét live Dịch vụ Hiển thị Shop+ (chỉ đọc)...")
                summary["shop_plus_active"] = _scan_shop_plus_in_session(page, root_dir)

            if include_inventory:
                cur_step += 1
                inv_dest = dl_root / "tồn kho hoàn hủy" / f"ton_kho_{tag}.xlsx"
                notify(cur_step, total_steps, f"Đang tải file tồn kho mới nhất ({inv_dest.name})...")
                if only_missing and inv_dest.exists():
                    summary["skipped"].append(inv_dest.name)
                elif _download_inventory_sales_info(page, inv_dest, root_dir):
                    summary["downloaded"].append(inv_dest.name)
                else:
                    summary["failed"].append("Tồn kho (Thông tin Bán hàng)")

            notify(total_steps, total_steps, "Đang quét đơn hàng CSKH & Bỏ giỏ real-time (~15s)...")
        finally:
            ctx.close()

    try:
        from app.order_live_reader import scan_orders_realtime
        cskh_snap = scan_orders_realtime(root_dir)
        summary["cskh_orders"] = len(cskh_snap.get("orders", []))
    except Exception as exc:
        summary["failed"].append(f"CSKH ({exc})")

    notify(total_steps, total_steps, f"Hoàn tất! Đã tải {len(summary['downloaded'])} file, bỏ qua {len(summary['skipped'])}, lỗi {len(summary['failed'])}.")
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Tải tự động báo cáo Shopee Ads & PTBH (Chỉ đọc)")
    ap.add_argument("--login-only", action="store_true")
    ap.add_argument("--only-missing", action="store_true")
    ap.add_argument("--from", dest="from_date")
    ap.add_argument("--to", dest="to_date")
    args = ap.parse_args()

    res = run_full_sync(
        Path(__file__).resolve().parent.parent,
        only_missing=args.only_missing,
        login_only=args.login_only,
        from_str=args.from_date,
        to_str=args.to_date,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
