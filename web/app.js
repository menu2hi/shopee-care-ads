/* Generos Shopee Care Ads Workbench — Client App */
const state = {
  tag: null,
  data: null,
  activeTab: "checklist",
  campFilter: "ALL",
  campSearch: "",
  campSort: "cost_desc",
  chkFilter: "PENDING",
  creativeFilter: "PENDING",
  creativeHideTiny: true,
  minerCamp: "ALL",
  minerPrio: "PENDING",
  minerView: "MINE",
  wasteFilter: "PENDING",
  minerShowPaused: false,
  cskhFilter: "PENDING",
  openBriefIds: {},
  briefCollapsed: false,
  cartTplId: "cart_voucher",
  logFilter: "ALL",
  hourlyEntityId: "__shop__",
  hourlyExcludePeak: false,
  hourlyHeatMetric: "orders",
  drawerCampId: null,
  kwFilter: "ALL",
};

const fmtVnd = (n) => `${Math.round(Number(n || 0)).toLocaleString("vi-VN")}đ`;
const fmtNum = (n) => Math.round(Number(n || 0)).toLocaleString("vi-VN");
const fmtPct = (n) => `${Number(n || 0).toFixed(2).replace(".", ",")}%`;
const fmtRoas = (n) => Number(n || 0).toFixed(2);
const esc = (s) =>
  String(s ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.add("hidden"), 2600);
}

async function copyText(text, label = "Đã copy") {
  try {
    await navigator.clipboard.writeText(text);
    showToast(`${label}: ${text.length > 50 ? text.slice(0, 50) + "…" : text}`);
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    showToast(label);
  }
}

function roasClass(roas, cost) {
  if (cost <= 200000 && roas < 9) return "text-muted";
  if (roas >= 12) return "text-emerald";
  if (roas >= 9) return "text-success";
  if (roas >= 5) return "text-warning";
  return "text-danger";
}

function prioBadge(p) {
  const map = {
    P1_URGENT: ["pill-danger", "KHẨN CẤP"],
    P2_OPTIMIZE: ["pill-warning", "TỐI ƯU 5–8.9"],
    P3_SHOP_PLUS: ["pill-info", "SHOP+ ADS"],
    P4_MINE_SCALE: ["pill-emerald", "ĐÚC TỪ / SCALE"],
  };
  const [cls, text] = map[p] || ["pill-slate", p];
  return `<span class="pill ${cls}">${text}</span>`;
}

async function fetchDashboard(tag = null) {
  const qs = tag ? `?tag=${encodeURIComponent(tag)}` : "";
  const res = await fetch(`/api/dashboard${qs}`);
  if (!res.ok) throw new Error("Không tải được dữ liệu dashboard");
  const data = await res.json();
  state.data = data;
  state.tag = data.tag;
  renderAll();
}

function renderTagSelector() {
  const sel = document.getElementById("tagSelect");
  const tags = state.data.available_tags || [];
  sel.innerHTML = tags
    .map(
      (t) =>
        `<option value="${esc(t.tag)}" ${t.tag === state.tag ? "selected" : ""}>${esc(t.label)} (${t.campaign_file_count} file camp)</option>`
    )
    .join("");
  const invMeta = state.data.inventory || {};
  const invStr = invMeta.available ? ` · Tồn kho: ${invMeta.updated_at} (${invMeta.total_products} SP)` : "";
  document.getElementById("dateRangeLabel").textContent =
    `Kỳ báo cáo: ${state.data.date_range} · Xuất lúc ${state.data.report_generated_at || "N/A"}${invStr}`;
}

function renderStockPill(inv, showTitle = true) {
  if (!inv) return "";
  const titleAttr = showTitle && inv.summary ? ` title="${esc(inv.summary)}"` : "";
  return `<span class="pill pill-${esc(inv.tone || "slate")}"${titleAttr}>${esc(inv.badge)}</span>`;
}

function renderInventoryMatrixCard(inv, invMeta) {
  if (!inv || !inv.colors || inv.colors.length === 0) return "";
  const bg = inv.is_severe ? "#fef2f2" : inv.status === "PARTIAL_SIZE" ? "#fffbeb" : "#f0fdf4";
  const border = inv.is_severe ? "#fca5a5" : inv.status === "PARTIAL_SIZE" ? "#fcd34d" : "#bbf7d0";
  return `
    <div class="card" style="padding:10px 13px;margin-bottom:12px;background:${bg};border-color:${border};">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
        <span style="font-weight:800;font-size:13px;">📦 Tồn Kho Thực Tế (${esc(invMeta?.file || "Thông tin Bán hàng")} · ${esc(invMeta?.updated_at || "")})</span>
        ${renderStockPill(inv, false)}
      </div>
      <div style="font-size:12.5px;margin-bottom:8px;color:#1f2937;">${esc(inv.summary)}</div>
      <div style="display:flex;flex-direction:column;gap:6px;">
        ${inv.colors
          .map(
            (col) => `
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:12px;">
            <span style="min-width:130px;font-weight:700;color:${col.is_broken ? "#b91c1c" : "#111827"};">
              ${esc(col.color)} <span class="text-muted" style="font-weight:500;">(${col.in_stock_count}/${col.total_count})</span>
            </span>
            <div style="display:flex;gap:4px;flex-wrap:wrap;">
              ${col.sizes
                .map((sz) => {
                  const style =
                    sz.stock === 0
                      ? "background:#fee2e2;color:#b91c1c;text-decoration:line-through;border:1px solid #fecaca;"
                      : sz.stock <= 3
                      ? "background:#fef3c7;color:#92400e;border:1px solid #fde68a;"
                      : "background:#dcfce7;color:#166534;border:1px solid #bbf7d0;";
                  return `<span style="padding:1px 6px;border-radius:5px;font-size:11.5px;font-weight:700;${style}">${esc(sz.size)}: ${sz.stock}</span>`;
                })
                .join("")}
            </div>
          </div>`
          )
          .join("")}
      </div>
    </div>
  `;
}

function renderKpiStrip() {
  const s = state.data.summary;
  const pb = state.data.pace_and_budget || {};
  const sp = state.data.scale_plan || {};
  const target = state.data.kpi_rules.target_roas || 9.0;
  const roasPct = Math.min(100, Math.round((s.ads_roas / target) * 100));
  const roasColor = s.ads_roas >= target ? "#16a34a" : s.ads_roas >= 7 ? "#d97706" : "#dc2626";
  const chkItems = state.data.checklist || [];
  const doneMap = state.data.checklist_done || {};
  const doneCount = chkItems.filter((it) => Boolean(doneMap[it.id])).length;
  const totalChk = chkItems.length;
  const chkPct = totalChk ? Math.round((doneCount / totalChk) * 100) : 100;
  const revPct = Math.min(100, Number(pb.rev_progress_pct || 0));
  const budgetPct = Math.min(100, Number(pb.budget_used_pct || 0));

  document.getElementById("cntChecklist").textContent = totalChk - doneCount;
  document.getElementById("cntCampaigns").textContent = s.total_campaigns;
  const hourlyCntEl = document.getElementById("cntHourly");
  if (hourlyCntEl) {
    const hEnts = state.data.hourly_ads?.entities || [];
    hourlyCntEl.textContent = hEnts.length > 0 ? Math.max(1, hEnts.length - 1) : 0;
  }
  document.getElementById("cntScale").textContent = (sp.winners || []).filter((w) => !w.caution).length;
  const r7 = state.data.recent_7d || {};
  const r7WarnCnt = Number(s.recent_7d_warnings || 0);
  const cskhOrders = state.data.cskh?.orders || [];
  const cskhDone = state.data.cskh_done || {};
  document.getElementById("cntCskh").textContent = cskhOrders.filter((o) => !o.is_done && !cskhDone[o.order_sn]).length;
  const minedAll = state.data.mined_keywords || [];
  const minedDone = state.data.mined_done || {};
  document.getElementById("cntMiner").textContent = minedAll.filter(
    (m) => m.camp_status === "Đang diễn ra" && !minedDone[m.key]
  ).length;
  document.getElementById("cntShopPlus").textContent = (state.data.shop_plus?.active_campaigns || []).length;
  document.getElementById("cntLog").textContent = (state.data.changelog || []).length;

  const realAcos = Number(s.real_acos_pct || 0);
  const targetRealAcos = Number(s.target_real_acos_pct || 11.0);
  const realAcosOk = realAcos <= targetRealAcos;
  const realAcosColor = realAcosOk ? "#16a34a" : realAcos <= 14 ? "#d97706" : "#dc2626";
  const vatPct = Number(s.ads_vat_pct ?? pb.ads_vat_pct ?? 8.0);
  const vatLabel = vatPct.toFixed(1).replace(".0", "");

  document.getElementById("kpiStrip").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">ROAS ${fmtRoas(s.ads_roas)} · ACOS Thực vs ≤ ${targetRealAcos}%</div>
      <div class="kpi-val" style="color:${realAcosColor}">${fmtPct(realAcos)} <span style="font-size:12px;font-weight:700;color:#64748b">thực tế</span></div>
      <div class="kpi-sub">
        <span>ACOS Shopee: <b>${fmtPct(s.ads_acos_pct)}</b></span>
        <span>Trần giữ ≤ <b>${fmtPct(s.target_shopee_acos_for_11_pct)}</b> (ROAS ≥ <b>${fmtRoas(s.target_roas_for_11_pct)}</b>)</span>
      </div>
      ${
        r7.available
          ? `<div class="kpi-sub" style="margin-top:3px;">
               <span>${r7.days_span} ngày qua: <b class="${roasClass(r7.ads_roas, r7.ads_cost)}">ROAS ${fmtRoas(r7.ads_roas)}</b></span>
               ${r7WarnCnt > 0 ? `<span class="text-danger" style="cursor:pointer;text-decoration:underline;" id="jumpRecentWarn"><b>⚠️ ${r7WarnCnt} cảnh báo</b></span>` : `<span class="text-emerald">Ổn định</span>`}
             </div>`
          : ""
      }
      <div class="progress-track"><div class="progress-fill" style="width:${roasPct}%;background:${roasColor}"></div></div>
    </div>
    <div class="kpi-card" style="cursor:pointer" id="kpiCardPace" title="Bấm để mở tab Ngân Sách & Pace 300tr">
      <div class="kpi-label">Pace Doanh Số Tháng (${Math.round((pb.monthly_revenue_target || 3e8) / 1e6)}tr)</div>
      <div class="kpi-val">${fmtVnd(s.shop_revenue)}</div>
      <div class="kpi-sub">
        <span>Thực nhận sau Hủy/Hoàn: <b class="text-emerald">${fmtVnd(s.shop_net_revenue || s.shop_revenue)}</b> (-${fmtPct(s.ptbh_loss_rate_pct || 0)})</span>
      </div>
      <div class="kpi-sub">
        <span>TB: <b>${fmtVnd(pb.avg_daily_rev)}/ngày</b></span>
        <span class="text-danger">Cần: <b>${fmtVnd(pb.needed_daily_rev)}/ngày</b></span>
      </div>
      <div class="progress-track"><div class="progress-fill" style="width:${revPct}%;background:#2563eb"></div></div>
    </div>
    <div class="kpi-card" style="cursor:pointer" id="kpiCardBudget" title="Bấm để chỉnh sửa ngân sách tháng">
      <div class="kpi-label">Ngân Sách Ads (${(Number(pb.monthly_ads_budget || 37e6) / 1e6).toFixed(1).replace(".0", "")}tr · ~${(Number(pb.monthly_ads_budget_with_vat || 39.96e6) / 1e6).toFixed(1).replace(".0", "")}tr thực)</div>
      <div class="kpi-val">${fmtVnd(pb.budget_remaining)} <span style="font-size:12px;font-weight:600;color:#6b7280">còn lại</span></div>
      <div class="kpi-sub">
        <span>Tiêu: <b>${fmtVnd(pb.effective_spent)}</b> (${fmtVnd(pb.effective_spent_with_vat)} +${vatLabel}% VAT)</span>
        <span class="text-emerald">Còn thực: <b>${fmtVnd(pb.budget_remaining_with_vat)}</b></span>
      </div>
      <div class="progress-track"><div class="progress-fill" style="width:${budgetPct}%;background:#ee4d2d"></div></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Doanh Số Ads (Ghi nhận 7 ngày)</div>
      <div class="kpi-val">${fmtVnd(s.ads_revenue)}</div>
      <div class="kpi-sub">
        <span>Đơn: <b>${fmtNum(s.ads_orders)}</b> · TACOS Shopee <b>${fmtPct(s.tacos_pct)}</b> · Thực <b class="${Number(s.real_tacos_pct || 0) <= targetRealAcos ? "text-emerald" : "text-danger"}">${fmtPct(s.real_tacos_pct || 0)}</b></span>
        <span>${s.active_campaigns}/${s.total_campaigns} camp chạy</span>
      </div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Phân Tầng KPI (${s.total_campaigns} Camp)</div>
      <div class="tier-chips">
        <span class="tier-chip pill-emerald" data-jump-tier="SCALE">≥12: ${s.tier_counts.SCALE}</span>
        <span class="tier-chip pill-success" data-jump-tier="KEEP">9–12: ${s.tier_counts.KEEP}</span>
        <span class="tier-chip pill-warning" data-jump-tier="OPTIMIZE">5–8.9: ${s.tier_counts.OPTIMIZE}</span>
        <span class="tier-chip pill-danger" data-jump-tier="DROP">&lt;5: ${s.tier_counts.DROP}</span>
        <span class="tier-chip pill-slate" data-jump-tier="WAIT">≤200k: ${s.tier_counts.WAIT}</span>
      </div>
      <div class="kpi-sub"><span>Bấm vào thẻ để lọc nhanh</span></div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Tiến Độ Care Hôm Nay</div>
      <div class="kpi-val">${doneCount} / ${totalChk}</div>
      <div class="kpi-sub"><span>Đã xử lý ${chkPct}% việc ưu tiên</span></div>
      <div class="progress-track"><div class="progress-fill" style="width:${chkPct}%;background:#059669"></div></div>
    </div>
  `;

  document.getElementById("kpiCardPace")?.addEventListener("click", () => switchTab("budget"));
  document.getElementById("kpiCardBudget")?.addEventListener("click", () => switchTab("budget"));
  document.getElementById("jumpRecentWarn")?.addEventListener("click", () => {
    state.campFilter = "RECENT_WARN";
    switchTab("campaigns");
    renderCampaigns();
  });
  document.querySelectorAll("[data-jump-tier]").forEach((el) => {
    el.addEventListener("click", () => {
      state.campFilter = el.getAttribute("data-jump-tier");
      switchTab("campaigns");
      renderCampaigns();
    });
  });
}

function renderExecutiveBrief() {
  const box = document.getElementById("executiveBriefBox");
  const eb = state.data.executive_brief;
  if (!box || !eb || !(eb.bullets || []).length) return;

  box.innerHTML = `
    <div class="card" style="margin-bottom:0;padding:12px 16px;background:linear-gradient(135deg,#ffffff 0%,#f8fafc 100%);border-color:#cbd5e1;">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;${state.briefCollapsed ? "" : "margin-bottom:8px;"}">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <span style="font-weight:800;font-size:14px;color:#0f172a;">📰 Bản Tin Tóm Tắt 30 Giây (${esc(eb.day_label)})</span>
          <span class="pill pill-info">Tổng hợp Ads · Tồn kho · 7 ngày · CSKH</span>
        </div>
        <div style="display:flex;gap:6px;align-items:center;">
          <button class="btn btn-secondary btn-sm" id="btnCopyExecBrief">📋 Copy bản tin</button>
          <button class="btn btn-ghost btn-sm" id="btnToggleExecBrief">${state.briefCollapsed ? "▼ Mở rộng" : "▲ Thu gọn"}</button>
        </div>
      </div>
      ${
        state.briefCollapsed
          ? ""
          : `<div style="display:flex;flex-direction:column;gap:5px;">
               ${eb.bullets
                 .map((b) => {
                   const bg =
                     b.tone === "danger"
                       ? "#fef2f2"
                       : b.tone === "warning"
                       ? "#fffbeb"
                       : b.tone === "emerald" || b.tone === "success"
                       ? "#f0fdf4"
                       : "#ffffff";
                   const bd =
                     b.tone === "danger"
                       ? "#fecaca"
                       : b.tone === "warning"
                       ? "#fde68a"
                       : b.tone === "emerald" || b.tone === "success"
                       ? "#bbf7d0"
                       : "#e2e8f0";
                   return `<div style="font-size:12.8px;line-height:1.45;padding:6px 10px;border-radius:8px;background:${bg};border:1px solid ${bd};">
                     <span>${esc(b.icon)}</span> <b>${esc(b.label)}:</b> ${esc(b.text)}
                   </div>`;
                 })
                 .join("")}
             </div>`
      }
    </div>
  `;

  document.getElementById("btnCopyExecBrief")?.addEventListener("click", () => {
    copyText(eb.copy_text || "", "Đã copy Bản tin tóm tắt 30 giây");
  });
  document.getElementById("btnToggleExecBrief")?.addEventListener("click", () => {
    state.briefCollapsed = !state.briefCollapsed;
    renderExecutiveBrief();
  });
}

function renderShopPnlCard() {
  const pnl = state.data.shop_pnl;
  if (!pnl || !pnl.settings) return "";
  const cfg = pnl.settings;
  const hasCogs = Boolean(pnl.has_cogs);
  const netVal = hasCogs ? pnl.net_profit : pnl.net_before_cogs;
  const netTone = netVal >= 0 ? "text-emerald" : "text-danger";

  return `
    <div class="card" style="border-color:#93c5fd;background:linear-gradient(180deg,#ffffff 0%,#f8fafc 100%);">
      <div class="card-head" style="margin-bottom:10px;">
        <div>
          <h3 class="card-title">💵 Bóc Tách Lãi Lỗ (P&amp;L) Thực Thu Toàn Shop</h3>
          <p class="card-desc">
            Tính chuẩn theo cấu trúc Generos: <b>Phí sàn ${cfg.platform_fee_pct}%</b> · <b>Live +${cfg.livestream_extra_fee_pct}%</b> · <b>Thuế ${cfg.tax_pct}%</b> · <b>Phí đơn ${fmtVnd(cfg.fixed_order_fee_vnd)}</b> · <b>Đóng gói ${fmtVnd(cfg.packaging_fee_vnd)}</b> (= ${fmtVnd(Number(cfg.fixed_order_fee_vnd) + Number(cfg.packaging_fee_vnd))}/đơn) · <b>${pnl.cogs_meta?.count || 0} mã bảng Giá vốn</b> (khớp ${pnl.matched_skus}/${pnl.total_skus} mã top PTBH = ${pnl.cogs_coverage_pct}% DT).
          </p>
        </div>
        <span class="pill ${hasCogs ? (pnl.net_profit >= 0 ? "pill-emerald" : "pill-danger") : "pill-info"}">
          ${hasCogs ? (pnl.net_profit >= 0 ? "✓ ĐÃ TÍNH LÃI RÒNG" : "⚠️ ĐANG ÂM LÃI RÒNG") : "CHƯA KHỚP GIÁ VỐN"}
        </span>
      </div>

      <div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(200px,1fr));margin-bottom:12px;">
        <div class="kpi-card">
          <div class="kpi-label">Doanh Thu Thực Nhận Sau Hủy/Hoàn (PTBH)</div>
          <div class="kpi-val" style="font-size:19px;">${fmtVnd(pnl.shop_net_revenue ?? pnl.shop_revenue)}</div>
          <div class="kpi-sub">
            <span>Xác nhận: <b>${fmtVnd(pnl.shop_revenue)}</b> (${fmtNum(pnl.shop_orders)} đơn)</span>
            <span class="text-danger">Hủy+Hoàn: <b>-${fmtVnd(pnl.ptbh_loss_revenue || 0)}</b> (-${pnl.ptbh_loss_rate_pct || 0}%)</span>
          </div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Phí Sàn + Thuế + Đóng Gói &amp; Ads (+VAT)</div>
          <div class="kpi-val text-danger" style="font-size:19px;">-${fmtVnd((pnl.realized_operating_fees ?? pnl.total_operating_fees) + (pnl.ads_cost_with_vat ?? pnl.ads_cost))}</div>
          <div class="kpi-sub">
            <span>Phí sàn thực: <b>-${fmtVnd(pnl.realized_operating_fees ?? pnl.total_operating_fees)}</b></span>
            <span>Ads+${pnl.ads_vat_pct ?? 8}% VAT: <b>-${fmtVnd(pnl.ads_cost_with_vat ?? pnl.ads_cost)}</b> (TACOS thực <b>${pnl.real_tacos_pct ?? pnl.ads_pct_of_shop_rev}%</b>)</span>
          </div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Thực Thu Sau Hủy/Hoàn, Phí &amp; Ads+VAT (Trước Vốn)</div>
          <div class="kpi-val ${(pnl.realized_net_before_cogs ?? pnl.net_before_cogs) >= 0 ? "text-emerald" : "text-danger"}" style="font-size:19px;">${fmtVnd(pnl.realized_net_before_cogs ?? pnl.net_before_cogs)}</div>
          <div class="kpi-sub">
            <span>Trước Hủy/Hoàn &amp; VAT: <b>${fmtVnd(pnl.net_before_cogs)}</b> (${pnl.net_before_cogs_pct}%)</span>
          </div>
        </div>
        <div class="kpi-card" style="${hasCogs ? ((pnl.realized_net_profit ?? pnl.net_profit) >= 0 ? "border-color:#86efac;background:#f0fdf4;" : "border-color:#fca5a5;background:#fef2f2;") : "border-color:#fcd34d;background:#fffbeb;"}">
          <div class="kpi-label">Lãi Ròng Thực Nhận (Sau Hủy/Hoàn + VAT Ads)</div>
          <div class="kpi-val ${hasCogs ? ((pnl.realized_net_profit ?? pnl.net_profit) >= 0 ? "text-emerald" : "text-danger") : netTone}" style="font-size:19px;">
            ${hasCogs ? fmtVnd(pnl.realized_net_profit ?? pnl.net_profit) : fmtVnd(pnl.realized_net_before_cogs ?? pnl.net_before_cogs)}
          </div>
          <div class="kpi-sub">
            ${
              hasCogs
                ? `<span>Biên thực: <b>${pnl.realized_net_profit_pct ?? pnl.net_profit_pct}%</b></span><span>ROAS hòa vốn Ads: <b>${pnl.breakeven_roas_ads ? fmtRoas(pnl.breakeven_roas_ads) : "Âm biên"}</b></span>`
                : `<span>Chưa có giá vốn</span>`
            }
          </div>
        </div>
      </div>

      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px;margin-bottom:12px;">
        <div class="table-wrap" style="background:#fff;border-radius:10px;border:1px solid #e2e8f0;">
          <table>
            <thead>
              <tr><th>Khoản mục P&amp;L Thực Nhận Toàn Shop</th><th class="num">Số tiền (VNĐ)</th><th class="num">% PTBH</th></tr>
            </thead>
            <tbody>
              <tr>
                <td><b>Doanh thu xác nhận (PTBH)</b> <span class="text-muted">(${fmtNum(pnl.shop_orders)} đơn)</span></td>
                <td class="num"><b>${fmtVnd(pnl.shop_revenue)}</b></td>
                <td class="num">100,0%</td>
              </tr>
              <tr>
                <td>(−) Đơn đã hủy PTBH <span class="text-muted">(${fmtNum(pnl.cancelled_orders || 0)} đơn)</span></td>
                <td class="num text-danger">-${fmtVnd(pnl.cancelled_revenue || 0)}</td>
                <td class="num text-muted">-${pnl.shop_revenue ? ((Number(pnl.cancelled_revenue || 0) / pnl.shop_revenue) * 100).toFixed(2) : "0.00"}%</td>
              </tr>
              <tr>
                <td>(−) Trả hàng / Hoàn tiền PTBH <span class="text-muted">(${fmtNum(pnl.returned_orders || 0)} đơn)</span></td>
                <td class="num text-danger">-${fmtVnd(pnl.returned_revenue || 0)}</td>
                <td class="num text-muted">-${pnl.shop_revenue ? ((Number(pnl.returned_revenue || 0) / pnl.shop_revenue) * 100).toFixed(2) : "0.00"}%</td>
              </tr>
              <tr style="background:#eff6ff;font-weight:800;">
                <td>(=) Doanh thu thực nhận sau Hủy/Hoàn <span class="text-muted">(${fmtNum(pnl.shop_net_orders || 0)} đơn)</span></td>
                <td class="num">${fmtVnd(pnl.shop_net_revenue ?? pnl.shop_revenue)}</td>
                <td class="num">${pnl.shop_revenue ? (100 - Number(pnl.ptbh_loss_rate_pct || 0)).toFixed(2) : "0.00"}%</td>
              </tr>
              <tr>
                <td>(−) Phí sàn, Live, Thuế &amp; Đóng gói (theo DT thực nhận)</td>
                <td class="num text-danger">-${fmtVnd(pnl.realized_operating_fees ?? pnl.total_operating_fees)}</td>
                <td class="num text-muted">-${pnl.shop_net_revenue ? ((Number(pnl.realized_operating_fees || 0) / pnl.shop_net_revenue) * 100).toFixed(2) : "0.00"}% DT thực</td>
              </tr>
              <tr>
                <td>(−) Chi phí Ads Shopee (Báo cáo Ads) + <b>VAT nạp ${cfg.ads_vat_pct ?? 8}%</b> (+${fmtVnd(pnl.ads_vat_fee || 0)})</td>
                <td class="num text-danger">-${fmtVnd(pnl.ads_cost_with_vat ?? pnl.ads_cost)}</td>
                <td class="num text-muted">TACOS thực: <b>-${pnl.real_tacos_pct ?? pnl.ads_pct_of_shop_rev}%</b></td>
              </tr>
              <tr style="background:#f8fafc;font-weight:800;">
                <td>(=) Thực thu trước Giá vốn (sau Hủy/Hoàn &amp; VAT Ads)</td>
                <td class="num ${(pnl.realized_net_before_cogs ?? pnl.net_before_cogs) >= 0 ? "text-emerald" : "text-danger"}">${fmtVnd(pnl.realized_net_before_cogs ?? pnl.net_before_cogs)}</td>
                <td class="num">${pnl.shop_net_revenue ? ((Number(pnl.realized_net_before_cogs ?? pnl.net_before_cogs) / pnl.shop_net_revenue) * 100).toFixed(1) : "0.0"}%</td>
              </tr>
              ${
                hasCogs
                  ? `<tr>
                       <td>(−) Giá vốn hàng bán thực nhận (khớp ${pnl.matched_skus}/${pnl.total_skus} mã)</td>
                       <td class="num text-danger">-${fmtVnd(pnl.realized_cogs_vnd ?? pnl.cogs_vnd)}</td>
                       <td class="num text-muted">-${pnl.cogs_pct_of_rev}%</td>
                     </tr>
                     <tr style="background:${(pnl.realized_net_profit ?? pnl.net_profit) >= 0 ? "#dcfce7" : "#fee2e2"};font-weight:800;">
                       <td>(=) LÃI RÒNG THỰC NHẬN TOÀN SHOP ${pnl.breakeven_roas_ads ? `<span class="pill pill-slate" style="margin-left:4px;">ROAS hòa vốn Ads: ${fmtRoas(pnl.breakeven_roas_ads)}</span>` : ""}</td>
                       <td class="num ${(pnl.realized_net_profit ?? pnl.net_profit) >= 0 ? "text-emerald" : "text-danger"}">${fmtVnd(pnl.realized_net_profit ?? pnl.net_profit)}</td>
                       <td class="num">${pnl.realized_net_profit_pct ?? pnl.net_profit_pct}%</td>
                     </tr>`
                  : ""
              }
            </tbody>
          </table>
        </div>

        <div style="display:flex;flex-direction:column;gap:10px;">
          <div style="background:#fff;border:1px solid #e2e8f0;border-radius:10px;padding:10px 12px;">
            <div style="font-weight:800;font-size:12.5px;margin-bottom:6px;">⚙️ Cấu Hình Phí Sàn, VAT Ads, Thuế &amp; Đóng Gói</div>
            <form id="pnlSettingsForm" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:8px;align-items:end;">
              <div class="field">
                <label>Phí sàn (%)</label>
                <input class="input" type="number" step="0.1" id="inpPnlPlat" value="${cfg.platform_fee_pct}" required />
              </div>
              <div class="field">
                <label>Phụ phí Live (%)</label>
                <input class="input" type="number" step="0.1" id="inpPnlLive" value="${cfg.livestream_extra_fee_pct}" required />
              </div>
              <div class="field">
                <label>Thuế (%)</label>
                <input class="input" type="number" step="0.1" id="inpPnlTax" value="${cfg.tax_pct}" required />
              </div>
              <div class="field">
                <label>VAT nạp Ads (%)</label>
                <input class="input" type="number" step="0.1" id="inpPnlAdsVat" value="${cfg.ads_vat_pct ?? 8.0}" required />
              </div>
              <div class="field">
                <label>Phí đơn (VNĐ)</label>
                <input class="input" type="number" step="100" id="inpPnlFixed" value="${Math.round(cfg.fixed_order_fee_vnd)}" required />
              </div>
              <div class="field">
                <label>Đóng gói (VNĐ)</label>
                <input class="input" type="number" step="100" id="inpPnlPack" value="${Math.round(cfg.packaging_fee_vnd)}" required />
              </div>
              <button class="btn btn-primary btn-sm" type="submit" style="height:34px;">💾 Lưu P&amp;L</button>
            </form>
          </div>
          <div style="background:#fff;border:1px solid #e2e8f0;border-radius:10px;padding:10px 12px;">
            <div style="font-weight:800;font-size:12.5px;margin-bottom:4px;">📝 Sửa / Thêm Giá Vốn Theo Mã SKU</div>
            <div class="text-muted" style="font-size:11.5px;margin-bottom:6px;">Gõ hoặc chọn mã SKU để sửa trực tiếp Giá vốn + VAT (nhập 0 để xóa mã).</div>
            <form id="skuCogsForm" style="display:grid;grid-template-columns:1.2fr 1fr auto;gap:8px;align-items:end;">
              <div class="field">
                <label>Mã SKU</label>
                <input class="input" id="inpCogsSku" list="skuCogsDatalist" placeholder="VD: 030126370MF" required />
                <datalist id="skuCogsDatalist">
                  ${Object.keys(state.data.sku_cogs || {})
                    .sort()
                    .map((k) => `<option value="${esc(k)}">${fmtVnd(state.data.sku_cogs[k])}</option>`)
                    .join("")}
                </datalist>
              </div>
              <div class="field">
                <label>Giá vốn + VAT (VNĐ)</label>
                <input class="input" type="number" step="100" min="0" id="inpCogsVal" placeholder="VD: 379036" required />
              </div>
              <button class="btn btn-secondary btn-sm" type="submit" style="height:34px;">💾 Lưu SKU</button>
            </form>
          </div>
        </div>
      </div>
    </div>
  `;
}

function renderBudget() {
  const pb = state.data.pace_and_budget;
  if (!pb) return;
  const ip = state.data.intraday_pace || null;
  const panel = document.getElementById("panel-budget");
  const nextPeak = pb.upcoming_peaks?.[0];

  const intradayCardHtml = ip
    ? `
    <div class="card" style="border-color:${ip.pace_tone === "danger" ? "#fca5a5" : ip.is_peak_today ? "#fed7aa" : "#e2e8f0"};background:${ip.pace_tone === "danger" ? "#fef2f2" : ip.is_peak_today ? "#fff7ed" : "#ffffff"};">
      <div class="card-head" style="margin-bottom:8px;">
        <div>
          <h3 class="card-title">${ip.is_peak_today ? "🔥 Kiểm Soát Pace Ngày Sale Đỏ" : "⚡ Kiểm Soát Pace Trong Ngày"} (${String(ip.day).padStart(2, "0")}/${String(ip.month).padStart(2, "0")})</h3>
          <p class="card-desc">${esc(ip.pace_label)} · Ngân sách ngày: <b>${fmtVnd(ip.today_allocated)}</b> · Ước tính đã tiêu: <b>${fmtVnd(ip.today_estimated_spend)}</b> (${ip.today_used_pct}% vs chuẩn ${ip.expected_pct_by_hour}% lúc ~${ip.report_hour}h).</p>
        </div>
        <span class="pill pill-${esc(ip.pace_tone)}">${ip.is_peak_today ? "🔥 SALE ĐỎ" : "NGÀY THƯỜNG"}</span>
      </div>
      <div style="font-size:13px;margin-bottom:10px;">👉 <b>Hành động điều phối:</b> ${esc(ip.pace_advice)}</div>
      ${
        ip.total_recent_spend > 0
          ? `<div style="margin-bottom:10px;">
               <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:4px;flex-wrap:wrap;gap:8px;">
                 <span>Phân bổ chi tiêu gần nhất (${esc(ip.delta_label)} — Tổng <b>${fmtVnd(ip.total_recent_spend)}</b>):</span>
                 <span>
                   <b class="text-emerald">🟢 Thắng KPI: ${ip.winner_pct}% (${fmtVnd(ip.winner_spend)})</b> ·
                   <b class="text-warning">🟡 Tối ưu 5–8.9: ${ip.optimize_pct}% (${fmtVnd(ip.optimize_spend)})</b> ·
                   <b class="text-danger">🔴 Đốt / Lẻ size: ${ip.bleed_pct}% (${fmtVnd(ip.bleed_spend)})</b>
                 </span>
               </div>
               <div style="display:flex;height:10px;border-radius:99px;overflow:hidden;background:#e5e7eb;">
                 <div style="width:${ip.winner_pct}%;background:#10b981;"></div>
                 <div style="width:${ip.optimize_pct}%;background:#f59e0b;"></div>
                 <div style="width:${ip.bleed_pct}%;background:#ef4444;"></div>
               </div>
             </div>
             <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px;">
               ${
                 (ip.bleed_campaigns || []).length > 0
                   ? `<div style="background:#fff;border:1px solid #fecaca;border-radius:10px;padding:9px 11px;">
                        <div style="font-weight:800;font-size:12.5px;color:#b91c1c;margin-bottom:5px;">🛑 CẦN HÃM / TẮT NGAY (${ip.bleed_campaigns.length} camp)</div>
                        ${ip.bleed_campaigns
                          .map(
                            (b) => `<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;font-size:12px;padding:4px 0;border-top:1px dashed #fee2e2;">
                              <div><b>${esc(b.target)}</b>: ${esc(b.reason)}</div>
                              <div style="display:flex;gap:4px;flex-shrink:0;">
                                <button class="btn btn-ghost btn-sm" data-pace-camp="${esc(b.id)}">Chi tiết</button>
                                ${b.shopee_url ? `<a class="btn btn-secondary btn-sm" href="${esc(b.shopee_url)}" target="_blank" rel="noopener">Mở ↗</a>` : ""}
                              </div>
                            </div>`
                          )
                          .join("")}
                      </div>`
                   : ""
               }
               ${
                 (ip.scale_targets || []).length > 0
                   ? `<div style="background:#fff;border:1px solid #bbf7d0;border-radius:10px;padding:9px 11px;">
                        <div style="font-weight:800;font-size:12.5px;color:#166534;margin-bottom:5px;">🚀 DỒN NGÂN SÁCH SANG (${ip.scale_targets.length} camp thắng KPI)</div>
                        ${ip.scale_targets
                          .map(
                            (s) => `<div style="display:flex;justify-content:space-between;align-items:center;gap:6px;font-size:12px;padding:4px 0;border-top:1px dashed #dcfce7;">
                              <div><b>${esc(s.target)}</b>: ROAS tuần <b class="text-emerald">${fmtRoas(s.recent_roas)}</b> (tháng ${fmtRoas(s.mtd_roas)})</div>
                              <div style="display:flex;gap:4px;flex-shrink:0;">
                                <button class="btn btn-ghost btn-sm" data-pace-camp="${esc(s.id)}">Chi tiết</button>
                                ${s.shopee_url ? `<a class="btn btn-secondary btn-sm" href="${esc(s.shopee_url)}" target="_blank" rel="noopener">Mở ↗</a>` : ""}
                              </div>
                            </div>`
                          )
                          .join("")}
                      </div>`
                   : ""
               }
             </div>`
          : ""
      }
    </div>`
    : "";

  const sum = state.data.summary || {};
  const rap = sum.real_acos_plan || {};
  const realAcosPlanHtml = `
    <div class="card" style="border-color:${Number(sum.real_acos_pct || 0) <= Number(sum.target_real_acos_pct || 11) ? "#86efac" : "#fca5a5"};">
      <div class="card-head" style="margin-bottom:8px;">
        <div>
          <h3 class="card-title">🎯 Phương Án Kéo ACOS Thực Về ≤ ${sum.target_real_acos_pct || 11}% (2 Đòn Bẩy Song Song)</h3>
          <p class="card-desc">Hiện tại ACOS Thực là <b>${fmtPct(sum.real_acos_pct || 0)}</b> (đã gồm ${sum.ads_vat_pct ?? 8}% VAT nạp Ads và ${fmtPct(sum.ptbh_loss_rate_pct || 0)} Hủy/Hoàn PTBH).</p>
        </div>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:10px;">
        <div style="background:#f8fafc;border:1px solid #cbd5e1;border-radius:10px;padding:10px 12px;">
          <div style="font-weight:800;font-size:12.5px;margin-bottom:4px;">1️⃣ Đòn bẩy Ads (Kéo ROAS tổng ${fmtRoas(sum.ads_roas)} → ≥ ${fmtRoas(sum.target_roas_for_11_pct)})</div>
          <div style="font-size:12px;line-height:1.5;">
            • <span class="pill pill-emerald">≥ ${fmtRoas(sum.target_roas_for_11_pct)}: ${rap.pass_real_11_count ?? 0} camp</span> — Đạt ACOS Thực ≤ 11% (ưu tiên dồn ngân sách / Scale).<br>
            • <span class="pill pill-warning">9.0–${fmtRoas(sum.target_roas_for_11_pct)}: ${rap.buffer_9_to_real_count ?? 0} camp</span> — Vùng đệm (giữ ngân sách vừa, ép bid/lọc từ khóa đốt).<br>
            • <span class="pill pill-danger">&lt; 9.0: ${rap.below_9_count ?? 0} camp</span> — Ưu tiên xử lý gấp (ép bid 720đ / lọc mã lẻ size / tắt kênh lỗ).
          </div>
        </div>
        <div style="background:#f8fafc;border:1px solid #cbd5e1;border-radius:10px;padding:10px 12px;">
          <div style="font-weight:800;font-size:12.5px;margin-bottom:4px;">2️⃣ Đòn bẩy Giữ Đơn / PTBH (Hủy+Hoàn hiện ${fmtPct(sum.ptbh_loss_rate_pct || 0)})</div>
          <div style="font-size:12px;line-height:1.5;">
            • Giữ đơn kéo Hủy+Hoàn xuống <b>20%</b> → Trần ROAS cần giữ hạ còn <b>≥ ${fmtRoas(rap.roas_needed_if_loss_20_pct || 0)}</b>.<br>
            • Kéo Hủy+Hoàn xuống <b>18%</b> → Trần ROAS cần giữ chỉ còn <b>≥ ${fmtRoas(rap.roas_needed_if_loss_18_pct || 0)}</b>.<br>
            • Giảm Hủy/Hoàn giúp nhẹ áp lực ép bid và giữ được sản lượng đơn tốt hơn.
          </div>
        </div>
      </div>
    </div>
  `;

  panel.innerHTML = `
    ${renderShopPnlCard()}
    ${realAcosPlanHtml}
    ${intradayCardHtml}
    <div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(210px,1fr));">
      <div class="kpi-card">
        <div class="kpi-label">Tiến Độ Doanh Thu Tháng ${pb.month}</div>
        <div class="kpi-val">${pb.rev_progress_pct}% <span style="font-size:13px;color:#6b7280">(Chuẩn ngày ${pb.current_day}: ${pb.expected_progress_pct}%)</span></div>
        <div class="kpi-sub"><span>Đã đạt: <b>${fmtVnd(pb.shop_revenue)}</b></span><span>Còn thiếu: <b>${fmtVnd(pb.rev_remaining)}</b></span></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Tốc Độ Doanh Thu / Ngày</div>
        <div class="kpi-val text-warning">${fmtVnd(pb.avg_daily_rev)}</div>
        <div class="kpi-sub"><span>Mục tiêu gốc: <b>${fmtVnd(pb.daily_revenue_target)}</b></span><span class="text-danger">Cần ${pb.days_remaining} ngày tới: <b>${fmtVnd(pb.needed_daily_rev)}</b></span></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Ngân Sách Cần Cho ${Math.round(pb.monthly_revenue_target / 1e6)}tr</div>
        <div class="kpi-val">${fmtVnd(pb.budget_needed_at_roas9)}</div>
        <div class="kpi-sub"><span>Ở ROAS 10: <b>${fmtVnd(pb.budget_needed_at_roas10)}</b></span><span>Trần ngày (12tr): <b>${fmtVnd(pb.max_daily_budget_at_12tr)}</b></span></div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Ngân Sách Còn Lại / Ngày</div>
        <div class="kpi-val text-emerald">${fmtVnd(pb.avg_remaining_daily_budget)}</div>
        <div class="kpi-sub"><span>Tổng còn: <b>${fmtVnd(pb.budget_remaining)}</b> (Thực +VAT: <b>${fmtVnd(pb.budget_remaining_with_vat)}</b>)</span><span>${nextPeak ? `Sale Đỏ tới: <b>Ngày ${nextPeak.day} (${fmtVnd(nextPeak.allocated)})</b>` : "Hết ngày Sale Đỏ"}</span></div>
      </div>
    </div>

    <div class="diag-box ${pb.can_request_extra ? "good" : ""}">
      <h4>${pb.can_request_extra ? "✅ Đủ Điều Kiện Xin Thêm Ngân Sách Ads" : "⚠️ Điều Kiện Xin Thêm Ngân Sách Ads (Cần ROAS ≥ 9.0 / ACOS ≤ 11,1%)"}</h4>
      <div style="font-size:13px;">${esc(pb.extra_budget_advice)}</div>
      <div style="font-size:12px;color:#4b5563;margin-top:4px;">
        💡 Ngân sách <b>${fmtVnd(pb.monthly_ads_budget)}</b> trên Shopee tương đương tiền nạp thực gồm ${pb.ads_vat_pct ?? 8}% VAT là <b>${fmtVnd(pb.monthly_ads_budget_with_vat)}</b> · Dư địa các ngày đã chốt: <b>${pb.logged_surplus >= 0 ? "+" : ""}${fmtVnd(pb.logged_surplus)}</b> · Chi phí riêng ngày ${pb.current_day}/${pb.month}: <b>${fmtVnd(pb.today_estimated_spend)}</b>.
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">⚙️ Thay Đổi Ngân Sách Ads & Mục Tiêu KPI Tháng ${pb.month}</h3>
          <p class="card-desc">Khi đạt KPI và xin thêm được ngân sách (vd 37tr → 42tr hoặc 45tr), nhập số mới ở đây — tool có thể tự chia đều phần tăng vào các ngày thường còn lại.</p>
        </div>
      </div>
      <form id="budgetSettingsForm" class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(190px,1fr));align-items:end;">
        <div class="field">
          <label>Tổng ngân sách Ads tháng (VNĐ · thực nạp +${pb.ads_vat_pct ?? 8}% VAT ≈ ${fmtVnd(pb.monthly_ads_budget_with_vat)})</label>
          <input class="input" type="number" step="100000" id="inpMonthlyBudget" value="${Math.round(pb.monthly_ads_budget)}" required />
        </div>
        <div class="field">
          <label>Mục tiêu doanh thu tháng (VNĐ)</label>
          <input class="input" type="number" step="1000000" id="inpMonthlyRev" value="${Math.round(pb.monthly_revenue_target)}" required />
        </div>
        <div class="field">
          <label>Mục tiêu doanh thu / ngày (VNĐ)</label>
          <input class="input" type="number" step="500000" id="inpDailyRev" value="${Math.round(pb.daily_revenue_target)}" required />
        </div>
        <div class="field" style="display:flex;align-items:center;gap:6px;padding-bottom:7px;">
          <input type="checkbox" id="chkRebalance" style="width:16px;height:16px;" />
          <label for="chkRebalance" style="margin:0;cursor:pointer;color:#111827;">Tự chia đều phần chênh lệch vào ngày thường còn lại</label>
        </div>
        <button class="btn btn-primary" type="submit">💾 Lưu ngân sách tháng</button>
      </form>
      ${Math.abs(pb.allocation_diff) >= 1000 ? `<div class="alert-item alert-warning" style="margin-top:10px;margin-bottom:0;">Tổng phân bổ 31 ngày hiện là <b>${fmtVnd(pb.sum_allocated)}</b> (chênh <b>${fmtVnd(pb.allocation_diff)}</b> so với tổng ngân sách ${fmtVnd(pb.monthly_ads_budget)}). Tích "Tự chia đều..." hoặc sửa tay từng ngày bên dưới.</div>` : ""}
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">📅 Bảng Phân Bổ Ngân Sách 31 Ngày Tháng ${pb.month}/${pb.year}</h3>
          <p class="card-desc">Dòng nền đỏ là <b>Ngày Sale Đỏ</b>. Sửa trực tiếp ô Phân bổ / Thực tế rồi bấm Lưu từng ngày (hoặc bấm Điền nhanh cho ngày hôm nay).</p>
        </div>
        <button class="btn btn-secondary btn-sm" id="btnAutofillToday">⚡ Điền thực tế ngày ${pb.current_day}/${pb.month} (~${fmtVnd(pb.today_estimated_spend)})</button>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Ngày</th>
              <th>Loại ngày</th>
              <th class="num">Ngân sách phân bổ</th>
              <th class="num">Ngân sách thực tế</th>
              <th class="num">Dư địa ngày</th>
              <th class="num">Dư địa lũy kế</th>
              <th>Thao tác</th>
            </tr>
          </thead>
          <tbody>
            ${pb.days
              .map((d) => {
                const rowCls = d.is_today ? "row-today" : d.is_peak ? "row-peak" : "";
                const surCls = d.surplus < 0 ? "text-danger" : d.actual !== null ? "text-emerald" : "text-muted";
                return `
                <tr class="${rowCls}" data-day-row="${d.day}">
                  <td><b>Ngày ${d.day}</b> ${d.is_today ? `<span class="pill pill-info">Hôm nay</span>` : ""}</td>
                  <td>
                    <label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;font-size:12px;">
                      <input type="checkbox" class="day-peak-cb" ${d.is_peak ? "checked" : ""} />
                      ${d.is_peak ? `<span class="pill pill-danger">Sale Đỏ</span>` : `<span class="text-muted">Ngày thường</span>`}
                    </label>
                  </td>
                  <td class="num"><input class="inline-num day-alloc-inp" type="number" step="50000" value="${Math.round(d.allocated)}" /></td>
                  <td class="num"><input class="inline-num day-act-inp" type="number" step="1000" placeholder="Chưa chốt" value="${d.actual !== null ? Math.round(d.actual) : ""}" /></td>
                  <td class="num ${surCls}"><b>${d.surplus >= 0 ? "+" : ""}${fmtVnd(d.surplus)}</b></td>
                  <td class="num">${d.running_surplus !== null ? `<b class="${d.running_surplus >= 0 ? "text-emerald" : "text-danger"}">${d.running_surplus >= 0 ? "+" : ""}${fmtVnd(d.running_surplus)}</b>` : "-"}</td>
                  <td><button class="btn btn-secondary btn-sm day-save-btn">Lưu</button></td>
                </tr>`;
              })
              .join("")}
            <tr style="background:#f8fafc;font-weight:800;">
              <td colspan="2">TỔNG THÁNG ${pb.month}</td>
              <td class="num">${fmtVnd(pb.sum_allocated)}</td>
              <td class="num">${fmtVnd(pb.logged_total_actual)}</td>
              <td class="num ${pb.logged_surplus >= 0 ? "text-emerald" : "text-danger"}">${pb.logged_surplus >= 0 ? "+" : ""}${fmtVnd(pb.logged_surplus)}</td>
              <td colspan="2" class="text-muted" style="font-weight:600;font-size:12px;">Ngân sách tổng: ${fmtVnd(pb.monthly_ads_budget)}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  `;

  const savePnlSettings = async (overrideCogsPct = null) => {
    const body = {
      platform_fee_pct: Number(document.getElementById("inpPnlPlat")?.value || 30.6),
      livestream_extra_fee_pct: Number(document.getElementById("inpPnlLive")?.value || 3.0),
      tax_pct: Number(document.getElementById("inpPnlTax")?.value || 1.5),
      ads_vat_pct: Number(document.getElementById("inpPnlAdsVat")?.value || 8.0),
      fixed_order_fee_vnd: Number(document.getElementById("inpPnlFixed")?.value || 5700),
      packaging_fee_vnd: Number(document.getElementById("inpPnlPack")?.value || 7000),
      cogs_mode: overrideCogsPct !== null ? "pct_list_price" : (document.getElementById("inpPnlCogsMode")?.value || "pct_list_price"),
      cogs_pct: overrideCogsPct !== null ? Number(overrideCogsPct) : Number(document.getElementById("inpPnlCogsPct")?.value || 0),
    };
    const res = await fetch("/api/pnl/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (res.ok) {
      await fetchDashboard(state.tag);
      showToast(
        body.cogs_pct > 0
          ? `Đã lưu P&L (Giá vốn ${body.cogs_pct}% ${body.cogs_mode === "pct_list_price" ? "Giá niêm yết" : "Doanh thu"})`
          : "Đã lưu cấu hình phí sàn & P&L (chế độ trước Giá vốn)"
      );
    }
  };

  document.getElementById("pnlSettingsForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    await savePnlSettings(null);
  });

  const inpCogsSku = document.getElementById("inpCogsSku");
  const inpCogsVal = document.getElementById("inpCogsVal");
  inpCogsSku?.addEventListener("input", () => {
    const k = inpCogsSku.value.trim().toUpperCase();
    const map = state.data.sku_cogs || {};
    if (map[k] !== undefined && inpCogsVal) {
      inpCogsVal.value = Math.round(map[k]);
    }
  });
  document.getElementById("skuCogsForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const sku = (inpCogsSku?.value || "").trim().toUpperCase();
    const cogs = Number(inpCogsVal?.value || 0);
    if (!sku) return;
    const res = await fetch("/api/pnl/cogs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sku, cogs }),
    });
    if (res.ok) {
      await fetchDashboard(state.tag);
      showToast(cogs > 0 ? `Đã lưu giá vốn ${sku}: ${fmtVnd(cogs)}` : `Đã xóa giá vốn ${sku}`);
    }
  });

  panel.querySelectorAll(".btn-apply-cogs").forEach((b) =>
    b.addEventListener("click", async () => {
      await savePnlSettings(Number(b.getAttribute("data-cogs-pct")));
    })
  );

  document.getElementById("budgetSettingsForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = {
      monthly_ads_budget: Number(document.getElementById("inpMonthlyBudget").value),
      monthly_revenue_target: Number(document.getElementById("inpMonthlyRev").value),
      daily_revenue_target: Number(document.getElementById("inpDailyRev").value),
      rebalance_remaining: document.getElementById("chkRebalance").checked,
      current_day: pb.current_day,
    };
    const res = await fetch("/api/budget/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (res.ok) {
      await fetchDashboard(state.tag);
      showToast("Đã cập nhật ngân sách & mục tiêu KPI tháng");
    }
  });

  document.getElementById("btnAutofillToday")?.addEventListener("click", async () => {
    const res = await fetch("/api/budget/autofill-today", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ day: pb.current_day, actual: pb.today_estimated_spend }),
    });
    if (res.ok) {
      await fetchDashboard(state.tag);
      showToast(`Đã điền thực tế ngày ${pb.current_day}/${pb.month}: ${fmtVnd(pb.today_estimated_spend)}`);
    }
  });

  panel.querySelectorAll("[data-day-row]").forEach((tr) => {
    const saveDay = async () => {
      const day = Number(tr.getAttribute("data-day-row"));
      const allocated = Number(tr.querySelector(".day-alloc-inp").value || 0);
      const actRaw = tr.querySelector(".day-act-inp").value.trim();
      const is_peak = tr.querySelector(".day-peak-cb").checked;
      const body = {
        day,
        allocated,
        actual: actRaw === "" ? null : Number(actRaw),
        clear_actual: actRaw === "",
        is_peak,
      };
      const res = await fetch("/api/budget/day", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (res.ok) {
        await fetchDashboard(state.tag);
        showToast(`Đã lưu ngân sách ngày ${day}/${pb.month}`);
      }
    };
    tr.querySelector(".day-save-btn")?.addEventListener("click", saveDay);
    tr.querySelectorAll("input").forEach((inp) =>
      inp.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          saveDay();
        }
      })
    );
  });

  panel.querySelectorAll("[data-pace-camp]").forEach((b) =>
    b.addEventListener("click", () => {
      openCampaignDrawer(b.getAttribute("data-pace-camp"));
    })
  );
}

function renderScaleAndReturns() {
  const sp = state.data.scale_plan || { winners: [], blocked_by_recent: [], organic_candidates: [] };
  const d24 = state.data.delta_24h || { available: false };
  const r7 = state.data.recent_7d || { available: false };
  const ret = state.data.returns_audit;
  const panel = document.getElementById("panel-scale");

  panel.innerHTML = `
    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">🚀 Cơ Hội Scale Doanh Số (Hướng tới 12tr/ngày · ROAS > 10)</h3>
          <p class="card-desc">Cần thêm <b>${fmtVnd(sp.gap_daily_rev)}/ngày</b> so với mục tiêu 12tr (tốc độ cần cho các ngày còn lại: <b>${fmtVnd(sp.needed_daily_rev)}/ngày</b>). Đã đối chiếu chéo <b>cả tháng (MTD) lẫn ${r7.available ? r7.label : "tuần gần nhất"}</b> để chặn scale nhầm camp tụt phong độ / lẻ size.</p>
        </div>
        ${sp.next_peak ? `<span class="pill pill-danger">🔥 Sale Đỏ gần nhất: Ngày ${sp.next_peak.day} (${fmtVnd(sp.next_peak.allocated)})</span>` : ""}
      </div>
      ${
        (sp.blocked_by_recent || []).length > 0
          ? `<div class="alert-item alert-danger" style="margin-bottom:14px;">
               <div style="font-weight:800;margin-bottom:6px;">🛑 ĐÃ CHẶN SCALE (${sp.blocked_by_recent.length} camp MTD cao nhưng tuần gần nhất tụt mạnh / 0 đơn)</div>
               ${sp.blocked_by_recent
                 .map(
                   (b) => `
                 <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;padding:6px 0;border-top:1px dashed #fca5a5;">
                   <div>
                     <b>${esc(b.sku_hint || b.campaign_name.slice(0, 48))}</b>
                     <span class="pill pill-danger" style="margin-left:4px;">${esc(b.recent_trend?.badge || "Cảnh báo")}</span>
                     ${b.inventory ? renderStockPill(b.inventory) : b.camp_note?.low_stock ? `<span class="pill pill-warning">⚠️ Lẻ size</span>` : ""}
                     ${b.camp_note?.disabled_search ? `<span class="pill pill-slate">🔇 Đã tắt Tìm kiếm</span>` : ""}
                     <div style="font-size:12px;margin-top:3px;">${esc(b.reason)}</div>
                   </div>
                   <div style="display:flex;gap:6px;">
                     <button class="btn btn-secondary btn-sm" data-open-camp="${esc(b.id)}">Xem chi tiết →</button>
                     ${b.shopee_url ? `<a class="btn btn-ghost btn-sm" href="${esc(b.shopee_url)}" target="_blank" rel="noopener">Mở Shopee ↗</a>` : ""}
                   </div>
                 </div>`
                 )
                 .join("")}
             </div>`
          : ""
      }
      <div class="scale-grid">
        ${
          (sp.winners || []).length === 0
            ? `<div class="text-muted">Chưa có camp nào đạt ROAS ≥ 9.0 với ≥ 2 đơn.</div>`
            : sp.winners
                .map(
                  (w) => `
              <div class="scale-card ${!w.caution && w.roas >= 12 ? "hot" : ""}" style="${w.caution ? "border-color:#f59e0b;background:#fffbeb;" : ""}">
                <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;">
                  <div>
                    <span class="pill ${w.caution ? "pill-warning" : w.roas >= 12 ? "pill-emerald" : "pill-success"}">${esc(w.tier_label)}</span>
                    ${w.recent_trend && w.recent_trend.status !== "WATCH_RECENT" ? `<span class="pill pill-${esc(w.recent_trend.tone)}" style="margin-left:4px;">${esc(w.recent_trend.badge)}</span>` : ""}
                    <div style="font-weight:800;font-size:14px;margin-top:5px;">${esc(w.sku_hint || w.campaign_name.slice(0, 46))}</div>
                  </div>
                  <div style="text-align:right;">
                    <div class="roas-strong ${w.caution ? "text-warning" : "text-emerald"}" style="font-size:18px;">${fmtRoas(w.roas)}</div>
                    <div class="text-muted" style="font-size:11px;">Tháng · ACOS ${fmtPct(w.acos_pct)}</div>
                    ${w.recent_7d && w.recent_7d.cost > 0 ? `<div style="font-size:11.5px;margin-top:2px;">Tuần: <b class="${roasClass(w.recent_7d.roas, w.recent_7d.cost)}">${fmtRoas(w.recent_7d.roas)}</b> (${fmtNum(w.recent_7d.conversions)} đơn)</div>` : ""}
                  </div>
                </div>
                <div style="display:flex;gap:12px;margin:8px 0;font-size:12px;color:#374151;flex-wrap:wrap;">
                  <span>Chi tháng: <b>${fmtVnd(w.cost)}</b></span>
                  <span>Thu: <b>${fmtVnd(w.revenue)}</b></span>
                  <span>Đơn: <b>${fmtNum(w.conversions)}</b></span>
                  ${w.recent_7d && w.recent_7d.cost > 0 ? `<span>Chi tuần: <b>${fmtVnd(w.recent_7d.cost)}</b></span>` : ""}
                </div>
                <div style="font-size:12.5px;color:#1f2937;">👉 ${esc(w.suggestion)}</div>
                ${w.recent_warning ? `<div class="alert-item alert-warning" style="margin-top:8px;margin-bottom:0;font-size:12px;">📉 ${esc(w.recent_warning)}</div>` : ""}
                ${w.stock_warning ? `<div class="alert-item alert-warning" style="margin-top:8px;margin-bottom:0;font-size:12px;">📦 ${esc(w.stock_warning)}</div>` : ""}
                ${w.return_warning ? `<div class="alert-item alert-warning" style="margin-top:8px;margin-bottom:0;font-size:12px;">⚠ ${esc(w.return_warning)}</div>` : ""}
                <div style="margin-top:8px;display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                  ${w.inventory ? renderStockPill(w.inventory) : ""}
                  <button class="btn btn-ghost btn-sm" data-open-camp="${esc(w.id)}">Mở chi tiết camp →</button>
                  ${w.shopee_url ? `<a class="btn btn-secondary btn-sm" href="${esc(w.shopee_url)}" target="_blank" rel="noopener">Mở camp Shopee ↗</a>` : ""}
                </div>
              </div>`
                )
                .join("")
        }
      </div>

      ${
        (sp.organic_candidates || []).length > 0
          ? `<h4 style="margin:16px 0 8px;">🌱 Top Sản Phẩm PTBH Bán Tốt Tự Nhiên (Chưa Tách Camp Riêng)</h4>
             <div class="table-wrap">
               <table>
                 <thead><tr><th>Sản phẩm</th><th>Tồn kho live</th><th class="num">Doanh số XN</th><th class="num">Đơn</th><th class="num">CTR / CR</th><th class="num">Hủy/Hoàn</th><th>Gợi ý</th></tr></thead>
                 <tbody>
                   ${sp.organic_candidates
                     .map(
                       (o) => `<tr>
                       <td><b>${esc(o.product_name.slice(0, 56))}</b> ${o.sku_hint ? `<span class="pill pill-slate">${esc(o.sku_hint)}</span>` : ""}</td>
                       <td>${o.inventory ? renderStockPill(o.inventory) : `<span class="text-muted">-</span>`}</td>
                       <td class="num"><b>${fmtVnd(o.revenue)}</b></td>
                       <td class="num">${fmtNum(o.orders)}</td>
                       <td class="num">${fmtPct(o.ctr_pct)} / ${fmtPct(o.cr_pct)}</td>
                       <td class="num ${o.bad_rate_pct >= 25 ? "text-danger" : "text-muted"}">${o.bad_rate_pct ? `${o.bad_rate_pct}%` : "-"}</td>
                       <td style="font-size:12px;">${esc(o.note)}</td>
                     </tr>`
                     )
                     .join("")}
                 </tbody>
               </table>
             </div>`
          : ""
      }
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">📅 So Sánh Hiệu Quả 1 Tuần Gần Nhất (${esc(r7.available ? r7.label : "Đang tích lũy")})</h3>
          <p class="card-desc">Tách riêng phong độ 5–7 ngày gần nhất để phát hiện sớm camp "ảo MTD" (đầu tháng bán tốt nhưng tuần qua tụt dốc hoặc hết size 0 đơn).</p>
        </div>
        ${r7.available ? `<span class="pill pill-info">${esc(r7.label)}</span>` : `<span class="pill pill-slate">Cần ≥ 3 ngày dữ liệu</span>`}
      </div>
      ${
        !r7.available
          ? `<div class="alert-item alert-info" style="margin-bottom:0;">${esc(r7.message || "Chưa đủ dữ liệu lịch sử.")}</div>`
          : `<div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(170px,1fr));margin-bottom:10px;">
               <div class="kpi-card"><div class="kpi-label">Chi phí Ads (${r7.days_span} ngày)</div><div class="kpi-val" style="font-size:18px">${fmtVnd(r7.ads_cost)}</div></div>
               <div class="kpi-card"><div class="kpi-label">Doanh số Ads (${r7.days_span} ngày)</div><div class="kpi-val" style="font-size:18px">${fmtVnd(r7.ads_revenue)}</div></div>
               <div class="kpi-card"><div class="kpi-label">ROAS (${r7.days_span} ngày)</div><div class="kpi-val ${roasClass(r7.ads_roas, r7.ads_cost)}" style="font-size:18px">${fmtRoas(r7.ads_roas)}</div></div>
               <div class="kpi-card"><div class="kpi-label">Doanh số Shop (${r7.days_span} ngày)</div><div class="kpi-val" style="font-size:18px">${fmtVnd(r7.shop_revenue)}</div></div>
             </div>
             <div class="table-wrap">
               <table>
                 <thead><tr><th>Chiến dịch đang chạy</th><th>Xu hướng tuần</th><th class="num">ROAS tháng</th><th class="num">ROAS ${r7.days_span} ngày</th><th class="num">Chi ${r7.days_span} ngày</th><th class="num">Đơn / Thu (${r7.days_span} ngày)</th><th class="num">CR tuần</th></tr></thead>
                 <tbody>
                   ${(state.data.campaigns || [])
                     .filter((c) => c.is_effectively_active && c.recent_7d && c.recent_7d.cost > 0)
                     .sort((a, b) => (b.recent_trend?.is_severe ? 2 : b.recent_trend?.is_warning ? 1 : 0) - (a.recent_trend?.is_severe ? 2 : a.recent_trend?.is_warning ? 1 : 0) || b.recent_7d.cost - a.recent_7d.cost)
                     .map(
                       (c) => `<tr class="clickable" data-open-camp="${esc(c.id)}" style="${c.recent_trend?.is_severe ? "background:#fef2f2;" : c.recent_trend?.is_warning ? "background:#fffbeb;" : ""}">
                       <td>
                         <b>${esc(c.sku_hint || c.campaign_name.slice(0, 48))}</b>
                         ${c.camp_note?.low_stock ? `<span class="pill pill-warning" style="margin-left:4px;">⚠️ Lẻ size</span>` : ""}
                         ${c.camp_note?.disabled_search ? `<span class="pill pill-slate" style="margin-left:4px;">🔇 Tắt TK</span>` : ""}
                       </td>
                       <td><span class="pill pill-${esc(c.recent_trend?.tone || "slate")}">${esc(c.recent_trend?.badge || "-")}</span></td>
                       <td class="num roas-strong ${roasClass(c.roas, c.cost)}">${fmtRoas(c.roas)}</td>
                       <td class="num roas-strong ${roasClass(c.recent_7d.roas, c.recent_7d.cost)}">${fmtRoas(c.recent_7d.roas)}</td>
                       <td class="num">${fmtVnd(c.recent_7d.cost)}</td>
                       <td class="num">${fmtNum(c.recent_7d.conversions)} đơn · ${fmtVnd(c.recent_7d.revenue)}</td>
                       <td class="num">${fmtPct(c.recent_7d.cr_pct)}</td>
                     </tr>`
                     )
                     .join("")}
                 </tbody>
               </table>
             </div>`
      }
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">⏱️ Tách Hiệu Quả Riêng 24–48h Gần Nhất (Delta Tracker)</h3>
          <p class="card-desc">Tự động trừ số liệu cộng dồn ngày hôm nay cho ngày hôm trước để đo chính xác hiệu quả sau khi đổi ảnh bìa / đổi bid.</p>
        </div>
        ${d24.available ? `<span class="pill pill-emerald">Kỳ tách: ${esc(d24.label)}</span>` : `<span class="pill pill-slate">Sẵn sàng từ ngày mai</span>`}
      </div>
      ${
        !d24.available
          ? `<div class="alert-item alert-info" style="margin-bottom:0;">${esc(d24.message)}</div>`
          : `<div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(170px,1fr));margin-bottom:10px;">
               <div class="kpi-card"><div class="kpi-label">Chi phí Ads 24h</div><div class="kpi-val" style="font-size:18px">${fmtVnd(d24.ads_cost)}</div></div>
               <div class="kpi-card"><div class="kpi-label">Doanh số Ads 24h</div><div class="kpi-val" style="font-size:18px">${fmtVnd(d24.ads_revenue)}</div></div>
               <div class="kpi-card"><div class="kpi-label">ROAS Riêng 24h</div><div class="kpi-val ${roasClass(d24.ads_roas, d24.ads_cost)}" style="font-size:18px">${fmtRoas(d24.ads_roas)}</div></div>
               <div class="kpi-card"><div class="kpi-label">Doanh số Shop 24h</div><div class="kpi-val" style="font-size:18px">${fmtVnd(d24.shop_revenue)}</div></div>
             </div>
             <div class="table-wrap">
               <table>
                 <thead><tr><th>Chiến dịch</th><th class="num">Chi phí 24h</th><th class="num">Doanh số 24h</th><th class="num">Đơn 24h</th><th class="num">ROAS 24h</th><th class="num">CPC 24h</th></tr></thead>
                 <tbody>
                   ${(state.data.campaigns || [])
                     .filter((c) => c.delta_24h && c.delta_24h.cost > 0)
                     .sort((a, b) => b.delta_24h.cost - a.delta_24h.cost)
                     .map(
                       (c) => `<tr>
                       <td><b>${esc(c.sku_hint || c.campaign_name.slice(0, 50))}</b></td>
                       <td class="num">${fmtVnd(c.delta_24h.cost)}</td>
                       <td class="num">${fmtVnd(c.delta_24h.revenue)}</td>
                       <td class="num">${fmtNum(c.delta_24h.conversions)}</td>
                       <td class="num roas-strong ${roasClass(c.delta_24h.roas, c.delta_24h.cost)}">${fmtRoas(c.delta_24h.roas)}</td>
                       <td class="num">${fmtVnd(c.delta_24h.cpc)}</td>
                     </tr>`
                     )
                     .join("")}
                 </tbody>
               </table>
             </div>`
      }
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">📦 Cảnh Báo Hoàn Hủy & Rà Soát Size Lỗi (${esc(ret?.file || "Chưa có file Order.all")})</h3>
          <p class="card-desc">Đọc từ thư mục <code>tồn kho hoàn hủy</code> để phát hiện sớm mã đang chạy Ads bị hủy/hoàn cao hoặc gãy size trước khi đốt tiền scale.</p>
        </div>
      </div>
      ${
        !ret
          ? `<div class="text-muted">Chưa tìm thấy file Order.all.*.xlsx trong thư mục tồn kho hoàn hủy.</div>`
          : `<div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(175px,1fr));margin-bottom:12px;">
               <div class="kpi-card"><div class="kpi-label">Tổng Đơn (Order.all)</div><div class="kpi-val" style="font-size:18px">${fmtNum(ret.total_orders)}</div><div class="kpi-sub"><span>Giá trị: ${fmtVnd(ret.total_value)}</span></div></div>
               <div class="kpi-card"><div class="kpi-label">Đơn Đã Hủy</div><div class="kpi-val text-danger" style="font-size:18px">${fmtNum(ret.cancelled_orders)} (${ret.cancel_rate_pct}%)</div><div class="kpi-sub"><span>Mất: <b>${fmtVnd(ret.cancelled_value)}</b></span></div></div>
               <div class="kpi-card"><div class="kpi-label">Trả Hàng / Hoàn Tiền</div><div class="kpi-val text-warning" style="font-size:18px">${fmtNum(ret.returned_orders)} (${ret.return_rate_pct}%)</div><div class="kpi-sub"><span>Cần soi form & chất vải</span></div></div>
               ${
                 ret.repeat_metrics && ret.repeat_metrics.unique_buyers > 0
                   ? `<div class="kpi-card">
                        <div class="kpi-label">🔁 Khách Quay Lại Mua Lần 2+</div>
                        <div class="kpi-val text-emerald" style="font-size:18px">${ret.repeat_metrics.repeat_rate_pct}% <span style="font-size:12px;color:#6b7280">(${ret.repeat_metrics.repeat_buyers}/${ret.repeat_metrics.unique_buyers} khách)</span></div>
                        <div class="kpi-sub"><span>Thu khách cũ: <b>${fmtVnd(ret.repeat_metrics.repeat_revenue)}</b></span></div>
                      </div>`
                   : ""
               }
               <div class="kpi-card"><div class="kpi-label">Top Lý Do Hủy</div><div style="font-size:12px;margin-top:4px;">${(ret.top_reasons || []).slice(0, 2).map((r) => `• ${esc(r.reason.replace(/^Hủy bởi người mua\s+lí do là:\s*/i, ""))} (<b>${r.count}</b>)`).join("<br>")}</div></div>
             </div>
             <div class="table-wrap">
               <table>
                 <thead><tr><th>Mã SKU / Sản phẩm</th><th>Ads riêng</th><th class="num">Tổng dòng</th><th class="num">Hủy</th><th class="num">Hoàn</th><th class="num">Tỷ lệ xấu</th><th>Phân loại (Màu / Size) hay bị hủy-hoàn</th></tr></thead>
                 <tbody>
                   ${(ret.skus || [])
                     .filter((s) => s.cancel_lines + s.return_lines > 0)
                     .slice(0, 15)
                     .map(
                       (s) => `<tr style="${s.in_active_ads && s.bad_rate_pct >= 25 ? "background:#fffbeb;" : ""}">
                       <td style="max-width:300px;"><b>${esc(s.sku)}</b><div class="text-muted" style="font-size:11.5px;">${esc(s.product_name.slice(0, 62))}</div></td>
                       <td>${s.in_active_ads ? `<span class="pill pill-danger">Đang chạy Ads</span>` : `<span class="pill pill-slate">Nhóm / TN</span>`}</td>
                       <td class="num">${s.total_lines}</td>
                       <td class="num text-danger"><b>${s.cancel_lines}</b></td>
                       <td class="num text-warning"><b>${s.return_lines}</b></td>
                       <td class="num"><b class="${s.bad_rate_pct >= 30 ? "text-danger" : "text-warning"}">${s.bad_rate_pct}%</b></td>
                       <td style="font-size:12px;">${esc((s.top_bad_variants || []).join(" · "))}</td>
                     </tr>`
                     )
                     .join("")}
                 </tbody>
               </table>
             </div>`
      }
    </div>
  `;

  panel.querySelectorAll("[data-open-camp]").forEach((b) =>
    b.addEventListener("click", () => {
      openCampaignDrawer(b.getAttribute("data-open-camp"));
    })
  );
}

function renderCreativeAuditCard() {
  const raw = state.data.creative_audit || [];
  const doneMap = state.data.checklist_done || {};
  const pool = raw.filter(
    (x) => x.scope === "SEPARATE" || !state.creativeHideTiny || x.cost >= 10000
  );

  const filtered = pool.filter((x) => {
    const isDone = Boolean(doneMap[x.id]);
    if (state.creativeFilter === "PENDING") return !isDone;
    if (state.creativeFilter === "DONE") return isDone;
    if (state.creativeFilter === "BOTH") return !isDone && x.issue_code === "BOTH";
    if (state.creativeFilter === "THUMB") return !isDone && x.need_thumb;
    if (state.creativeFilter === "CR_SKU") return !isDone && x.need_cr_sku;
    if (state.creativeFilter === "SEPARATE") return x.scope === "SEPARATE";
    if (state.creativeFilter === "GROUP") return x.scope === "GROUP_PRODUCT";
    return true;
  });

  const pendingPool = pool.filter((x) => !doneMap[x.id]);
  const sepRows = filtered.filter((x) => x.scope === "SEPARATE");
  const grpRows = filtered.filter((x) => x.scope === "GROUP_PRODUCT");

  const renderRows = (rows) =>
    rows
      .map((x) => {
        const doneAt = doneMap[x.id];
        return `
        <tr style="${doneAt ? "opacity:0.52;background:#f9fafb;" : ""}">
          <td style="width:32px;text-align:center;">
            <input class="chk-box creative-chk" type="checkbox" data-chk-id="${esc(x.id)}" ${doneAt ? "checked" : ""} />
          </td>
          <td style="max-width:290px;">
            <div style="font-weight:700;line-height:1.3;${doneAt ? "text-decoration:line-through;" : ""}">
              ${esc(x.name.length > 58 ? x.name.slice(0, 58) + "…" : x.name)}
            </div>
            <div style="display:flex;gap:5px;margin-top:4px;flex-wrap:wrap;align-items:center;">
              ${x.sku_hint ? `<span class="pill pill-slate">${esc(x.sku_hint)}</span>` : ""}
              <span class="pill ${x.scope === "SEPARATE" ? "pill-kpi" : "pill-slate"}">${esc(x.scope_label)}</span>
              ${x.inventory ? renderStockPill(x.inventory) : ""}
              ${doneAt ? `<span class="text-muted" style="font-size:11px;">✓ Xong ${esc(doneAt)}</span>` : ""}
            </div>
          </td>
          <td>
            <div style="display:flex;gap:5px;flex-wrap:wrap;">
              ${x.need_thumb ? `<span class="pill pill-warning">🖼️ Đổi Ảnh Thumb</span>` : ""}
              ${x.need_cr_sku ? `<span class="pill pill-info">🔄 Chuyển đổi & Ảnh SKU</span>` : ""}
            </div>
            <div style="font-size:12px;color:#374151;margin-top:4px;">${esc(x.action)}</div>
          </td>
          <td class="num">
            <b class="${x.need_thumb ? "text-danger" : "text-success"}">${fmtPct(x.ctr_pct)}</b>
            <div class="text-muted" style="font-size:11px;">${fmtNum(x.impressions)} xem</div>
          </td>
          <td class="num">
            <b class="${x.need_cr_sku ? "text-danger" : "text-success"}">${fmtPct(x.cr_pct)}</b>
            <div class="text-muted" style="font-size:11px;">${fmtNum(x.clicks)} click · ${fmtNum(x.conversions)} đơn</div>
          </td>
          <td class="num">
            <b>${fmtVnd(x.cost)}</b>
            <div class="text-muted" style="font-size:11px;">ROAS <b class="${roasClass(x.roas, x.cost)}">${fmtRoas(x.roas)}</b></div>
          </td>
          <td style="white-space:nowrap;">
            <button class="btn btn-secondary btn-sm creative-brief-btn" data-brief-id="${esc(x.id)}">${state.openBriefIds[x.id] ? "▲ Ẩn brief" : "📋 Brief ảnh"}</button>
            <button class="btn btn-secondary btn-sm creative-log-btn" data-sku="${esc(x.sku_hint || x.name.slice(0, 30))}" data-type="${x.need_thumb && x.need_cr_sku ? "Đổi ảnh bìa" : x.need_thumb ? "Đổi ảnh bìa" : "Tối ưu ảnh SKU / Chuyển đổi"}">+ Nhật ký</button>
            ${x.shopee_url ? `<a class="btn btn-ghost btn-sm" href="${esc(x.shopee_url)}" target="_blank" rel="noopener">Mở camp ↗</a>` : ""}
          </td>
        </tr>
        ${
          state.openBriefIds[x.id] && x.design_brief
            ? `<tr style="background:#f8fafc;">
                 <td colspan="7" style="padding:10px 14px;">
                   <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;gap:8px;flex-wrap:wrap;">
                     <span style="font-weight:800;font-size:12.5px;color:#0f172a;">🎨 Brief Thiết Kế Ảnh (Dựa trên Ảnh Thật + Tồn Kho Live + CTR/CR)</span>
                     <button class="btn btn-primary btn-sm creative-copy-brief" data-copy-brief-id="${esc(x.id)}">📋 Copy Brief gửi Designer / Canva</button>
                   </div>
                   <pre style="margin:0;white-space:pre-wrap;font-family:inherit;font-size:12px;line-height:1.5;color:#1e293b;background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:9px 11px;">${esc(x.design_brief)}</pre>
                 </td>
               </tr>`
            : ""
        }`;
      })
      .join("");

  return `
    <div class="card" id="creativeAuditSection">
      <div class="card-head">
        <div>
          <h3 class="card-title">🎨 Việc Cần Làm: Đổi Ảnh Thumb (CTR &lt; 3%) · Chuyển Đổi &amp; Ảnh SKU (CR &lt; 1,5%)</h3>
          <p class="card-desc">Xếp ưu tiên từ <b>1️⃣ Camp Riêng</b> → <b>2️⃣ Sản phẩm trong Camp Nhóm</b> (đã loại mã lịch sử tách camp). Chuẩn chung: <b>CTR &lt; 3%</b> cần đổi Thumb · <b>CR &lt; 1,5%</b> cần tối ưu Chuyển đổi / Ảnh SKU.</p>
        </div>
        <label style="display:inline-flex;align-items:center;gap:5px;font-size:12px;color:#475569;cursor:pointer;">
          <input type="checkbox" id="chkCreativeHideTiny" ${state.creativeHideTiny ? "checked" : ""} />
          Ẩn SP nhóm chi &lt; 10k
        </label>
      </div>

      <div class="toolbar">
        <div class="filter-group">
          <button class="filter-pill ${state.creativeFilter === "PENDING" ? "active" : ""}" data-crf="PENDING">Chưa xử lý (${pendingPool.length})</button>
          <button class="filter-pill ${state.creativeFilter === "BOTH" ? "active" : ""}" data-crf="BOTH">🔥 Cả Thumb &amp; SKU (${pendingPool.filter((x) => x.issue_code === "BOTH").length})</button>
          <button class="filter-pill ${state.creativeFilter === "THUMB" ? "active" : ""}" data-crf="THUMB">🖼️ Đổi Thumb &lt;3% (${pendingPool.filter((x) => x.need_thumb).length})</button>
          <button class="filter-pill ${state.creativeFilter === "CR_SKU" ? "active" : ""}" data-crf="CR_SKU">🔄 Chuyển đổi / SKU &lt;1,5% (${pendingPool.filter((x) => x.need_cr_sku).length})</button>
          <button class="filter-pill ${state.creativeFilter === "SEPARATE" ? "active" : ""}" data-crf="SEPARATE">⭐ Camp Riêng (${pool.filter((x) => x.scope === "SEPARATE").length})</button>
          <button class="filter-pill ${state.creativeFilter === "GROUP" ? "active" : ""}" data-crf="GROUP">📦 SP Camp Nhóm (${pool.filter((x) => x.scope === "GROUP_PRODUCT").length})</button>
          <button class="filter-pill ${state.creativeFilter === "DONE" ? "active" : ""}" data-crf="DONE">✓ Đã xử lý (${pool.filter((x) => Boolean(doneMap[x.id])).length})</button>
        </div>
      </div>

      ${
        filtered.length === 0
          ? `<div class="text-muted" style="text-align:center;padding:18px;">Không có mã nào trong bộ lọc này 🎉</div>`
          : `
            ${
              sepRows.length > 0
                ? `<div style="font-weight:800;font-size:13px;color:#ee4d2d;margin:6px 0;">1️⃣ ƯU TIÊN 1 — CÁC CAMP RIÊNG ĐANG CHẠY (${sepRows.length} mã)</div>
                   <div class="table-wrap" style="margin-bottom:14px;">
                     <table>
                       <thead>
                         <tr>
                           <th></th>
                           <th>Mã SP / Camp</th>
                           <th>Hạng mục cần sửa &amp; Gợi ý</th>
                           <th class="num">CTR (Chuẩn ≥3%)</th>
                           <th class="num">CR (Chuẩn ≥1,5%)</th>
                           <th class="num">Chi phí / ROAS</th>
                           <th>Thao tác</th>
                         </tr>
                       </thead>
                       <tbody>${renderRows(sepRows)}</tbody>
                     </table>
                   </div>`
                : ""
            }
            ${
              grpRows.length > 0
                ? `<div style="font-weight:800;font-size:13px;color:#2563eb;margin:10px 0 6px;">2️⃣ ƯU TIÊN 2 — SẢN PHẨM TRONG CÁC CAMP NHÓM (${grpRows.length} mã)</div>
                   <div class="table-wrap">
                     <table>
                       <thead>
                         <tr>
                           <th></th>
                           <th>Mã SP / Camp Nhóm</th>
                           <th>Hạng mục cần sửa &amp; Gợi ý</th>
                           <th class="num">CTR (Chuẩn ≥3%)</th>
                           <th class="num">CR (Chuẩn ≥1,5%)</th>
                           <th class="num">Chi phí / ROAS</th>
                           <th>Thao tác</th>
                         </tr>
                       </thead>
                       <tbody>${renderRows(grpRows)}</tbody>
                     </table>
                   </div>`
                : ""
            }
          `
      }
    </div>
  `;
}

function renderChecklist() {
  const items = state.data.checklist || [];
  const doneMap = state.data.checklist_done || {};
  const campNotes = state.data.camp_notes || {};
  const filtered = items.filter((it) => {
    const isDone = Boolean(doneMap[it.id]);
    if (state.chkFilter === "PENDING") return !isDone;
    if (state.chkFilter === "DONE") return isDone;
    if (state.chkFilter === "URGENT") return it.priority === "P1_URGENT";
    return true;
  });

  const panel = document.getElementById("panel-checklist");
  panel.innerHTML = `
    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">📋 Danh Sách Việc Care Ads Ưu Tiên (${state.tag.slice(0,2)}/${state.tag.slice(2)})</h3>
          <p class="card-desc">Chỉ gồm camp đang chạy (đã loại camp Tạm dừng &amp; 0đ trong 2–3 ngày gần nhất). Đối chiếu cả <b>Toàn tháng + 1 tuần gần nhất</b>, KPI ROAS ≥ 9.0, min bid 720đ, có thể tắt riêng Tìm kiếm hoặc Khám phá.</p>
        </div>
        <div class="filter-group">
          <button class="filter-pill ${state.chkFilter === "PENDING" ? "active" : ""}" data-chk-filter="PENDING">Chưa làm (${items.filter(i => !doneMap[i.id]).length})</button>
          <button class="filter-pill ${state.chkFilter === "URGENT" ? "active" : ""}" data-chk-filter="URGENT">Khẩn cấp (${items.filter(i => i.priority === "P1_URGENT").length})</button>
          <button class="filter-pill ${state.chkFilter === "ALL" ? "active" : ""}" data-chk-filter="ALL">Tất cả (${items.length})</button>
          <button class="filter-pill ${state.chkFilter === "DONE" ? "active" : ""}" data-chk-filter="DONE">Đã xong (${items.filter(i => Boolean(doneMap[i.id])).length})</button>
          <button class="btn btn-secondary btn-sm" id="btnCopyChecklist">📋 Copy Checklist</button>
        </div>
      </div>
      <div id="checklistRows">
        ${
          filtered.length === 0
            ? `<div class="text-muted" style="padding:20px;text-align:center;">Không có mục nào trong bộ lọc này 🎉</div>`
            : filtered
                .map((it) => {
                  const doneAt = doneMap[it.id];
                  const cn = campNotes[it.camp_id] || {};
                  return `
                  <div class="checklist-item ${doneAt ? "done" : ""}">
                    <input class="chk-box" type="checkbox" data-chk-id="${esc(it.id)}" ${doneAt ? "checked" : ""} />
                    <div class="chk-main">
                      <div class="chk-meta">
                        ${prioBadge(it.priority)}
                        <span class="pill pill-slate">${esc(it.category)}</span>
                        <strong>${esc(it.target)}</strong>
                        ${cn.low_stock ? `<span class="pill pill-warning">⚠️ Lẻ size</span>` : ""}
                        ${cn.disabled_search ? `<span class="pill pill-slate">🔇 Đã tắt Tìm kiếm</span>` : ""}
                        ${cn.disabled_discovery ? `<span class="pill pill-slate">🔇 Đã tắt Khám phá</span>` : ""}
                        ${doneAt ? `<span class="text-muted" style="font-size:11.5px;">✓ Xong lúc ${esc(doneAt)}</span>` : ""}
                      </div>
                      <div class="chk-title">${esc(it.title)}</div>
                      <div class="chk-action">👉 ${esc(it.action)}</div>
                    </div>
                    <div class="chk-right">
                      <button class="btn btn-ghost btn-sm" data-open-target="${esc(it.nav_tab)}" data-camp-id="${esc(it.camp_id || "")}">
                        Xem chi tiết →
                      </button>
                      ${it.shopee_url ? `<a class="btn btn-secondary btn-sm" href="${esc(it.shopee_url)}" target="_blank" rel="noopener">Mở Shopee ↗</a>` : ""}
                    </div>
                  </div>`;
                })
                .join("")
        }
      </div>
    </div>
    ${renderCreativeAuditCard()}
  `;

  panel.querySelectorAll("[data-chk-filter]").forEach((b) => {
    b.addEventListener("click", () => {
      state.chkFilter = b.getAttribute("data-chk-filter");
      renderChecklist();
    });
  });

  panel.querySelectorAll("[data-crf]").forEach((b) => {
    b.addEventListener("click", () => {
      state.creativeFilter = b.getAttribute("data-crf");
      renderChecklist();
    });
  });

  document.getElementById("chkCreativeHideTiny")?.addEventListener("change", (e) => {
    state.creativeHideTiny = e.target.checked;
    renderChecklist();
  });

  panel.querySelectorAll(".creative-brief-btn").forEach((b) => {
    b.addEventListener("click", () => {
      const id = b.getAttribute("data-brief-id");
      state.openBriefIds[id] = !state.openBriefIds[id];
      renderChecklist();
    });
  });

  panel.querySelectorAll(".creative-copy-brief").forEach((b) => {
    b.addEventListener("click", () => {
      const id = b.getAttribute("data-copy-brief-id");
      const item = (state.data.creative_audit || []).find((x) => x.id === id);
      if (item?.design_brief) copyText(item.design_brief, "Đã copy Brief thiết kế ảnh");
    });
  });

  panel.querySelectorAll(".creative-log-btn").forEach((b) => {
    b.addEventListener("click", () => {
      const sku = b.getAttribute("data-sku");
      const ctype = b.getAttribute("data-type");
      switchTab("changelog");
      renderChangelog(sku);
      const sel = document.getElementById("logType");
      if (sel) sel.value = ctype;
      document.getElementById("logNote")?.focus();
    });
  });

  panel.querySelectorAll(".chk-box").forEach((cb) => {
    cb.addEventListener("change", async () => {
      const itemId = cb.getAttribute("data-chk-id");
      const res = await fetch("/api/checklist/toggle", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tag: state.tag, item_id: itemId, done: cb.checked }),
      });
      const out = await res.json();
      state.data.checklist_done = out.done_map;
      renderKpiStrip();
      renderChecklist();
    });
  });

  panel.querySelectorAll("[data-open-target]").forEach((b) => {
    b.addEventListener("click", () => {
      const tab = b.getAttribute("data-open-target");
      const cid = b.getAttribute("data-camp-id");
      if (tab === "miner_waste") {
        state.minerView = "WASTE";
        switchTab("miner");
        renderMiner();
        return;
      }
      if (tab === "miner") {
        state.minerView = "MINE";
        switchTab("miner");
        renderMiner();
        return;
      }
      if (tab === "campaigns" && cid) {
        openCampaignDrawer(cid);
        return;
      }
      switchTab(tab);
    });
  });

  document.getElementById("btnCopyChecklist")?.addEventListener("click", () => {
    const lines = items
      .filter((it) => !doneMap[it.id])
      .map((it, idx) => `${idx + 1}. [${it.category}] ${it.title} => ${it.action}`);
    copyText(lines.join("\n"), "Đã copy Checklist chưa làm");
  });
}

function renderBucketMini(c) {
  if (c.kind !== "manual" || !c.buckets) {
    if (c.product_id) {
      return `<div class="text-muted" style="font-size:12px;">Camp ROAS tự động (1 SP)</div>`;
    }
    const burns = (c.group_products || []).filter((p) => p.flag === "BURN_ZERO").length;
    const brk = (c.group_broken_stock || []).length;
    const totalP = (c.group_products || []).length;
    return `<div class="text-muted" style="font-size:12px;">Camp Nhóm ROAS · ${totalP} SP${burns ? ` · <b class="text-danger">${burns} mã đốt ≥50k</b>` : ""}${brk ? ` · <b class="text-warning">📦 ${brk} mã lẻ size</b>` : ""}</div>`;
  }
  const b = c.buckets;
  const total = Math.max(1, b.discovery.cost + b.broad.cost + b.exact.cost);
  const pD = Math.round((b.discovery.cost / total) * 100);
  const pB = Math.round((b.broad.cost / total) * 100);
  const pE = Math.max(0, 100 - pD - pB);
  return `
    <div class="bucket-mini">
      <div class="bucket-bar" title="Tím: Khám phá ${pD}% | Vàng: Mở rộng ${pB}% | Xanh: Chính xác ${pE}%">
        <div class="seg-disc" style="width:${pD}%"></div>
        <div class="seg-broad" style="width:${pB}%"></div>
        <div class="seg-exact" style="width:${pE}%"></div>
      </div>
      <div class="bucket-legend">
        <span><span style="color:#8b5cf6">●</span> KP: <b>${fmtRoas(b.discovery.roas)}</b></span>
        <span><span style="color:#f59e0b">●</span> MR: <b>${fmtRoas(b.broad.roas)}</b></span>
        <span><span style="color:#10b981">●</span> CX: <b>${fmtRoas(b.exact.roas)}</b></span>
      </div>
    </div>
  `;
}

function renderCampaigns() {
  const all = state.data.campaigns || [];
  const r7Meta = state.data.recent_7d || {};
  let rows = all.filter((c) => {
    if (state.campFilter === "ACTIVE" && !c.is_effectively_active) return false;
    if (state.campFilter === "PAUSED" && c.is_effectively_active) return false;
    if (state.campFilter === "RECENT_WARN" && !(c.recent_trend && c.recent_trend.is_warning)) return false;
    if (state.campFilter === "PNL_LOSS" && !(c.is_effectively_active && (c.pnl?.incremental_loss || (c.pnl?.has_cogs && c.pnl.net_profit < 0)))) return false;
    if (state.campFilter === "FUNNEL" && !(c.is_effectively_active && c.funnel?.is_traffic_funnel)) return false;
    if (state.campFilter === "LOW_STOCK" && !(c.is_effectively_active && c.inventory && c.inventory.is_warning)) return false;
    if (["SCALE", "KEEP", "OPTIMIZE", "DROP", "WAIT"].includes(state.campFilter) && c.kpi.tier !== state.campFilter) return false;
    if (state.campFilter === "MANUAL" && c.kind !== "manual") return false;
    if (state.campFilter === "GROUP" && c.kind !== "group_roas") return false;
    if (state.campSearch) {
      const q = state.campSearch.toLowerCase();
      if (!c.campaign_name.toLowerCase().includes(q) && !(c.sku_hint || "").toLowerCase().includes(q)) return false;
    }
    return true;
  });

  const sorters = {
    cost_desc: (a, b) => b.cost - a.cost,
    roas_asc: (a, b) => a.roas - b.roas,
    roas_desc: (a, b) => b.roas - a.roas,
    r7_roas_asc: (a, b) => (a.recent_7d?.roas ?? 999) - (b.recent_7d?.roas ?? 999),
    pnl_asc: (a, b) => {
      const av = a.pnl ? (a.pnl.has_cogs ? a.pnl.net_profit : a.pnl.net_before_cogs) : 0;
      const bv = b.pnl ? (b.pnl.has_cogs ? b.pnl.net_profit : b.pnl.net_before_cogs) : 0;
      return av - bv;
    },
    rev_desc: (a, b) => b.revenue - a.revenue,
  };
  rows.sort(sorters[state.campSort] || sorters.cost_desc);

  const warnCount = all.filter((c) => c.recent_trend && c.recent_trend.is_warning).length;
  const pnlLossCount = all.filter((c) => c.is_effectively_active && (c.pnl?.incremental_loss || (c.pnl?.has_cogs && c.pnl.net_profit < 0))).length;
  const funnelCount = all.filter((c) => c.is_effectively_active && c.funnel?.is_traffic_funnel).length;
  const stockWarnCount = all.filter((c) => c.is_effectively_active && c.inventory && c.inventory.is_warning).length;
  const filters = [
    ["ALL", `Tất cả (${all.length})`],
    ["ACTIVE", `Đang chạy (${all.filter(c => c.is_effectively_active).length})`],
    ["RECENT_WARN", `⚠️ Cảnh báo tuần qua (${warnCount})`],
    ["PNL_LOSS", `💸 Lỗ P&L (${pnlLossCount})`],
    ["FUNNEL", `🧲 Phễu Traffic (${funnelCount})`],
    ["LOW_STOCK", `📦 Lẻ size / Thiếu tồn (${stockWarnCount})`],
    ["PAUSED", `Tạm dừng (${all.filter(c => !c.is_effectively_active).length})`],
    ["OPTIMIZE", `Vùng 5–8.9 (${all.filter(c => c.kpi.tier === "OPTIMIZE").length})`],
    ["DROP", `Báo động <5 (${all.filter(c => c.kpi.tier === "DROP").length})`],
    ["KEEP", `Đạt KPI ≥9 (${all.filter(c => c.kpi.tier === "KEEP").length})`],
    ["SCALE", `Đẩy mạnh ≥12 (${all.filter(c => c.kpi.tier === "SCALE").length})`],
    ["WAIT", `Chờ test ≤200k (${all.filter(c => c.kpi.tier === "WAIT").length})`],
    ["MANUAL", "Chỉ Thủ công"],
    ["GROUP", "Chỉ Nhóm ROAS"],
  ];

  const panel = document.getElementById("panel-campaigns");
  panel.innerHTML = `
    <div class="card">
      <div class="toolbar">
        <div class="filter-group">
          ${filters.map(([k, lbl]) => `<button class="filter-pill ${state.campFilter === k ? "active" : ""}" data-cf="${k}">${lbl}</button>`).join("")}
        </div>
        <div class="filter-group">
          <input class="input" id="campSearchInput" placeholder="Tìm mã SKU hoặc tên camp..." value="${esc(state.campSearch)}" />
          <select class="input" id="campSortSelect">
            <option value="cost_desc" ${state.campSort === "cost_desc" ? "selected" : ""}>Sắp xếp: Chi phí cao → thấp</option>
            <option value="r7_roas_asc" ${state.campSort === "r7_roas_asc" ? "selected" : ""}>Sắp xếp: ROAS tuần qua thấp → cao</option>
            <option value="pnl_asc" ${state.campSort === "pnl_asc" ? "selected" : ""}>Sắp xếp: Thực thu / Lãi P&amp;L thấp → cao</option>
            <option value="roas_asc" ${state.campSort === "roas_asc" ? "selected" : ""}>Sắp xếp: ROAS tháng thấp → cao</option>
            <option value="roas_desc" ${state.campSort === "roas_desc" ? "selected" : ""}>Sắp xếp: ROAS tháng cao → thấp</option>
            <option value="rev_desc" ${state.campSort === "rev_desc" ? "selected" : ""}>Sắp xếp: Doanh số cao → thấp</option>
          </select>
        </div>
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Chiến dịch / Mã SP</th>
              <th>Phân loại KPI</th>
              <th class="num">Chi phí</th>
              <th class="num">Doanh số</th>
              <th class="num">ROAS tháng</th>
              <th class="num">${r7Meta.available ? `${r7Meta.days_span} ngày gần nhất` : "Tuần gần nhất"}</th>
              <th class="num">${state.data.shop_pnl?.has_cogs ? "Lãi ròng P&L" : "Thực thu (P&L)"}</th>
              <th class="num">CTR / CR</th>
              <th class="num">CPC TB</th>
              <th>3 Rổ (KP · MR · CX) / Nhóm</th>
            </tr>
          </thead>
          <tbody>
            ${rows
              .map((c) => {
                const r7 = c.recent_7d;
                const rt = c.recent_trend || {};
                const cn = c.camp_note || {};
                const rowStyle = rt.is_severe ? "background:#fef2f2;" : rt.is_warning ? "background:#fffbeb;" : "";
                return `
              <tr class="clickable" data-camp-row="${esc(c.id)}" style="${rowStyle}">
                <td style="max-width:290px;">
                  <div style="font-weight:700;line-height:1.3;">${esc(c.campaign_name.length > 58 ? c.campaign_name.slice(0, 58) + "…" : c.campaign_name)}</div>
                  <div style="display:flex;gap:5px;margin-top:4px;flex-wrap:wrap;align-items:center;">
                    ${c.sku_hint ? `<span class="pill pill-slate">${esc(c.sku_hint)}</span>` : ""}
                    <span class="pill ${c.kind === "manual" ? "pill-info" : "pill-kpi"}">${c.kind === "manual" ? "Thủ công" : c.product_id ? "ROAS tự động" : "Nhóm ROAS"}</span>
                    <span class="pill ${c.is_effectively_active ? "pill-success" : "pill-slate"}">${esc(c.status)}</span>
                    ${c.inventory ? renderStockPill(c.inventory) : cn.low_stock ? `<span class="pill pill-warning" title="${esc(cn.note || "Lẻ size / thiếu tồn")}">⚠️ Lẻ size</span>` : ""}
                    ${c.funnel?.is_traffic_funnel ? `<span class="pill pill-info" title="Doanh số mua chéo SP khác: ${fmtVnd(c.funnel.halo_revenue)} (${c.funnel.halo_pct}%)">🧲 Phễu ${c.funnel.halo_pct}%</span>` : ""}
                    ${cn.disabled_search ? `<span class="pill pill-slate" title="Đã tắt vị trí Tìm kiếm">🔇 Tắt TK</span>` : ""}
                    ${cn.disabled_discovery ? `<span class="pill pill-slate" title="Đã tắt vị trí Khám phá">🔇 Tắt KP</span>` : ""}
                    ${c.shopee_url ? `<a class="pill pill-kpi" href="${esc(c.shopee_url)}" target="_blank" rel="noopener" onclick="event.stopPropagation()" style="text-decoration:none;">Mở Shopee ↗</a>` : ""}
                  </div>
                </td>
                <td>
                  <span class="pill pill-${esc(c.kpi.tone)}">${esc(c.kpi.badge)}</span>
                  ${
                    c.real_acos_tier === "PASS_REAL_11"
                      ? `<div style="margin-top:3px;"><span class="pill pill-emerald" style="font-size:10px;">✅ ACOS thực ${fmtPct(c.real_acos_pct)} ≤ 11%</span></div>`
                      : c.real_acos_tier === "BUFFER_9_TO_REAL"
                      ? `<div style="margin-top:3px;"><span class="pill pill-warning" style="font-size:10px;">⚡ Đệm (ACOS thực ${fmtPct(c.real_acos_pct)})</span></div>`
                      : c.real_acos_tier === "BELOW_9"
                      ? `<div style="margin-top:3px;"><span class="pill pill-danger" style="font-size:10px;">🔻 Kéo ACOS thực tăng</span></div>`
                      : ""
                  }
                </td>
                <td class="num"><b>${fmtVnd(c.cost)}</b><br><span class="text-muted">${fmtNum(c.conversions)} đơn</span></td>
                <td class="num">${fmtVnd(c.revenue)}<br><span class="text-muted">${c.revenue > 0 ? `ACOS ${fmtPct(c.acos_pct)}` : "-"}</span></td>
                <td class="num roas-strong ${roasClass(c.roas, c.cost)}">${fmtRoas(c.roas)}</td>
                <td class="num">
                  ${
                    c.is_effectively_active && r7
                      ? `<div class="roas-strong ${roasClass(r7.roas, r7.cost)}">${fmtRoas(r7.roas)}</div>
                         <div style="margin-top:2px;"><span class="pill pill-${esc(rt.tone || "slate")}" style="font-size:10.5px;">${esc(rt.badge || "")}</span></div>
                         <div class="text-muted" style="font-size:11px;margin-top:2px;">${fmtVnd(r7.cost)} · ${fmtNum(r7.conversions)} đơn</div>`
                      : `<span class="text-muted">-</span>`
                  }
                </td>
                <td class="num">
                  ${(() => {
                    const p = c.pnl;
                    if (!p) return `<span class="text-muted">-</span>`;
                    const mainVal = p.has_cogs ? p.net_profit : p.net_before_cogs;
                    const cls = mainVal < 0 ? "text-danger" : p.has_cogs ? "text-emerald" : "";
                    const sub1 = p.has_cogs
                      ? `${p.net_profit_pct}% DT${p.breakeven_roas ? ` · HV ${fmtRoas(p.breakeven_roas)}` : ""}`
                      : `${p.net_before_cogs_pct}% DT`;
                    const incBadge = p.incremental_loss
                      ? `<div style="margin-top:2px;"><span class="pill pill-danger" style="font-size:10px;">💸 Lỗ 7 ngày</span></div>`
                      : "";
                    const cogsLine =
                      p.unit_cogs > 0
                        ? `<div class="text-muted" style="font-size:10.5px;">Vốn ${fmtVnd(p.unit_cogs)} · Bán ${fmtVnd(p.avg_sell_price)}</div>`
                        : "";
                    return `<div class="${cls}" style="font-weight:700;">${fmtVnd(mainVal)}</div><div class="text-muted" style="font-size:11px;">${sub1}</div>${cogsLine}${incBadge}`;
                  })()}
                </td>
                <td class="num">${fmtPct(c.ctr_pct)}<br><span class="text-muted">CR ${fmtPct(c.cr_pct)}</span></td>
                <td class="num">${fmtVnd(c.cpc)}</td>
                <td>${renderBucketMini(c)}</td>
              </tr>`;
              })
              .join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;

  panel.querySelectorAll("[data-cf]").forEach((b) =>
    b.addEventListener("click", () => {
      state.campFilter = b.getAttribute("data-cf");
      renderCampaigns();
    })
  );
  document.getElementById("campSearchInput")?.addEventListener("input", (e) => {
    state.campSearch = e.target.value;
    renderCampaigns();
  });
  document.getElementById("campSortSelect")?.addEventListener("change", (e) => {
    state.campSort = e.target.value;
    renderCampaigns();
  });
  panel.querySelectorAll("[data-camp-row]").forEach((tr) =>
    tr.addEventListener("click", () => openCampaignDrawer(tr.getAttribute("data-camp-row")))
  );
}

function openCampaignDrawer(campId) {
  const camp = (state.data.campaigns || []).find((c) => c.id === campId);
  if (!camp) return;
  state.drawerCampId = campId;
  state.kwFilter = "ALL";
  document.getElementById("drawerBackdrop").classList.remove("hidden");
  document.getElementById("campaignDrawer").classList.remove("hidden");
  renderDrawerContent(camp);
}

function closeDrawer() {
  document.getElementById("drawerBackdrop").classList.add("hidden");
  document.getElementById("campaignDrawer").classList.add("hidden");
  state.drawerCampId = null;
}

function renderDrawerContent(c) {
  document.getElementById("drawerTitle").textContent = c.campaign_name;
  const shopeeBtn = document.getElementById("drawerOpenShopee");
  if (shopeeBtn) {
    if (c.shopee_url) {
      shopeeBtn.href = c.shopee_url;
      shopeeBtn.classList.remove("hidden");
    } else {
      shopeeBtn.classList.add("hidden");
    }
  }
  document.getElementById("drawerBadges").innerHTML = `
    ${c.sku_hint ? `<span class="pill pill-slate">${esc(c.sku_hint)}</span>` : ""}
    <span class="pill pill-${esc(c.kpi.tone)}">${esc(c.kpi.badge)}</span>
    <span class="pill ${c.kind === "manual" ? "pill-info" : "pill-kpi"}">${esc(c.bid_method)}</span>
    <span class="pill ${c.is_effectively_active ? "pill-success" : "pill-slate"}">${esc(c.status)}</span>
  `;

  const r7Meta = state.data.recent_7d || {};
  const r7 = c.recent_7d;
  const rt = c.recent_trend || {};
  const cn = c.camp_note || {};

  let html = `
    <div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(130px,1fr));margin-bottom:12px;">
      <div class="kpi-card"><div class="kpi-label">Chi phí (Tháng)</div><div class="kpi-val" style="font-size:17px">${fmtVnd(c.cost)}</div></div>
      <div class="kpi-card"><div class="kpi-label">Doanh số (Tháng)</div><div class="kpi-val" style="font-size:17px">${fmtVnd(c.revenue)}</div></div>
      <div class="kpi-card"><div class="kpi-label">ROAS / ACOS</div><div class="kpi-val ${roasClass(c.roas, c.cost)}" style="font-size:17px">${fmtRoas(c.roas)} <span style="font-size:12px;color:#6b7280">(${c.revenue ? fmtPct(c.acos_pct) : "-"})</span></div></div>
      <div class="kpi-card"><div class="kpi-label">Đơn / CR</div><div class="kpi-val" style="font-size:17px">${fmtNum(c.conversions)} <span style="font-size:12px;color:#6b7280">(${fmtPct(c.cr_pct)})</span></div></div>
      <div class="kpi-card"><div class="kpi-label">CPC TB / CTR</div><div class="kpi-val" style="font-size:17px">${fmtVnd(c.cpc)} <span style="font-size:12px;color:#6b7280">(${fmtPct(c.ctr_pct)})</span></div></div>
    </div>
    ${
      r7Meta.available && r7
        ? `<div class="card" style="padding:10px 13px;margin-bottom:12px;background:${rt.is_severe ? "#fef2f2" : rt.is_warning ? "#fffbeb" : "#f8fafc"};border-color:${rt.is_severe ? "#fca5a5" : rt.is_warning ? "#fcd34d" : "#e2e8f0"};">
             <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
               <span style="font-weight:800;font-size:13px;">📅 Phong độ ${esc(r7Meta.label)}</span>
               <span class="pill pill-${esc(rt.tone || "slate")}">${esc(rt.badge || "")}</span>
             </div>
             <div style="display:flex;gap:16px;flex-wrap:wrap;margin-top:6px;font-size:12.5px;">
               <span>Chi: <b>${fmtVnd(r7.cost)}</b></span>
               <span>Doanh số: <b>${fmtVnd(r7.revenue)}</b></span>
               <span>Đơn: <b>${fmtNum(r7.conversions)}</b></span>
               <span>ROAS tuần: <b class="${roasClass(r7.roas, r7.cost)}">${fmtRoas(r7.roas)}</b> (Tháng: ${fmtRoas(c.roas)})</span>
               <span>CTR / CR: <b>${fmtPct(r7.ctr_pct)} / ${fmtPct(r7.cr_pct)}</b></span>
             </div>
             ${rt.summary ? `<div style="font-size:12.5px;margin-top:5px;color:${rt.is_severe ? "#b91c1c" : rt.is_warning ? "#92400e" : "#065f46"};"><b>→</b> ${esc(rt.summary)}</div>` : ""}
           </div>`
        : ""
    }
    ${renderInventoryMatrixCard(c.inventory, state.data.inventory)}
    ${(() => {
      const p = c.pnl;
      if (!p) return "";
      const shopeeIdMatch = (c.shopee_url || "").match(/\/(\d+)(?:\?|$)/);
      const shopeeCid = shopeeIdMatch ? shopeeIdMatch[1] : "";
      const hasHourlyForCamp = Boolean(shopeeCid && state.data.hourly_ads?.by_id?.[shopeeCid]);
      const mainVal = p.has_cogs ? p.net_profit : p.net_before_cogs;
      const isBad = mainVal < 0 || p.incremental_loss;
      const bg = isBad ? "#fef2f2" : "#f8fafc";
      const bd = isBad ? "#fca5a5" : "#cbd5e1";
      const rp = p.recent;
      return `
      <div class="card" style="padding:10px 13px;margin-bottom:12px;background:${bg};border-color:${bd};">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
          <span style="font-weight:800;font-size:13px;">💵 Bóc Tách P&amp;L &amp; Giá Vốn Thực Tế</span>
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            ${
              p.unit_cogs > 0
                ? `<span class="pill pill-info">Giá vốn: ${fmtVnd(p.unit_cogs)}/sp · Bán TB: ${fmtVnd(p.avg_sell_price)}/sp</span>`
                : `<span class="pill pill-slate">Chưa có Giá vốn</span>`
            }
            ${
              hasHourlyForCamp
                ? `<button class="btn btn-secondary btn-sm" id="btnJumpCampHourly" data-hourly-cid="${esc(shopeeCid)}">⏰ Xem Khung Giờ 24h</button>`
                : ""
            }
          </div>
        </div>
        <div style="display:flex;gap:14px;flex-wrap:wrap;font-size:12.2px;color:#1f2937;">
          <span>Phí sàn + Thuế: <b class="text-danger">-${fmtVnd(p.platform_fee + p.tax_fee)}</b></span>
          <span>Phí đơn + Đóng gói: <b class="text-danger">-${fmtVnd(p.order_and_pack_fee)}</b></span>
          <span>Ads: <b class="text-danger">-${fmtVnd(p.ads_cost)}</b></span>
          <span>Thực thu trước vốn: <b class="${p.net_before_cogs >= 0 ? "text-emerald" : "text-danger"}">${fmtVnd(p.net_before_cogs)}</b> (${p.net_before_cogs_pct}% DT)</span>
          ${
            p.has_cogs
              ? `<span>Giá vốn: <b class="text-danger">-${fmtVnd(p.cogs_vnd)}</b></span>
                 <span>Lãi ròng: <b class="${p.net_profit >= 0 ? "text-emerald" : "text-danger"}">${fmtVnd(p.net_profit)}</b> (${p.net_profit_pct}% DT${p.breakeven_roas ? ` · ROAS hòa vốn ${fmtRoas(p.breakeven_roas)}` : ""})</span>`
              : ""
          }
        </div>
        ${
          rp
            ? `<div style="margin-top:6px;padding-top:6px;border-top:1px dashed #cbd5e1;font-size:12px;">
                 <b>P&amp;L biên ${r7Meta.days_span || 6} ngày gần nhất:</b>
                 Chi Ads ${fmtVnd(rp.ads_cost)} · Thu ${fmtVnd(rp.revenue)} · Phí ${fmtVnd(rp.operating_fees)}
                 → ${p.has_cogs ? `Lãi ròng tuần: <b class="${rp.net_profit >= 0 ? "text-emerald" : "text-danger"}">${fmtVnd(rp.net_profit)}</b>` : `Thực thu tuần (trước vốn): <b class="${rp.net_before_cogs >= 0 ? "text-emerald" : "text-danger"}">${fmtVnd(rp.net_before_cogs)}</b>`}
                 ${p.incremental_loss ? ` <span class="pill pill-danger" style="margin-left:4px;">⚠️ Bẫy ROAS biên (Mục 4): Phần chi gần đây đang âm tiền thật!</span>` : ""}
               </div>`
            : ""
        }
          ${
            c.funnel && c.revenue > 0
              ? `<div style="margin-top:6px;padding-top:6px;border-top:1px dashed #cbd5e1;font-size:12px;">
                   <b>🧲 Hiệu ứng Phễu Traffic (Mua chéo trong shop):</b>
                   Doanh số trực tiếp <b>${fmtVnd(c.funnel.direct_revenue)}</b> · Mua chéo SP khác <b>${fmtVnd(c.funnel.halo_revenue)}</b> (<b>${c.funnel.halo_pct}%</b>)
                   ${c.funnel.is_traffic_funnel ? `<span class="pill pill-info" style="margin-left:4px;">Đang hút traffic tốt cho shop</span>` : ""}
                 </div>`
              : ""
          }
      </div>`;
    })()}
    <div class="card" style="padding:10px 13px;margin-bottom:14px;background:#fcfcfd;">
      <div style="font-weight:800;font-size:12.5px;margin-bottom:6px;">📝 Trạng Thái &amp; Ghi Chú Vận Hành Camp (Tự động cập nhật vào gợi ý Care)</div>
      <div style="display:flex;gap:14px;flex-wrap:wrap;margin-bottom:8px;font-size:12.5px;">
        <label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;">
          <input type="checkbox" id="cnLowStock" ${cn.low_stock ? "checked" : ""} /> ⚠️ Lẻ size / thiếu tồn kho
        </label>
        ${
          c.kind === "manual"
            ? `<label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;">
                 <input type="checkbox" id="cnDisSearch" ${cn.disabled_search ? "checked" : ""} /> 🔇 Đã tắt vị trí Tìm kiếm
               </label>
               <label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;">
                 <input type="checkbox" id="cnDisDisc" ${cn.disabled_discovery ? "checked" : ""} /> 🔇 Đã tắt vị trí Khám phá
               </label>`
            : ""
        }
      </div>
      <div style="display:flex;gap:8px;align-items:center;">
        <input class="input" id="cnNoteText" style="flex:1;" placeholder="Vd: Lẻ size chỉ còn M, L — giữ Khám phá thầu 950đ..." value="${esc(cn.note || "")}" />
        <button class="btn btn-primary btn-sm" id="btnSaveCampNote">💾 Lưu ghi chú</button>
      </div>
    </div>
  `;

  if (c.kind === "manual") {
    const b = c.buckets;
    const d = c.diagnosis;
    html += `
      <div class="bucket-cards">
        <div class="bucket-card">
          <h4><span>🟣 Rổ 1: Khám Phá (Bật/Tắt riêng được)</span><b class="${roasClass(b.discovery.roas, b.discovery.cost)}">ROAS ${fmtRoas(b.discovery.roas)}</b></h4>
          <div class="bucket-kv"><span>Chi phí</span><b>${fmtVnd(b.discovery.cost)}</b></div>
          <div class="bucket-kv"><span>Doanh số / Đơn</span><b>${fmtVnd(b.discovery.revenue)} (${fmtNum(b.discovery.conversions)})</b></div>
          <div class="bucket-kv"><span>Click / CPC TB</span><b>${fmtNum(b.discovery.clicks)} · ${fmtVnd(b.discovery.cpc)}</b></div>
        </div>
        <div class="bucket-card">
          <h4><span>🟠 Rổ 2: Từ Khóa Mở Rộng</span><b class="${roasClass(b.broad.roas, b.broad.cost)}">ROAS ${fmtRoas(b.broad.roas)}</b></h4>
          <div class="bucket-kv"><span>Chi phí</span><b>${fmtVnd(b.broad.cost)}</b></div>
          <div class="bucket-kv"><span>Doanh số / Đơn</span><b>${fmtVnd(b.broad.revenue)} (${fmtNum(b.broad.conversions)})</b></div>
          <div class="bucket-kv"><span>Click / CPC TB</span><b>${fmtNum(b.broad.clicks)} · ${fmtVnd(b.broad.cpc)}</b></div>
        </div>
        <div class="bucket-card">
          <h4><span>🟢 Rổ 3: Từ Khóa Chính Xác</span><b class="${roasClass(b.exact.roas, b.exact.cost)}">ROAS ${fmtRoas(b.exact.roas)}</b></h4>
          <div class="bucket-kv"><span>Chi phí</span><b>${fmtVnd(b.exact.cost)}</b></div>
          <div class="bucket-kv"><span>Doanh số / Đơn</span><b>${fmtVnd(b.exact.revenue)} (${fmtNum(b.exact.conversions)})</b></div>
          <div class="bucket-kv"><span>Click / CPC TB</span><b>${fmtNum(b.exact.clicks)} · ${fmtVnd(b.exact.cpc)}</b></div>
        </div>
      </div>

      <div class="diag-box ${c.roas >= 9 ? "good" : ""}">
        <h4>${c.roas >= 9 ? "✅ Đã đạt KPI ROAS ≥ 9.0 — Điểm cần giữ & tối ưu thêm" : "🩺 Chẩn đoán & Đòn bẩy kéo về KPI ROAS ≥ 9.0 (ACOS ≤ 11,1%)"}</h4>
        <ul>
          ${(d.causes || []).map((x) => `<li>${esc(x.text)}</li>`).join("")}
          ${(d.steps || []).map((x) => `<li><b>Hướng xử lý:</b> ${esc(x)}</li>`).join("")}
        </ul>
        ${
          c.roas < 9 && c.revenue > 0
            ? `<div class="sim-grid">
                <div class="sim-box"><div class="text-muted">CPC TB hiện tại</div><div class="big">${fmtVnd(d.current_cpc)}</div></div>
                <div class="sim-box"><div class="text-muted">CPC mục tiêu để đạt ROAS 9 (giữ nguyên CR)</div><div class="big text-info">${d.needed_cpc_for_9 < 720 ? `${fmtVnd(d.needed_cpc_for_9)} (< sàn 720đ)` : fmtVnd(d.needed_cpc_for_9)}</div></div>
                <div class="sim-box"><div class="text-muted">CR hiện tại</div><div class="big">${fmtPct(d.current_cr_pct)}</div></div>
                <div class="sim-box"><div class="text-muted">CR mục tiêu để đạt ROAS 9 (giữ nguyên CPC)</div><div class="big text-emerald">${fmtPct(d.needed_cr_for_9)}</div></div>
              </div>`
            : ""
        }
      </div>
    `;

    if (c.brand_summary && (c.brand_summary.cost > 0 || c.brand_summary.keywords.length > 0)) {
      const bs = c.brand_summary;
      html += `
        <div class="card" style="padding:10px 13px;background:#f8fafc;">
          <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;font-size:12.5px;">
            <span>🏷️ <b>Nhóm từ thương hiệu "generos" (bỏ qua phân tích theo quy tắc):</b> ${bs.keywords.length} từ · Chi ${fmtVnd(bs.cost)} · Thu ${fmtVnd(bs.revenue)} · ROAS ${fmtRoas(bs.roas)}</span>
            ${bs.still_broad.length ? `<span class="pill pill-danger">Còn Mở rộng: ${esc(bs.still_broad.join(", "))} -> Đổi Chính xác 900–950đ</span>` : `<span class="pill pill-success">Đã chuẩn Chính xác</span>`}
          </div>
        </div>
      `;
    }

    if ((c.discovery_rows || []).length > 0) {
      html += `
        <h4 style="margin:12px 0 6px;">🟣 Chi tiết vị trí Khám phá</h4>
        <div class="table-wrap" style="margin-bottom:14px;">
          <table>
            <thead><tr><th>Vị trí</th><th class="num">Lượt xem</th><th class="num">Click</th><th class="num">CTR</th><th class="num">Chi phí</th><th class="num">Đơn</th><th class="num">Doanh số</th><th class="num">ROAS</th><th class="num">CPC</th></tr></thead>
            <tbody>
              ${c.discovery_rows
                .map(
                  (dr) => `<tr>
                    <td><b>${esc(dr.placement)}</b></td>
                    <td class="num">${fmtNum(dr.impressions)}</td>
                    <td class="num">${fmtNum(dr.clicks)}</td>
                    <td class="num">${fmtPct(dr.ctr_pct)}</td>
                    <td class="num">${fmtVnd(dr.cost)}</td>
                    <td class="num">${fmtNum(dr.conversions)}</td>
                    <td class="num">${fmtVnd(dr.revenue)}</td>
                    <td class="num roas-strong ${roasClass(dr.roas, dr.cost)}">${fmtRoas(dr.roas)}</td>
                    <td class="num">${fmtVnd(dr.cpc)}</td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      `;
    }

    const allKws = c.keywords || [];
    const kws = allKws.filter((k) => {
      if (state.kwFilter === "CUT") return ["BỎ", "BỎ / CHUYỂN CX", "BỎ / ÉP SÀN", "ĐỔI CHÍNH XÁC"].includes(k.action);
      if (state.kwFilter === "BID") return ["GIẢM BID", "TĂNG BID"].includes(k.action);
      if (state.kwFilter === "BROAD") return k.is_broad;
      if (state.kwFilter === "EXACT") return !k.is_broad;
      return true;
    });

    html += `
      <div class="toolbar" style="margin-top:8px;">
        <h4 style="margin:0;">🔑 Bảng Từ Khóa (Cột B · Cột C · Top Cột D) — ${kws.length}/${allKws.length} từ</h4>
        <div class="filter-group">
          <button class="filter-pill ${state.kwFilter === "ALL" ? "active" : ""}" data-kwf="ALL">Tất cả</button>
          <button class="filter-pill ${state.kwFilter === "CUT" ? "active" : ""}" data-kwf="CUT">Cần cắt / Đổi CX</button>
          <button class="filter-pill ${state.kwFilter === "BID" ? "active" : ""}" data-kwf="BID">Chỉnh bid</button>
          <button class="filter-pill ${state.kwFilter === "BROAD" ? "active" : ""}" data-kwf="BROAD">Mở rộng</button>
          <button class="filter-pill ${state.kwFilter === "EXACT" ? "active" : ""}" data-kwf="EXACT">Chính xác</button>
        </div>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Từ khóa (Cột B) & Loại (Cột C)</th>
              <th class="num">Click / CTR</th>
              <th class="num">Chi phí</th>
              <th class="num">Đơn / Thu</th>
              <th class="num">ROAS</th>
              <th class="num">CPC</th>
              <th>Hành động & Lệnh tìm kiếm (Cột D)</th>
            </tr>
          </thead>
          <tbody>
            ${kws
              .map(
                (k) => `
              <tr>
                <td>
                  <div style="font-weight:700">${esc(k.keyword)}</div>
                  <span class="pill ${k.is_broad ? "pill-warning" : "pill-emerald"}" style="margin-top:3px;">${k.is_broad ? "Mở rộng" : "Chính xác"}</span>
                  ${k.avg_rank ? `<span class="text-muted" style="font-size:11px;margin-left:4px;">Hạng ${k.avg_rank}</span>` : ""}
                </td>
                <td class="num">${fmtNum(k.clicks)}<br><span class="text-muted">${fmtPct(k.ctr_pct)}</span></td>
                <td class="num"><b>${fmtVnd(k.cost)}</b></td>
                <td class="num">${fmtNum(k.conversions)} đơn<br><span class="text-muted">${fmtVnd(k.revenue)}</span></td>
                <td class="num roas-strong ${roasClass(k.roas, k.cost)}">${fmtRoas(k.roas)}</td>
                <td class="num">${fmtVnd(k.cpc)}</td>
                <td style="max-width:300px;">
                  <span class="pill pill-${esc(k.tone)}">${esc(k.action)}</span>
                  <div style="font-size:12px;color:#374151;margin-top:3px;">${esc(k.note)}</div>
                  ${
                    k.top_converting_queries.length
                      ? `<div style="font-size:11.5px;color:#059669;margin-top:3px;">✓ Cột D ra đơn: ${k.top_converting_queries.map((q) => `<b>${esc(q.query)}</b> (${fmtVnd(q.revenue)})`).join(", ")}</div>`
                      : ""
                  }
                  ${
                    k.top_wasting_queries.length
                      ? `<div style="font-size:11.5px;color:#dc2626;margin-top:2px;">⚠ Cột D đốt 0 đơn: ${k.top_wasting_queries.map((q) => `${esc(q.query)} (${fmtVnd(q.cost)})`).join(", ")}</div>`
                      : ""
                  }
                </td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    `;
  } else if (c.product_id && (c.group_products || []).length === 0) {
    html += `
      <div class="diag-box ${c.roas >= 9 ? "good" : ""}">
        <h4>${c.roas >= 9 ? "✅ Camp ROAS Tự Động (1 SP) đạt KPI ≥ 9.0" : "⚠️ Camp ROAS Tự Động (1 SP) dưới KPI 9.0"}</h4>
        <p style="margin:4px 0 0;font-size:12.5px;">Chiến dịch chạy ROAS tự động cho riêng 1 sản phẩm. Đòn bẩy chính là <b>Target ROAS</b>, <b>Ảnh bìa (Thumb — chuẩn CTR ≥ 3%)</b> và <b>Ảnh SKU / chuyển đổi trang SP (chuẩn CR ≥ 1,5%)</b>.</p>
      </div>
    `;
  } else {
    // Group ROAS detail
    const prods = c.group_products || [];
    html += `
      <div class="diag-box ${c.roas >= 9 ? "good" : ""}">
        <h4>${c.roas >= 9 ? "✅ Camp Nhóm ROAS đạt KPI ≥ 9.0" : "⚠️ Camp Nhóm ROAS dưới KPI 9.0 — Cần lọc mã đốt tiền"}</h4>
        <p style="margin:4px 0 0;font-size:12.5px;">Lưu ý quy tắc shop: <b>Không chạy song song camp riêng và camp nhóm</b>. Các mã gắn nhãn <code>Lịch sử tách camp</code> là doanh số cũ trước ngày tách ra camp riêng.</p>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Sản phẩm trong nhóm</th><th>Tồn kho live</th><th>Đánh giá</th><th class="num">Chi phí</th><th class="num">Doanh số</th><th class="num">Đơn</th><th class="num">ROAS</th><th class="num">CTR / CR</th><th class="num">CPC</th></tr></thead>
          <tbody>
            ${prods
              .map((p) => {
                const badgeMap = {
                  SPLIT_HISTORY: ["pill-info", "Lịch sử tách camp"],
                  BURN_ZERO: ["pill-danger", "Đốt tiền 0 đơn"],
                  LOW_ROAS: ["pill-warning", "ROAS thấp"],
                  WINNER: ["pill-emerald", "Trụ cột nhóm"],
                  OK: ["pill-slate", "Bình thường"],
                };
                const [cls, txt] = badgeMap[p.flag] || ["pill-slate", p.flag];
                return `<tr>
                  <td style="max-width:270px;">
                    <div style="font-weight:600">${esc(p.name)}</div>
                    ${p.sku_hint ? `<span class="pill pill-slate">${esc(p.sku_hint)}</span>` : ""}
                    ${p.flag_note ? `<div class="text-muted" style="font-size:11.5px;margin-top:3px;">${esc(p.flag_note)}</div>` : ""}
                  </td>
                  <td>${p.inventory ? renderStockPill(p.inventory) : `<span class="text-muted">-</span>`}</td>
                  <td><span class="pill ${cls}">${txt}</span></td>
                  <td class="num"><b>${fmtVnd(p.cost)}</b></td>
                  <td class="num">${fmtVnd(p.revenue)}</td>
                  <td class="num">${fmtNum(p.conversions)}</td>
                  <td class="num roas-strong ${roasClass(p.roas, p.cost)}">${fmtRoas(p.roas)}</td>
                  <td class="num">${fmtPct(p.ctr_pct)} / ${fmtPct(p.cr_pct)}</td>
                  <td class="num">${fmtVnd(p.cpc)}</td>
                </tr>`;
              })
              .join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  const body = document.getElementById("drawerBody");
  body.innerHTML = html;
  body.querySelectorAll("[data-kwf]").forEach((b) =>
    b.addEventListener("click", () => {
      state.kwFilter = b.getAttribute("data-kwf");
      renderDrawerContent(c);
    })
  );
  document.getElementById("btnJumpCampHourly")?.addEventListener("click", (e) => {
    const hcid = e.currentTarget.getAttribute("data-hourly-cid");
    if (hcid) {
      state.hourlyEntityId = hcid;
      closeDrawer();
      switchTab("hourly");
      renderHourly();
    }
  });
  document.getElementById("btnSaveCampNote")?.addEventListener("click", async () => {
    const reqBody = {
      camp_id: c.id,
      low_stock: Boolean(document.getElementById("cnLowStock")?.checked),
      disabled_search: Boolean(document.getElementById("cnDisSearch")?.checked),
      disabled_discovery: Boolean(document.getElementById("cnDisDisc")?.checked),
      note: document.getElementById("cnNoteText")?.value || "",
    };
    const res = await fetch("/api/camp/note", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(reqBody),
    });
    if (res.ok) {
      await fetchDashboard(state.tag);
      const refreshed = (state.data.campaigns || []).find((x) => x.id === c.id);
      if (refreshed) renderDrawerContent(refreshed);
      showToast("Đã lưu ghi chú vận hành camp");
    }
  });
}

function renderMiner() {
  const rawAll = state.data.mined_keywords || [];
  const wasteList = state.data.cross_camp_waste || [];
  const wasteDone = state.data.waste_done || {};
  const doneMap = state.data.mined_done || {};
  const basePool = rawAll.filter((m) => state.minerShowPaused || m.camp_status === "Đang diễn ra");
  const campNames = [...new Set(basePool.map((m) => m.sku_hint || m.campaign_name))];

  const filtered = basePool.filter((m) => {
    const label = m.sku_hint || m.campaign_name;
    const isDone = Boolean(doneMap[m.key]);
    if (state.minerCamp !== "ALL" && label !== state.minerCamp) return false;
    if (state.minerPrio === "PENDING") return !isDone;
    if (state.minerPrio === "DONE") return isDone;
    if (state.minerPrio === "ORDER") return !isDone && m.priority === 3;
    if (state.minerPrio === "CART") return !isDone && m.priority === 2;
    if (state.minerPrio === "CTR") return !isDone && m.priority === 1;
    return true;
  });

  const pendingPool = basePool.filter((m) => !doneMap[m.key]);
  const donePool = basePool.filter((m) => Boolean(doneMap[m.key]));
  const wastePending = wasteList.filter((w) => !wasteDone[w.key]);
  const wasteDoneItems = wasteList.filter((w) => Boolean(wasteDone[w.key]));
  const wasteFiltered = wasteList.filter((w) => {
    const isDone = Boolean(wasteDone[w.key]);
    if (state.wasteFilter === "PENDING") return !isDone;
    if (state.wasteFilter === "DONE") return isDone;
    return true;
  });
  const totalWasteCost = wastePending.reduce((acc, x) => acc + Number(x.total_cost || 0), 0);

  const panel = document.getElementById("panel-miner");
  if (state.minerView === "WASTE") {
    panel.innerHTML = `
      <div class="card">
        <div class="card-head">
          <div>
            <h3 class="card-title">🔥 Từ Khóa Đốt Tiền Xuyên Camp (Cột D · 0 Đơn · Còn ${fmtVnd(totalWasteCost)})</h3>
            <p class="card-desc">Gom các lệnh tìm kiếm (Cột D) khách thực sự search đang đốt tiền <b>0 đơn</b> trên các camp thủ công đang chạy (đã bỏ qua từ <code>generos</code> &amp; camp đã tắt Tìm kiếm). Do Shopee không có phủ định, hãy mở camp để <b>chuyển từ Mở rộng nguồn sang Chính xác hoặc ép bid sàn 720đ</b>, rồi bấm <b>✓ Đã xử lý</b>.</p>
          </div>
          <div class="filter-group">
            <button class="filter-pill" data-mv="MINE">⛏️ Đúc Từ Khóa Mới (${pendingPool.length})</button>
            <button class="filter-pill active" data-mv="WASTE">🔥 Đốt Tiền Xuyên Camp (${wastePending.length})</button>
          </div>
        </div>
        <div class="toolbar">
          <div class="filter-group">
            <button class="filter-pill ${state.wasteFilter === "PENDING" ? "active" : ""}" data-wf="PENDING">Chưa xử lý (${wastePending.length})</button>
            <button class="filter-pill ${state.wasteFilter === "DONE" ? "active" : ""}" data-wf="DONE">✓ Đã xử lý (${wasteDoneItems.length})</button>
            <button class="filter-pill ${state.wasteFilter === "ALL" ? "active" : ""}" data-wf="ALL">Tất cả (${wasteList.length})</button>
          </div>
        </div>
        ${
          wasteFiltered.length === 0
            ? `<div class="text-muted" style="text-align:center;padding:24px;">Không còn cụm Cột D nào trong bộ lọc này 🎉</div>`
            : `<div class="table-wrap">
                 <table>
                   <thead>
                     <tr>
                       <th>Lệnh tìm kiếm đốt tiền (Cột D)</th>
                       <th>Phạm vi</th>
                       <th class="num">Tổng đốt</th>
                       <th class="num">Click / CPC</th>
                       <th>Các camp bị rò tiền &amp; Từ Mở rộng nguồn (Cột B)</th>
                       <th>Hướng xử lý &amp; Thao tác</th>
                     </tr>
                   </thead>
                   <tbody>
                     ${wasteFiltered
                       .map((w) => {
                         const wDoneAt = wasteDone[w.key];
                         return `<tr style="${wDoneAt ? "opacity:0.55;background:#f9fafb;" : w.is_cross_camp ? "background:#fef2f2;" : ""}">
                           <td>
                             <div style="font-weight:800;font-size:13.5px;${wDoneAt ? "text-decoration:line-through;" : ""}">${esc(w.query)}</div>
                             <div class="text-muted" style="font-size:11px;">CTR ${fmtPct(w.ctr_pct)} · 0 đơn${wDoneAt ? ` · ✓ Xong ${esc(wDoneAt)}` : ""}</div>
                           </td>
                           <td><span class="pill ${w.is_cross_camp ? "pill-danger" : "pill-warning"}">${w.is_cross_camp ? `🔥 ${w.camp_count} camp` : "1 camp"}</span></td>
                           <td class="num text-danger"><b>${fmtVnd(w.total_cost)}</b></td>
                           <td class="num">${fmtNum(w.total_clicks)}<br><span class="text-muted">${fmtVnd(w.cpc)}</span></td>
                           <td>
                             ${w.camps
                               .map(
                                 (c) => `<div style="margin-bottom:5px;font-size:12px;">
                                   <b>${esc(c.sku_hint)}</b> (<span class="text-danger">${fmtVnd(c.cost)}</span> · ${fmtNum(c.clicks)} clk)
                                   ${c.shopee_url ? `<a href="${esc(c.shopee_url)}" target="_blank" rel="noopener" style="margin-left:4px;font-weight:700;">Mở camp ↗</a>` : ""}
                                   <div class="text-muted" style="font-size:11px;">Qua Cột B: ${esc((c.keywords || []).join(", "))}</div>
                                 </div>`
                               )
                               .join("")}
                           </td>
                           <td style="max-width:260px;font-size:12px;">
                             <div>${esc(w.tip)}</div>
                             <div style="margin-top:6px;">
                               <button class="btn ${wDoneAt ? "btn-ghost" : "btn-secondary"} btn-sm" data-toggle-waste="${esc(w.key)}" data-next-done="${wDoneAt ? "0" : "1"}">${wDoneAt ? "Hoàn tác" : "✓ Đã xử lý"}</button>
                             </div>
                           </td>
                         </tr>`;
                       })
                       .join("")}
                   </tbody>
                 </table>
               </div>`
        }
      </div>
    `;
    panel.querySelectorAll("[data-mv]").forEach((b) =>
      b.addEventListener("click", () => {
        state.minerView = b.getAttribute("data-mv");
        renderMiner();
      })
    );
    panel.querySelectorAll("[data-wf]").forEach((b) =>
      b.addEventListener("click", () => {
        state.wasteFilter = b.getAttribute("data-wf");
        renderMiner();
      })
    );
    panel.querySelectorAll("[data-toggle-waste]").forEach((b) =>
      b.addEventListener("click", async () => {
        const query_key = b.getAttribute("data-toggle-waste");
        const done = b.getAttribute("data-next-done") === "1";
        const res = await fetch("/api/waste/toggle", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query_key, done }),
        });
        if (res.ok) {
          const out = await res.json();
          state.data.waste_done = out.waste_done;
          renderMiner();
          showToast(done ? "Đã đánh dấu đã xử lý cụm đốt tiền" : "Đã khôi phục cụm đốt tiền");
        }
      })
    );
    return;
  }

  panel.innerHTML = `
    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">⛏️ Bộ Đúc Từ Khóa Chính Xác Mới Từ Cột D (Lệnh Tìm Kiếm)</h3>
          <p class="card-desc">Đã tự động loại bỏ <b>toàn bộ từ khóa đã có trong camp</b> (cả Mở rộng lẫn Chính xác) và bỏ qua từ thương hiệu <code>generos</code>. Đánh dấu <b>✓ Đã thêm</b> từng từ hoặc <b>✓ Đã thêm tất cả</b> cho cả camp.</p>
        </div>
        <div class="filter-group">
          <button class="filter-pill active" data-mv="MINE">⛏️ Đúc Từ Khóa Mới (${pendingPool.length})</button>
          <button class="filter-pill" data-mv="WASTE">🔥 Đốt Tiền Xuyên Camp (${wastePending.length})</button>
        </div>
      </div>
      <div class="toolbar">
        <div class="filter-group">
          <button class="filter-pill ${state.minerPrio === "PENDING" ? "active" : ""}" data-mp="PENDING">Chưa thêm (${pendingPool.length})</button>
          <button class="filter-pill ${state.minerPrio === "ORDER" ? "active" : ""}" data-mp="ORDER">🔥 Đã ra đơn (${pendingPool.filter((m) => m.priority === 3).length})</button>
          <button class="filter-pill ${state.minerPrio === "CART" ? "active" : ""}" data-mp="CART">🛒 Có giỏ hàng (${pendingPool.filter((m) => m.priority === 2).length})</button>
          <button class="filter-pill ${state.minerPrio === "CTR" ? "active" : ""}" data-mp="CTR">✨ Đuôi dài CTR tốt (${pendingPool.filter((m) => m.priority === 1).length})</button>
          <button class="filter-pill ${state.minerPrio === "DONE" ? "active" : ""}" data-mp="DONE">✓ Đã thêm (${donePool.length})</button>
          <button class="filter-pill ${state.minerPrio === "ALL" ? "active" : ""}" data-mp="ALL">Tất cả (${basePool.length})</button>
        </div>
        <div class="filter-group">
          <label style="display:inline-flex;align-items:center;gap:5px;font-size:12px;color:#475569;cursor:pointer;">
            <input type="checkbox" id="chkMinerShowPaused" ${state.minerShowPaused ? "checked" : ""} />
            Hiện cả camp Tạm dừng / 0đ 2+ ngày
          </label>
          <select class="input" id="minerCampSelect">
            <option value="ALL">Mọi chiến dịch thủ công</option>
            ${campNames.map((n) => `<option value="${esc(n)}" ${state.minerCamp === n ? "selected" : ""}>${esc(n)}</option>`).join("")}
          </select>
        </div>
      </div>
      <div>
        ${
          filtered.length === 0
            ? `<div class="text-muted" style="text-align:center;padding:20px;">Không còn từ khóa mới nào trong bộ lọc này 🎉</div>`
            : (() => {
                // Group by campaign with STABLE order based on basePool so ticking 1 keyword doesn't jump the camp down
                const allGroups = new Map();
                for (const m of basePool) {
                  if (!allGroups.has(m.campaign_name)) {
                    allGroups.set(m.campaign_name, {
                      campaign_name: m.campaign_name,
                      sku_hint: m.sku_hint,
                      camp_status: m.camp_status,
                      shopee_url: m.shopee_url,
                      baseMaxPrio: m.priority,
                      baseCount: 0,
                      items: [],
                    });
                  }
                  const g = allGroups.get(m.campaign_name);
                  g.baseMaxPrio = Math.max(g.baseMaxPrio, m.priority);
                  g.baseCount += 1;
                }
                for (const m of filtered) {
                  allGroups.get(m.campaign_name)?.items.push(m);
                }
                const groups = [...allGroups.values()].filter((g) => g.items.length > 0);
                groups.sort((a, b) => {
                  if (b.baseMaxPrio !== a.baseMaxPrio) return b.baseMaxPrio - a.baseMaxPrio;
                  if (b.baseCount !== a.baseCount) return b.baseCount - a.baseCount;
                  return a.campaign_name.localeCompare(b.campaign_name);
                });
                return groups
                  .map(
                    (g) => `
                  <div class="card" style="background:#fcfcfd;border-color:#dbe2ea;margin-bottom:12px;">
                    <div class="card-head" style="margin-bottom:8px;">
                      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                        ${g.sku_hint ? `<span class="pill pill-info">${esc(g.sku_hint)}</span>` : ""}
                        <h4 style="margin:0;font-size:14px;">${esc(g.campaign_name.length > 72 ? g.campaign_name.slice(0, 72) + "…" : g.campaign_name)}</h4>
                        <span class="pill pill-slate">${g.items.length} từ</span>
                        ${g.camp_status !== "Đang diễn ra" ? `<span class="pill pill-slate">Tạm dừng</span>` : ""}
                      </div>
                      <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
                        ${g.items.some((x) => !doneMap[x.key]) ? `<button class="btn btn-secondary btn-sm" data-done-camp-kws="${esc(g.campaign_name)}">✓ Đã thêm tất cả (${g.items.filter((x) => !doneMap[x.key]).length})</button>` : ""}
                        ${g.shopee_url ? `<a class="btn btn-primary btn-sm" href="${esc(g.shopee_url)}" target="_blank" rel="noopener">Mở camp Shopee ↗</a>` : ""}
                      </div>
                    </div>
                    <div class="table-wrap">
                      <table>
                        <thead>
                          <tr>
                            <th>Lệnh tìm kiếm gợi ý (Từ khóa mới)</th>
                            <th>Lý do đúc</th>
                            <th class="num">Click / CTR</th>
                            <th class="num">Đơn / Thu</th>
                            <th class="num">Bid gợi ý</th>
                            <th>Thao tác</th>
                          </tr>
                        </thead>
                        <tbody>
                          ${g.items
                            .map((m) => {
                              const doneAt = doneMap[m.key];
                              return `
                            <tr style="${doneAt ? "opacity:0.55;background:#f9fafb;" : ""}">
                              <td>
                                <div style="font-weight:700;font-size:13.5px;${doneAt ? "text-decoration:line-through;" : ""}">${esc(m.query)}</div>
                                <div class="text-muted" style="font-size:11px;">Đi qua: ${esc(m.sources.join(", "))}${doneAt ? ` · ✓ Đã thêm lúc ${esc(doneAt)}` : ""}</div>
                              </td>
                              <td><span class="pill ${m.priority === 3 ? "pill-emerald" : m.priority === 2 ? "pill-info" : "pill-warning"}">${esc(m.reason)}</span></td>
                              <td class="num">${fmtNum(m.clicks)} · ${fmtPct(m.ctr_pct)}</td>
                              <td class="num">${fmtNum(m.conversions)} đơn<br><span class="text-muted">${fmtVnd(m.revenue)}</span></td>
                              <td class="num"><b>${fmtVnd(m.suggested_bid)}</b></td>
                              <td style="white-space:nowrap;">
                                <button class="btn btn-secondary btn-sm" data-copy-kw="${esc(m.query)}">Copy từ</button>
                                <button class="btn ${doneAt ? "btn-ghost" : "btn-secondary"} btn-sm" data-toggle-mined="${esc(m.key)}" data-next-done="${doneAt ? "0" : "1"}">${doneAt ? "Hoàn tác" : "✓ Đã thêm"}</button>
                              </td>
                            </tr>`;
                            })
                            .join("")}
                        </tbody>
                      </table>
                    </div>
                  </div>`
                  )
                  .join("");
              })()
        }
      </div>
    </div>
  `;

  panel.querySelectorAll("[data-mv]").forEach((b) =>
    b.addEventListener("click", () => {
      state.minerView = b.getAttribute("data-mv");
      renderMiner();
    })
  );
  panel.querySelectorAll("[data-mp]").forEach((b) =>
    b.addEventListener("click", () => {
      state.minerPrio = b.getAttribute("data-mp");
      renderMiner();
    })
  );
  document.getElementById("chkMinerShowPaused")?.addEventListener("change", (e) => {
    state.minerShowPaused = e.target.checked;
    state.minerCamp = "ALL";
    renderMiner();
  });
  document.getElementById("minerCampSelect")?.addEventListener("change", (e) => {
    state.minerCamp = e.target.value;
    renderMiner();
  });
  panel.querySelectorAll("[data-copy-kw]").forEach((b) =>
    b.addEventListener("click", () => copyText(b.getAttribute("data-copy-kw"), "Đã copy từ khóa"))
  );
  panel.querySelectorAll("[data-done-camp-kws]").forEach((b) =>
    b.addEventListener("click", async () => {
      const cname = b.getAttribute("data-done-camp-kws");
      const keys = filtered.filter((m) => m.campaign_name === cname && !doneMap[m.key]).map((m) => m.key);
      if (!keys.length) return;
      const res = await fetch("/api/miner/toggle-batch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ keys, done: true }),
      });
      const out = await res.json();
      state.data.mined_done = out.mined_done;
      renderKpiStrip();
      renderMiner();
      showToast(`Đã đánh dấu xong ${keys.length} từ của camp`);
    })
  );
  panel.querySelectorAll("[data-toggle-mined]").forEach((b) =>
    b.addEventListener("click", async () => {
      const key = b.getAttribute("data-toggle-mined");
      const done = b.getAttribute("data-next-done") === "1";
      const res = await fetch("/api/miner/toggle", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key, done }),
      });
      const out = await res.json();
      state.data.mined_done = out.mined_done;
      renderKpiStrip();
      renderMiner();
      showToast(done ? "Đã đánh dấu đã thêm từ khóa" : "Đã khôi phục về danh sách Chưa thêm");
    })
  );
  document.getElementById("btnCopyAllMined")?.addEventListener("click", () => {
    const uniq = [...new Set(filtered.map((m) => m.query))];
    copyText(uniq.join("\n"), `Đã copy ${uniq.length} từ khóa đúc được`);
  });
}

function renderShopPlus() {
  const sp = state.data.shop_plus || { active_campaigns: [], alerts: [] };
  const panel = document.getElementById("panel-shop_plus");
  panel.innerHTML = `
    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">🏪 Kiểm Soát Dịch Vụ Hiển Thị Shop+ (Chế Độ Chỉ Đọc)</h3>
          <p class="card-desc">Ảnh chụp live gần nhất: <b>${esc(sp.scanned_at || "Chưa quét")}</b> · ${sp.active_campaigns.length} camp đang chạy · Giá sàn Shop+: <b>1.500đ/click</b> · Cảnh báo CPC > 2.200đ.</p>
        </div>
        <button class="btn btn-primary btn-sm" id="btnShopPlusInside">⚡ Quét Live Shop+ Ngay</button>
      </div>
      ${
        sp.active_campaigns.length === 0
          ? `<div class="text-muted" style="padding:20px;text-align:center;">Chưa có dữ liệu Shop+. Bấm "Quét Live Shop+ Ngay" để đọc từ Shopee.</div>`
          : sp.active_campaigns
              .map(
                (c) => `
            <div class="card" style="background:#fcfcfd;border-color:#dbe2ea;">
              <div class="card-head">
                <div>
                  <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                    <h4 style="margin:0;font-size:15px;">${esc(c.name)}</h4>
                    <span class="pill pill-success">${esc(c.status)}</span>
                    <span class="pill pill-slate">ID ${esc(c.campaign_id)}</span>
                    <span class="pill pill-info">Ngân sách ${fmtVnd(c.budget_daily)}/ngày</span>
                    <span class="pill pill-slate">${c.broad_count} Mở rộng · ${c.exact_count} Chính xác</span>
                  </div>
                  <div class="text-muted" style="font-size:12px;margin-top:4px;">Tiêu đề hiển thị: <b>${esc(c.headline || "(Mặc định)")}</b> · Giá thầu cạnh tranh: ${esc(c.competitive_bid)}</div>
                </div>
                <a class="btn btn-secondary btn-sm" href="${esc(c.url)}" target="_blank" rel="noopener">Mở trên Shopee ↗</a>
              </div>

              <div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(125px,1fr));margin-bottom:10px;">
                <div class="kpi-card"><div class="kpi-label">Lượt xem</div><div class="kpi-val" style="font-size:17px">${fmtNum(c.impressions)}</div></div>
                <div class="kpi-card"><div class="kpi-label">Click / CTR</div><div class="kpi-val" style="font-size:17px">${fmtNum(c.clicks)} <span style="font-size:12px;color:#6b7280">(${fmtPct(c.ctr_pct)})</span></div></div>
                <div class="kpi-card"><div class="kpi-label">Chi phí hôm nay</div><div class="kpi-val" style="font-size:17px">${fmtVnd(c.cost)}</div></div>
                <div class="kpi-card"><div class="kpi-label">CPC Thực Tế</div><div class="kpi-val ${c.cpc > 2200 ? "text-danger" : ""}" style="font-size:17px">${c.clicks ? fmtVnd(c.cpc) : "-"}</div></div>
                <div class="kpi-card"><div class="kpi-label">Đơn / Doanh số</div><div class="kpi-val" style="font-size:17px">${fmtNum(c.orders)} · ${fmtVnd(c.revenue)}</div></div>
              </div>

              ${(c.alerts || [])
                .map(
                  (al) => `
                <div class="alert-item alert-${esc(al.severity)}">
                  <div><b>${esc(al.message)}</b></div>
                  <div style="margin-top:2px;">👉 ${esc(al.action)}</div>
                </div>`
                )
                .join("")}

              <details style="margin-top:8px;">
                <summary style="cursor:pointer;font-weight:700;color:#2563eb;font-size:12.5px;">Xem toàn bộ ${(c.keywords || []).length} từ khóa đang cài trong '${esc(c.name)}'</summary>
                <div class="table-wrap" style="margin-top:8px;">
                  <table>
                    <thead><tr><th>Từ khóa</th><th>Loại khớp</th><th class="num">Giá thầu</th><th class="num">Gợi ý Shopee</th><th class="num">Chi phí hôm nay</th><th class="num">ROAS</th></tr></thead>
                    <tbody>
                      ${(c.keywords || [])
                        .map((k) => {
                          const warn =
                            k.keyword.toLowerCase().includes("short") ||
                            k.keyword.toLowerCase().includes("đùi") ||
                            k.keyword.toLowerCase().includes("generos");
                          return `<tr style="${warn ? "background:#fef2f2;" : ""}">
                            <td><b>${esc(k.keyword)}</b> ${warn ? `<span class="pill pill-danger">Cần rà/xóa</span>` : ""}</td>
                            <td><span class="pill ${k.match_type.includes("mở rộng") ? "pill-warning" : "pill-emerald"}">${esc(k.match_type)}</span></td>
                            <td class="num">${fmtVnd(k.bid)}</td>
                            <td class="num ${k.suggested_bid > k.bid + 250 ? "text-warning" : "text-muted"}">${fmtVnd(k.suggested_bid)}</td>
                            <td class="num"><b>${k.cost ? fmtVnd(k.cost) : "-"}</b></td>
                            <td class="num">${k.cost ? fmtRoas(k.roas) : "-"}</td>
                          </tr>`;
                        })
                        .join("")}
                    </tbody>
                  </table>
                </div>
              </details>
            </div>`
              )
              .join("")
      }
    </div>
  `;
  document.getElementById("btnShopPlusInside")?.addEventListener("click", triggerShopPlusRefresh);
}

function renderPtbh() {
  const ptbh = state.data.ptbh || {};
  const tc = ptbh.traffic_channels || {};
  const sum = ptbh.summary || {};
  const prods = ptbh.products || [];
  const hourly = ptbh.hourly || [];
  const totalTc = Math.max(1, tc.total_revenue || 1);

  const panel = document.getElementById("panel-ptbh");
  panel.innerHTML = `
    <div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(220px,1fr));">
      ${[
        ["Đơn Hàng Đã Đặt", sum.placed],
        ["Đơn Đã Xác Nhận", sum.confirmed],
        ["Đơn Đã Thanh Toán", sum.paid],
      ]
        .map(
          ([lbl, obj]) => `
        <div class="kpi-card">
          <div class="kpi-label">${lbl}</div>
          <div class="kpi-val">${fmtVnd(obj?.revenue)}</div>
          <div class="kpi-sub"><span>${fmtNum(obj?.orders)} đơn · AOV ${fmtVnd(obj?.aov)}</span><span>CR ${fmtPct(obj?.cr_pct)}</span></div>
        </div>`
        )
        .join("")}
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">📡 Nguồn Doanh Thu Toàn Gian Hàng (PTBH Xác Nhận)</h3>
          <p class="card-desc">Đối chiếu tỷ trọng đóng góp giữa Thẻ sản phẩm, Quảng cáo Shopee, Live, Video và Affiliate.</p>
        </div>
      </div>
      <div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(175px,1fr));margin-bottom:0;">
        ${[
          ["Thẻ sản phẩm", tc.product_card_revenue],
          ["Quảng cáo Shopee", tc.shopee_ads_attr_revenue],
          ["Affiliate / Liên kết", tc.affiliate_revenue],
          ["Video người bán", tc.video_revenue],
          ["Livestream", tc.live_revenue],
        ]
          .map(
            ([name, val]) => `
          <div class="bucket-card">
            <h4><span>${name}</span><b>${((Number(val || 0) / totalTc) * 100).toFixed(1)}%</b></h4>
            <div style="font-size:16px;font-weight:800;">${fmtVnd(val)}</div>
          </div>`
          )
          .join("")}
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">⏰ Doanh Số &amp; Chuyển Đổi Theo Khung Giờ (PTBH Xác Nhận)</h3>
          <p class="card-desc">Dữ liệu theo từng giờ/ngày từ file PTBH — giúp nhận diện khung giờ vàng ra đơn và tỷ lệ chuyển đổi (CR) thực tế của toàn shop.</p>
        </div>
      </div>
      ${
        hourly.length === 0
          ? `<div class="text-muted" style="padding:14px;text-align:center;">File PTBH hiện tại không có dữ liệu theo khung giờ.</div>`
          : `<div class="table-wrap" style="max-height:360px;overflow-y:auto;">
               <table>
                 <thead>
                   <tr>
                     <th>Thời gian</th>
                     <th class="num">Doanh số XN</th>
                     <th class="num">Đơn hàng</th>
                     <th class="num">Lượt nhấp SP</th>
                     <th class="num">Truy cập</th>
                     <th class="num">CR</th>
                   </tr>
                 </thead>
                 <tbody>
                   ${hourly
                     .slice(0, 48)
                     .map(
                       (h) => `<tr>
                       <td><b>${esc(h.time)}</b></td>
                       <td class="num"><b>${fmtVnd(h.revenue)}</b></td>
                       <td class="num">${fmtNum(h.orders)}</td>
                       <td class="num">${fmtNum(h.clicks)}</td>
                       <td class="num">${fmtNum(h.visitors)}</td>
                       <td class="num">${fmtPct(h.cr_pct)}</td>
                     </tr>`
                     )
                     .join("")}
                 </tbody>
               </table>
             </div>`
      }
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">🏆 Top Sản Phẩm PTBH & Trạng Thái Camp Riêng</h3>
          <p class="card-desc">Phát hiện nhanh sản phẩm đang bán tốt tự nhiên (hoặc trong camp nhóm) để cân nhắc test tách camp riêng khi ổn định.</p>
        </div>
      </div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Sản phẩm (PTBH)</th><th>Tồn kho live</th><th>Trạng thái Ads</th><th class="num">Doanh số XN</th><th class="num">Đơn</th><th class="num">Lượt nhấp</th><th class="num">CTR</th><th class="num">CR</th></tr></thead>
          <tbody>
            ${prods
              .map(
                (p) => `<tr>
                <td style="max-width:320px;">
                  <div style="font-weight:600">${esc(p.product_name)}</div>
                  ${p.sku_hint ? `<span class="pill pill-slate">${esc(p.sku_hint)}</span>` : ""}
                </td>
                <td>${p.inventory ? renderStockPill(p.inventory) : `<span class="text-muted">-</span>`}</td>
                <td>${p.has_separate_camp ? `<span class="pill pill-info">Đã có camp riêng</span>` : `<span class="pill pill-slate">Tự nhiên / Nhóm</span>`}</td>
                <td class="num"><b>${fmtVnd(p.revenue)}</b></td>
                <td class="num">${fmtNum(p.orders)}</td>
                <td class="num">${fmtNum(p.clicks)}</td>
                <td class="num">${fmtPct(p.ctr_pct)}</td>
                <td class="num">${fmtPct(p.cr_pct)}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

function renderChangelog(prefillTarget = "") {
  const logs = state.data.changelog || [];
  const lastBackup = state.data.last_backup_at || "";
  const worsenedCnt = logs.filter((l) => l.impact?.status === "WORSENED").length;
  const improvedCnt = logs.filter((l) => l.impact?.status === "IMPROVED").length;
  const otherCnt = logs.length - worsenedCnt - improvedCnt;
  const filteredLogs = logs.filter((l) => {
    if (state.logFilter === "WORSENED") return l.impact?.status === "WORSENED";
    if (state.logFilter === "IMPROVED") return l.impact?.status === "IMPROVED";
    if (state.logFilter === "OTHER") return !l.impact || !["WORSENED", "IMPROVED"].includes(l.impact.status);
    return true;
  });
  const panel = document.getElementById("panel-changelog");
  panel.innerHTML = `
    <div class="card" style="background:#f8fafc;border-color:#cbd5e1;">
      <div class="card-head" style="margin-bottom:0;">
        <div>
          <h3 class="card-title">☁️ Sao Lưu Toàn Bộ Dữ Liệu &amp; Đồng Bộ Google Drive</h3>
          <p class="card-desc">Đóng gói toàn bộ code + <b>care_state.json</b> (ngân sách 37tr từng ngày, Nhật ký Care, ghi chú lẻ size/tắt kênh, mục đã tick) + tồn kho live để đổi máy sang Mac/Win vẫn giữ nguyên 100% lịch sử.${lastBackup ? ` · Sao lưu Drive gần nhất: <b>${esc(lastBackup)}</b>` : ""}</p>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
          <button class="btn btn-primary btn-sm" id="btnBackupDriveInside">☁️ Đồng bộ Zip + Lịch sử lên Drive</button>
          <a class="btn btn-secondary btn-sm" href="/api/state/export" download>⬇ Xuất lịch sử (.json)</a>
          <label class="btn btn-secondary btn-sm" style="cursor:pointer;margin:0;">
            ⬆ Khôi phục (.json)
            <input type="file" id="inpRestoreState" accept=".json" style="display:none;" />
          </label>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">📝 Nhật Ký Care Ads &amp; Chấm Điểm Trước / Sau</h3>
          <p class="card-desc">Tự động đối chiếu số liệu <b>Trước mốc sửa</b> vs <b>Sau mốc sửa</b> (ROAS · CTR · CR · CPC) từ các file lịch sử để biết ngay lần tối ưu nào thực sự hiệu quả.</p>
        </div>
      </div>
      <form id="changelogForm" class="form-grid" style="margin-bottom:16px;">
        <div class="field">
          <label>Mã SP / Tên Camp</label>
          <input class="input" id="logTarget" required placeholder="VD: 26375, Shop+ quần âu..." value="${esc(prefillTarget)}" />
        </div>
        <div class="field">
          <label>Loại thao tác</label>
          <select class="input" id="logType">
            <option>Đổi ảnh bìa</option>
            <option>Tối ưu ảnh SKU / Chuyển đổi</option>
            <option>Chỉnh giá thầu (Bid)</option>
            <option>Đổi Mở rộng → Chính xác</option>
            <option>Xóa / Thêm từ khóa</option>
            <option>Đổi loại camp</option>
            <option>Tạm dừng / Bật lại</option>
            <option>Tạo camp mới</option>
            <option>Tối ưu Giá / Voucher / Combo</option>
          </select>
        </div>
        <div class="field">
          <label>Nội dung ghi chú</label>
          <input class="input" id="logNote" required placeholder="VD: Hạ bid Mở rộng về 720đ, thêm 3 từ Chính xác từ cột D..." />
        </div>
        <button class="btn btn-primary" type="submit">+ Lưu nhật ký</button>
      </form>

      <div class="toolbar" style="margin-bottom:10px;">
        <div class="filter-group">
          <button class="filter-pill ${state.logFilter === "ALL" ? "active" : ""}" data-lf="ALL">Tất cả (${logs.length})</button>
          <button class="filter-pill ${state.logFilter === "WORSENED" ? "active" : ""}" data-lf="WORSENED">🔴 Quyết định giảm ROAS (${worsenedCnt})</button>
          <button class="filter-pill ${state.logFilter === "IMPROVED" ? "active" : ""}" data-lf="IMPROVED">🟢 Quyết định tăng ROAS (${improvedCnt})</button>
          <button class="filter-pill ${state.logFilter === "OTHER" ? "active" : ""}" data-lf="OTHER">⏳ Chờ đo / Không đổi (${otherCnt})</button>
        </div>
      </div>

      <div>
        ${
          filteredLogs.length === 0
            ? `<div class="text-muted" style="padding:18px;text-align:center;">${logs.length === 0 ? "Chưa có nhật ký nào." : "Không có mục nhật ký nào trong bộ lọc này."}</div>`
            : filteredLogs
                .map((l) => {
                  const imp = l.impact;
                  let impHtml = "";
                  if (imp) {
                    const bf = imp.before;
                    const af = imp.after;
                    impHtml = `
                      <div style="margin-top:7px;padding:7px 10px;border-radius:8px;font-size:12px;background:${imp.tone === "danger" ? "#fef2f2" : imp.tone === "emerald" || imp.tone === "success" ? "#f0fdf4" : "#f8fafc"};border:1px solid ${imp.tone === "danger" ? "#fecaca" : imp.tone === "emerald" || imp.tone === "success" ? "#bbf7d0" : "#e2e8f0"};">
                        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:3px;">
                          <span class="pill pill-${esc(imp.tone)}">${esc(imp.badge)}</span>
                          <span class="text-muted"><b>Trước (${esc(imp.before_label)}):</b> ROAS <b>${fmtRoas(bf.roas)}</b> · CTR ${fmtPct(bf.ctr_pct)} · CR ${fmtPct(bf.cr_pct)} · Chi ${fmtVnd(bf.cost)}</span>
                        </div>
                        ${
                          af
                            ? `<div style="color:#111827;"><b>→ Sau (${esc(imp.after_label)}):</b> ROAS <b class="${roasClass(af.roas, af.cost)}">${fmtRoas(af.roas)}</b> · CTR <b>${fmtPct(af.ctr_pct)}</b> · CR <b>${fmtPct(af.cr_pct)}</b> · CPC ${fmtVnd(af.cpc)} · Chi ${fmtVnd(af.cost)} (${fmtNum(af.conversions)} đơn)</div>`
                            : ""
                        }
                      </div>`;
                  }
                  return `
              <div class="log-row">
                <div style="flex:1;">
                  <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap;">
                    <span class="pill pill-slate">${esc(l.date)}</span>
                    <span class="pill pill-info">${esc(l.change_type)}</span>
                    <b>${esc(l.target)}</b>
                  </div>
                  <div style="margin-top:4px;color:#374151;">${esc(l.note)}</div>
                  ${impHtml}
                </div>
                <button class="btn btn-ghost btn-sm text-danger" data-del-log="${esc(l.id)}">Xóa</button>
              </div>`;
                })
                .join("")
        }
      </div>
    </div>
  `;

  document.getElementById("btnBackupDriveInside")?.addEventListener("click", triggerDriveBackup);
  document.getElementById("inpRestoreState")?.addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const txt = await file.text();
      const parsed = JSON.parse(txt);
      const res = await fetch("/api/state/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(parsed),
      });
      const out = await res.json();
      if (!res.ok) throw new Error(out.detail || "Lỗi khôi phục");
      await fetchDashboard(state.tag);
      showToast(out.message || "Đã khôi phục lịch sử thành công!");
    } catch (err) {
      showToast(`Lỗi khôi phục: ${err.message}`);
    }
    e.target.value = "";
  });

  document.getElementById("changelogForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const target = document.getElementById("logTarget").value.trim();
    const change_type = document.getElementById("logType").value;
    const note = document.getElementById("logNote").value.trim();
    if (!target || !note) return;
    const res = await fetch("/api/changelog", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target, change_type, note }),
    });
    if (res.ok) {
      await fetchDashboard(state.tag);
      showToast("Đã lưu vào Nhật ký Care Ads & tự tính Trước/Sau");
    }
  });

  panel.querySelectorAll("[data-lf]").forEach((b) =>
    b.addEventListener("click", () => {
      state.logFilter = b.getAttribute("data-lf");
      renderChangelog();
    })
  );

  panel.querySelectorAll("[data-del-log]").forEach((b) =>
    b.addEventListener("click", async () => {
      const id = b.getAttribute("data-del-log");
      const res = await fetch(`/api/changelog/${encodeURIComponent(id)}`, { method: "DELETE" });
      if (res.ok) {
        await fetchDashboard(state.tag);
        showToast("Đã xóa dòng nhật ký");
      }
    })
  );
}

function switchTab(tabName) {
  state.activeTab = tabName;
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.getAttribute("data-tab") === tabName));
  document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === `panel-${tabName}`));
}

async function triggerDriveBackup() {
  const btns = [document.getElementById("btnBackupDrive"), document.getElementById("btnBackupDriveInside")].filter(Boolean);
  btns.forEach((b) => {
    b.disabled = true;
    b.textContent = "⏳ Đang đóng gói & lưu Drive...";
  });
  try {
    const res = await fetch("/api/backup/drive", { method: "POST" });
    const out = await res.json();
    if (!res.ok) throw new Error(out.detail || out.message || "Lỗi sao lưu Drive");
    await fetchDashboard(state.tag);
    showToast(out.message || "Đã đồng bộ lên Google Drive!");
  } catch (err) {
    showToast(`Lỗi sao lưu: ${err.message}`);
  } finally {
    const topBtn = document.getElementById("btnBackupDrive");
    if (topBtn) {
      topBtn.disabled = false;
      topBtn.textContent = "☁️ Lưu Drive";
    }
    const inBtn = document.getElementById("btnBackupDriveInside");
    if (inBtn) {
      inBtn.disabled = false;
      inBtn.textContent = "☁️ Đồng bộ Zip + Lịch sử lên Drive";
    }
  }
}

async function triggerInventoryRefresh() {
  const btn = document.getElementById("btnRefreshInventory");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "⏳ Đang tải tồn kho...";
  }
  try {
    const res = await fetch("/api/inventory/refresh", { method: "POST" });
    const out = await res.json();
    if (!res.ok) throw new Error(out.detail || "Lỗi tải tồn kho");
    await fetchDashboard(state.tag);
    showToast(`Đã cập nhật tồn kho (${out.file}) lúc ${out.updated_at}`);
  } catch (err) {
    showToast(`Lỗi tải tồn kho: ${err.message}`);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "📦 Tải Tồn Kho";
    }
  }
}

async function triggerShopPlusRefresh() {
  const btns = [document.getElementById("btnRefreshShopPlus"), document.getElementById("btnShopPlusInside")].filter(Boolean);
  btns.forEach((b) => {
    b.disabled = true;
    b.textContent = "⏳ Đang quét Shop+...";
  });
  try {
    const res = await fetch("/api/shop-plus/refresh", { method: "POST" });
    const out = await res.json();
    if (!res.ok) throw new Error(out.detail || "Lỗi quét Shop+");
    await fetchDashboard(state.tag);
    switchTab("shop_plus");
    showToast(`Đã cập nhật ${out.active_count} camp Shop+ lúc ${out.scanned_at}`);
  } catch (err) {
    showToast(`Lỗi: ${err.message}`);
  } finally {
    const topBtn = document.getElementById("btnRefreshShopPlus");
    if (topBtn) {
      topBtn.disabled = false;
      topBtn.textContent = "⚡ Quét Shop+";
    }
  }
}

let syncPollTimer = null;

function renderSyncBanner(st) {
  const banner = document.getElementById("syncBanner");
  const syncBtn = document.getElementById("btnSyncFull");
  if (!st || !st.running) {
    banner.classList.add("hidden");
    if (syncBtn) {
      syncBtn.disabled = false;
      syncBtn.textContent = "⬇ Tải Báo Cáo Hôm Nay";
    }
    return;
  }
  banner.classList.remove("hidden");
  if (syncBtn) {
    syncBtn.disabled = true;
    syncBtn.textContent = "⏳ Đang tải từ Shopee...";
  }
  const pct = Math.min(100, Math.round((Number(st.step || 0) / Math.max(1, Number(st.total || 1))) * 100));
  document.getElementById("syncBannerMsg").textContent = `⏳ ${st.message || "Đang tải báo cáo Shopee..."}`;
  document.getElementById("syncBannerPct").textContent = `${st.step}/${st.total} (${pct}%)`;
  document.getElementById("syncBannerBar").style.width = `${pct}%`;
}

async function pollSyncStatus(notifyOnFinish = false) {
  try {
    const res = await fetch("/api/sync/status");
    const st = await res.json();
    renderSyncBanner(st);
    if (st.running) {
      clearTimeout(syncPollTimer);
      syncPollTimer = setTimeout(() => pollSyncStatus(true), 1600);
    } else if (notifyOnFinish) {
      if (st.error) {
        showToast(`Lỗi tải báo cáo: ${st.error}`);
      } else if (st.result) {
        await fetchDashboard(st.result.tag || null);
        showToast(`Xong! Đã tải ${st.result.downloaded.length} file ngày ${st.result.tag.slice(0,2)}/${st.result.tag.slice(2)} + Shop+.`);
      }
    }
  } catch {
    // ignore transient poll error
  }
}

async function triggerFullSync() {
  const btn = document.getElementById("btnSyncFull");
  btn.disabled = true;
  btn.textContent = "⏳ Đang khởi động...";
  try {
    const res = await fetch("/api/sync/full", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ only_missing: false, include_shop_plus: true }),
    });
    const out = await res.json();
    renderSyncBanner(out.status);
    showToast(out.ok ? "Đã bắt đầu tải PTBH + Tổng quan + các camp + Shop+ từ Shopee" : out.message);
    pollSyncStatus(true);
  } catch (err) {
    btn.disabled = false;
    btn.textContent = "⬇ Tải Báo Cáo Hôm Nay";
    showToast(`Lỗi: ${err.message}`);
  }
}

async function triggerCskhRefresh() {
  const btn = document.getElementById("btnCskhRefresh");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "⏳ Đang quét đơn hàng thực tế (~15s)...";
  }
  try {
    const res = await fetch("/api/cskh/refresh", { method: "POST" });
    const out = await res.json();
    if (!res.ok) throw new Error(out.detail || "Lỗi quét đơn hàng");
    await fetchDashboard(state.tag);
    switchTab("cskh");
    showToast(`Đã quét ${out.total} đơn lúc ${out.scanned_at} (Chờ lấy: ${out.counts.toship}, Chưa hoàn tất: ${out.counts.cancelled})`);
  } catch (err) {
    showToast(`Lỗi: ${err.message}`);
  } finally {
    const b2 = document.getElementById("btnCskhRefresh");
    if (b2) {
      b2.disabled = false;
      b2.textContent = "⚡ Quét Đơn Real-Time (~15s)";
    }
  }
}

function renderAbandonedCartCard(ac) {
  if (!ac) return "";
  const tpls = ac.templates || [];
  const activeTpl = tpls.find((t) => t.id === state.cartTplId) || tpls[0] || { id: "", text: "" };
  const charLen = (activeTpl.text || "").length;
  const over = charLen > 250;
  return `
    <div class="card" style="border-color:#fed7aa;background:#fffbf5;">
      <div class="card-head">
        <div>
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <h3 class="card-title">🛒 Nhắn Tin Khách Bỏ Giỏ Hàng (Tin Nhắn Quảng Bá Shopee)</h3>
            ${ac.buyer_count !== null && ac.buyer_count !== undefined ? `<span class="pill pill-danger">Đang bỏ giỏ: ${ac.buyer_count} khách (14 ngày)</span>` : `<span class="pill pill-slate">Bấm Quét để lấy số khách bỏ giỏ</span>`}
            ${ac.quota_remaining ? `<span class="pill pill-emerald">Lượt gửi còn lại: ${esc(ac.quota_remaining)}</span>` : ""}
            ${ac.last_sent_at ? `<span class="pill pill-slate">Lần gửi gần nhất: ${esc(ac.last_sent_at)}</span>` : ""}
          </div>
          <p class="card-desc">
            Shopee ẩn tên từng khách chỉ mới bỏ giỏ nên kênh hợp lệ 100% là <b>Tin Nhắn Quảng Bá → Khách hàng đã thêm vào giỏ hàng</b> (khung giờ <b>09:00 – 21:00</b>, giới hạn <b>250 ký tự</b>, Shopee tự gắn đúng sản phẩm khách bỏ giỏ + Voucher tốt nhất).
          </p>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <a class="btn btn-primary btn-sm" href="${esc(ac.create_url || "https://banhang.shopee.vn/portal/crm/broadcast/create/shopping-cart")}" target="_blank" rel="noopener">Mở trang Gửi Tin Bỏ Giỏ Shopee ↗</a>
          <a class="btn btn-secondary btn-sm" href="${esc(ac.broadcast_url || "https://banhang.shopee.vn/portal/crm/broadcast")}" target="_blank" rel="noopener">Quản lý Quảng Bá ↗</a>
        </div>
      </div>

      <div class="filter-group" style="margin-bottom:8px;">
        ${tpls
          .map(
            (t) =>
              `<button class="filter-pill ${t.id === activeTpl.id ? "active" : ""}" data-cart-tpl="${esc(t.id)}">${esc(t.label)}</button>`
          )
          .join("")}
      </div>

      <textarea class="cskh-msg" id="cartBroadcastTextarea" spellcheck="false" style="min-height:82px;">${esc(activeTpl.text)}</textarea>

      <div class="cskh-foot">
        <span id="cartCharCounter" style="font-size:12px;font-weight:700;color:${over ? "#dc2626" : "#059669"};">
          ${charLen} / 250 ký tự ${over ? "(Vượt giới hạn Shopee!)" : "✓ Đạt chuẩn Shopee & Generos"}
        </span>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="btn btn-secondary btn-sm" id="btnLogCartSent">+ Ghi nhật ký đã gửi</button>
          <button class="btn btn-primary btn-sm" id="btnCopyCartMsg">📋 Copy tin nhắn bỏ giỏ</button>
        </div>
      </div>
    </div>
  `;
}

function renderCskh() {
  const cskh = state.data.cskh || { orders: [], counts: {} };
  const doneMap = state.data.cskh_done || {};
  const all = cskh.orders || [];
  const isOrderDone = (o) => Boolean(o.is_done || doneMap[o.order_sn]);
  const filtered = all.filter((o) => {
    const done = isOrderDone(o);
    if (state.cskhFilter === "PENDING") return !done;
    if (state.cskhFilter === "DONE") return done;
    if (state.cskhFilter === "RETAIN") return !done && o.action_lane === "retain";
    if (state.cskhFilter === "THANK_YOU") return !done && o.action_lane === "thank_you";
    if (state.cskhFilter === "RETURNING") return Boolean(o.is_returning_customer);
    if (state.cskhFilter === "UNPAID") return o.group === "unpaid";
    if (state.cskhFilter === "TOSHIP_RISK") return o.group === "toship" && o.is_risk_size;
    if (state.cskhFilter === "TOSHIP") return o.group === "toship";
    if (state.cskhFilter === "CANCELLED") return o.group === "cancelled";
    return true;
  });

  const pendingAll = all.filter((o) => !isOrderDone(o));
  const pendingRetain = pendingAll.filter((o) => o.action_lane === "retain");
  const pendingThankYou = pendingAll.filter((o) => o.action_lane === "thank_you");
  const dedupRemoved = Number(cskh.dedup_removed_count || 0);
  const queueUrl = `${window.location.origin}/api/cskh/queue?only_pending=true`;

  const panel = document.getElementById("panel-cskh");
  panel.innerHTML = `
    ${renderAbandonedCartCard(cskh.abandoned_cart)}
    <div class="card" style="background:#f8fafc;border-color:#cbd5e1;padding:11px 14px;">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
        <div>
          <div style="font-weight:800;font-size:13px;">🤖 Kết Nối Project Chat Tự Động (Khử Trùng 1 Khách = Tối Đa 1 Tin/Ngày)</div>
          <div style="font-size:12px;color:#475569;margin-top:2px;">
            API hàng chờ sạch (chỉ gồm khách chưa nhắn hôm nay): <code>GET ${esc(queueUrl)}</code> · Báo đã gửi: <code>POST /api/cskh/queue/mark-sent</code>
            ${dedupRemoved > 0 ? ` · <span class="pill pill-emerald">✓ Đã tự gộp ${dedupRemoved} đơn trùng tài khoản</span>` : ""}
          </div>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <button class="btn btn-secondary btn-sm" id="btnCopyQueueUrl">🔗 Copy API URL</button>
          <button class="btn btn-secondary btn-sm" id="btnCopyQueueJson">📋 Copy JSON hàng chờ (${pendingAll.length})</button>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">💬 CSKH &amp; Giữ Đơn Real-Time (Chuẩn Generos · 1 Khách/Ngày)</h3>
          <p class="card-desc">
            Quét gần nhất: <b>${esc(cskh.scanned_at || "Chưa quét")}</b> ·
            <b>${all.length} tài khoản duy nhất</b>${dedupRemoved > 0 ? ` (từ ${cskh.raw_order_count} đơn gốc — đã gộp ${dedupRemoved} đơn trùng/đặt lại)` : ""} ·
            Chuẩn: <code>Generos xin chào ạ</code> · Gọi <b>anh</b> (không tên khách, không mã đơn, không dùng từ "hủy").
          </p>
        </div>
        <button class="btn btn-primary btn-sm" id="btnCskhRefresh">⚡ Quét Đơn &amp; Bỏ Giỏ Real-Time (~20s)</button>
      </div>

      <div class="toolbar">
        <div class="filter-group">
          <button class="filter-pill ${state.cskhFilter === "PENDING" ? "active" : ""}" data-cskhf="PENDING">Chưa nhắn (${pendingAll.length})</button>
          <button class="filter-pill ${state.cskhFilter === "RETAIN" ? "active" : ""}" data-cskhf="RETAIN">🔔 Giữ đơn: Chưa TT / Mới hủy (${pendingRetain.length})</button>
          <button class="filter-pill ${state.cskhFilter === "THANK_YOU" ? "active" : ""}" data-cskhf="THANK_YOU">🙏 Cảm ơn: Chờ lấy (${pendingThankYou.length})</button>
          <button class="filter-pill ${state.cskhFilter === "RETURNING" ? "active" : ""}" data-cskhf="RETURNING">⭐ Khách quen (${all.filter((o) => o.is_returning_customer).length})</button>
          <button class="filter-pill ${state.cskhFilter === "TOSHIP_RISK" ? "active" : ""}" data-cskhf="TOSHIP_RISK">Chờ lấy · Lệch size (${all.filter((o) => o.group === "toship" && o.is_risk_size).length})</button>
          <button class="filter-pill ${state.cskhFilter === "CANCELLED" ? "active" : ""}" data-cskhf="CANCELLED">Tất cả Chưa hoàn tất (${all.filter((o) => o.group === "cancelled").length})</button>
          <button class="filter-pill ${state.cskhFilter === "DONE" ? "active" : ""}" data-cskhf="DONE">✓ Đã nhắn (${all.filter((o) => isOrderDone(o)).length})</button>
          <button class="filter-pill ${state.cskhFilter === "ALL" ? "active" : ""}" data-cskhf="ALL">Tất cả (${all.length})</button>
        </div>
      </div>

      <div>
        ${
          filtered.length === 0
            ? `<div class="text-muted" style="padding:22px;text-align:center;">Không có tài khoản nào trong bộ lọc này. Bấm <b>⚡ Quét Đơn &amp; Bỏ Giỏ Real-Time</b> để cập nhật đơn mới nhất từ Shopee.</div>`
            : filtered
                .map((o) => {
                  const doneAt = o.done_at || doneMap[o.order_sn] || "";
                  const itemsHtml = (o.items || [])
                    .map(
                      (it) =>
                        `<div style="font-size:12.5px;margin-top:2px;">• <b>${esc(it.product_name || "Sản phẩm")}</b> ${it.variation ? `<span class="pill pill-slate">${esc(it.variation.replace(/^Variation\s*:\s*/i, ""))}</span>` : ""} ${it.qty > 1 ? `<b>x${it.qty}</b>` : ""}</div>`
                    )
                    .join("");
                  return `
                  <div class="cskh-card ${doneAt ? "done" : ""}" data-cskh-card="${esc(o.order_sn)}">
                    <div class="cskh-head">
                      <div>
                        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                          <span class="pill pill-${esc(o.group_tone)}">${esc(o.group_label)}</span>
                          <span class="pill pill-slate" title="Chỉ hiển thị nội bộ để mở đúng đơn, không ghép vào tin nhắn khách">Đơn: ${esc(o.order_sn)}</span>
                          ${o.buyer ? `<span class="text-muted" style="font-size:12px;">Khách: <b>${esc(o.buyer)}</b></span>` : ""}
                          ${o.is_returning_customer ? `<span class="pill pill-emerald" title="Đã từng mua: ${esc((o.past_skus || []).join(", "))}">⭐ Khách quen (${o.past_order_count} đơn cũ)</span>` : ""}
                          ${o.merged_order_count >= 2 ? `<span class="pill pill-info" title="Các mã đơn đã gộp: ${esc((o.merged_order_sns || []).join(", "))}">🔗 Gộp ${o.merged_order_count} đơn cùng tài khoản</span>` : ""}
                          ${o.had_replaced_cancel ? `<span class="pill pill-emerald">✓ Đã đặt lại thành công</span>` : ""}
                          <b style="color:#111827;">${fmtVnd(o.amount)}</b>
                          ${o.date_note ? `<span class="text-muted" style="font-size:11.5px;">· ${esc(o.date_note)}</span>` : ""}
                        </div>
                        <div style="font-size:12px;color:#475569;margin-top:3px;">${esc(o.why)}</div>
                      </div>
                      <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
                        ${(o.size_charts || []).map((sc) => `<span class="pill pill-info" title="Ảnh bảng size tại ${esc(o.size_chart_dir)}\\${esc(sc)}">📐 ${esc(sc)}</span>`).join("")}
                        <a class="btn btn-secondary btn-sm" href="${esc(o.order_url)}" target="_blank" rel="noopener">Mở đơn Shopee ↗</a>
                      </div>
                    </div>

                    <div style="margin-bottom:8px;">${itemsHtml}</div>

                    <textarea class="cskh-msg" spellcheck="false">${esc(o.message)}</textarea>

                    <div class="cskh-foot">
                      <label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer;font-size:12.5px;font-weight:600;">
                        <input type="checkbox" class="cskh-done-cb" data-sn="${esc(o.order_sn)}" ${doneAt ? "checked" : ""} style="width:16px;height:16px;accent-color:#059669;" />
                        ${doneAt ? `✓ Đã nhắn khách này lúc ${esc(doneAt)}` : "Đánh dấu đã nhắn (khóa lặp hôm nay)"}
                      </label>
                      <button class="btn btn-primary btn-sm cskh-copy-btn">📋 Copy tin nhắn</button>
                    </div>
                  </div>`;
                })
                .join("")
        }
      </div>
    </div>
  `;

  document.getElementById("btnCskhRefresh")?.addEventListener("click", triggerCskhRefresh);
  document.getElementById("btnCopyQueueUrl")?.addEventListener("click", () => {
    copyText(queueUrl, "Đã copy URL API hàng chờ CSKH");
  });
  document.getElementById("btnCopyQueueJson")?.addEventListener("click", async () => {
    try {
      const res = await fetch("/api/cskh/queue?only_pending=true");
      const data = await res.json();
      copyText(JSON.stringify(data, null, 2), `Đã copy JSON hàng chờ (${data.total} khách chưa nhắn)`);
    } catch (err) {
      showToast(`Lỗi lấy JSON: ${err.message}`);
    }
  });
  panel.querySelectorAll("[data-cart-tpl]").forEach((b) =>
    b.addEventListener("click", () => {
      state.cartTplId = b.getAttribute("data-cart-tpl");
      renderCskh();
    })
  );
  const cartTa = document.getElementById("cartBroadcastTextarea");
  cartTa?.addEventListener("input", () => {
    const n = cartTa.value.length;
    const el = document.getElementById("cartCharCounter");
    if (el) {
      el.textContent = `${n} / 250 ký tự ${n > 250 ? "(Vượt giới hạn Shopee!)" : "✓ Đạt chuẩn Shopee & Generos"}`;
      el.style.color = n > 250 ? "#dc2626" : "#059669";
    }
  });
  document.getElementById("btnCopyCartMsg")?.addEventListener("click", () => {
    const txt = (document.getElementById("cartBroadcastTextarea")?.value || "").trim();
    if (txt.length > 250) {
      showToast(`Cảnh báo: tin dài ${txt.length}/250 ký tự — hãy rút gọn trước khi dán vào Shopee!`);
      return;
    }
    copyText(txt, "Đã copy tin nhắn bỏ giỏ chuẩn Generos");
  });
  document.getElementById("btnLogCartSent")?.addEventListener("click", async () => {
    const cnt = cskh.abandoned_cart?.buyer_count;
    const note = `Gửi Tin Nhắn Quảng Bá nhắc khách bỏ giỏ${cnt ? ` (${cnt} khách)` : ""} kèm Voucher đề xuất.`;
    const res = await fetch("/api/changelog", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target: "Tin Nhắn Bỏ Giỏ", change_type: "CSKH / Quảng Bá", note }),
    });
    if (res.ok) {
      const out = await res.json();
      state.data.changelog = out.changelog;
      renderKpiStrip();
      renderChangelog();
      showToast("Đã ghi mốc gửi Tin Nhắn Bỏ Giỏ vào Nhật ký Care");
    }
  });
  panel.querySelectorAll("[data-cskhf]").forEach((b) =>
    b.addEventListener("click", () => {
      state.cskhFilter = b.getAttribute("data-cskhf");
      renderCskh();
    })
  );
  panel.querySelectorAll("[data-cskh-card]").forEach((card) => {
    card.querySelector(".cskh-copy-btn")?.addEventListener("click", () => {
      const txt = card.querySelector(".cskh-msg").value.trim();
      copyText(txt, "Đã copy tin nhắn chuẩn Generos");
    });
    card.querySelector(".cskh-done-cb")?.addEventListener("change", async (e) => {
      const sn = e.target.getAttribute("data-sn");
      const orderObj = all.find((x) => x.order_sn === sn) || {};
      const res = await fetch("/api/cskh/toggle", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          order_sn: sn,
          done: e.target.checked,
          buyer: orderObj.buyer || null,
          buyer_day_key: orderObj.buyer_day_key || null,
          merged_order_sns: orderObj.merged_order_sns || [],
        }),
      });
      if (res.ok) {
        await fetchDashboard(state.tag);
        showToast(e.target.checked ? "Đã đánh dấu đã nhắn (khóa lặp khách này hôm nay)" : "Đã bỏ đánh dấu đã nhắn");
      }
    });
  });
}

async function triggerHourlyRefresh(opts = {}) {
  const btn = document.getElementById("btnHourlyScan");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "⏳ Đang quét 7 ngày × 24h (~20s)...";
  }
  try {
    const res = await fetch("/api/hourly/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        days: opts.days || 7,
        top_campaigns: opts.top_campaigns || 10,
        campaign_id: opts.campaign_id || null,
        include_today: Boolean(opts.include_today),
      }),
    });
    const out = await res.json();
    if (!res.ok) throw new Error(out.detail || "Lỗi quét khung giờ");
    await fetchDashboard(state.tag);
    switchTab("hourly");
    showToast(`Xong trong ${out.elapsed_sec}s! Đã quét ${out.entity_count} báo cáo khung giờ (${out.date_range}).`);
  } catch (err) {
    showToast(`Lỗi quét khung giờ: ${err.message}`);
  } finally {
    const b2 = document.getElementById("btnHourlyScan");
    if (b2) {
      b2.disabled = false;
      b2.textContent = "⚡ Quét Khung Giờ 7 Ngày (~20s)";
    }
  }
}

function _heatColor(ratio) {
  if (!ratio || ratio <= 0) return { bg: "#f8fafc", fg: "#94a3b8" };
  if (ratio < 0.18) return { bg: "#fff7ed", fg: "#9a3412" };
  if (ratio < 0.36) return { bg: "#ffedd5", fg: "#9a3412" };
  if (ratio < 0.56) return { bg: "#fed7aa", fg: "#7c2d12" };
  if (ratio < 0.76) return { bg: "#fb923c", fg: "#ffffff" };
  return { bg: "#ea580c", fg: "#ffffff" };
}

function renderHourly() {
  const ha = state.data.hourly_ads || { available: false, entities: [], by_id: {} };
  const panel = document.getElementById("panel-hourly");
  if (!panel) return;

  if (!ha.available || !(ha.entities || []).length) {
    panel.innerHTML = `
      <div class="card" style="text-align:center;padding:32px 20px;">
        <h3 class="card-title" style="font-size:17px;margin-bottom:6px;">⏰ Phân Tích Khung Giờ Vàng (24h × 7 Ngày)</h3>
        <p class="card-desc" style="max-width:640px;margin:0 auto 16px;">
          Đọc trực tiếp API biểu đồ giờ (100% chỉ đọc) của <b>Toàn Shop + Top 10 camp chi tiêu lớn nhất</b> trong 7 ngày gần nhất chỉ trong <b>~20 giây</b>.
          Tự động dựng bảng <b>24 khung giờ (00h–23h)</b>, <b>Heatmap Ngày × Giờ</b>, <b>CPS bỏ Ngày Sale Đỏ</b> và cảnh báo chạm trần ngân sách / độ trễ chuyển đổi.
        </p>
        <button class="btn btn-primary" id="btnHourlyScan">⚡ Quét Khung Giờ 7 Ngày (~20s)</button>
      </div>
    `;
    document.getElementById("btnHourlyScan")?.addEventListener("click", () => triggerHourlyRefresh());
    return;
  }

  const ent = ha.by_id[state.hourlyEntityId] || ha.entities[0];
  state.hourlyEntityId = ent.id;
  const exPeak = Boolean(state.hourlyExcludePeak);
  const rows = exPeak ? ent.hours_no_peak : ent.hours_all;
  const tot = exPeak ? ent.totals_no_peak : ent.totals_all;
  const peakLbls = ha.peak_date_labels || [];
  const hmMetric = state.hourlyHeatMetric || "orders";
  const maxVal = Math.max(1, Number(ent.max_cell?.[hmMetric] || 1));
  const exportUrl = `/api/hourly/export-csv?entity_id=${encodeURIComponent(ent.id)}&exclude_peak=${exPeak ? "true" : "false"}`;

  const fmtHmCell = (cell) => {
    if (hmMetric === "orders") return cell.orders > 0 ? String(cell.orders) : "";
    if (hmMetric === "revenue") return cell.revenue > 0 ? `${Math.round(cell.revenue / 1000)}k` : "";
    if (hmMetric === "cost") return cell.cost > 0 ? `${Math.round(cell.cost / 1000)}k` : "";
    if (hmMetric === "roas") return cell.roas > 0 ? cell.roas.toFixed(0) : "";
    return "";
  };

  panel.innerHTML = `
    <div class="card">
      <div class="card-head">
        <div>
          <h3 class="card-title">⏰ Phân Tích Khung Giờ Chất Lượng (24h · ${esc(ha.date_range)})</h3>
          <p class="card-desc">
            Quét gần nhất: <b>${esc(ha.scanned_at)}</b> (${ha.elapsed_sec}s · 100% chỉ đọc) ·
            Đã nạp <b>Toàn Shop + ${Math.max(0, ha.entities.length - 1)} camp chủ lực</b>.
            ${peakLbls.length ? ` · Ngày Sale Đỏ / Ngày Đôi: <b>${esc(peakLbls.join(", "))}</b>` : ""}
          </p>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
          <button class="btn btn-secondary btn-sm" id="btnHourlyCopy">📋 Copy báo cáo</button>
          <a class="btn btn-secondary btn-sm" href="${esc(exportUrl)}" download>⬇ Tải Excel (.csv)</a>
          <button class="btn btn-primary btn-sm" id="btnHourlyScan">⚡ Quét Khung Giờ 7 Ngày (~20s)</button>
        </div>
      </div>

      <div class="toolbar">
        <div class="filter-group">
          <select class="input" id="hourlyScopeSelect" style="min-width:300px;font-weight:700;">
            ${ha.entities
              .map((e) => {
                const prefix = e.is_shop ? "🏪 " : e.is_group ? "📦 [Nhóm] " : "🎯 ";
                const lbl = e.is_shop ? e.name : `${e.sku_hint} — ${e.name.slice(0, 38)}`;
                return `<option value="${esc(e.id)}" ${e.id === ent.id ? "selected" : ""}>${prefix}${esc(lbl)} (${fmtVnd(e.totals_all.cost)} · ROAS ${fmtRoas(e.totals_all.roas)})</option>`;
              })
              .join("")}
          </select>
          ${ent.url ? `<a class="btn btn-ghost btn-sm" href="${esc(ent.url)}" target="_blank" rel="noopener">Mở trên Shopee ↗</a>` : ""}
        </div>
        <div class="filter-group">
          <button class="filter-pill ${!exPeak ? "active" : ""}" data-hpeak="0">🔥 Toàn bộ ${ha.days_count} ngày</button>
          <button class="filter-pill ${exPeak ? "active" : ""}" data-hpeak="1">🎯 Bỏ Ngày Sale Đỏ (${ent.totals_no_peak.days_included} ngày thường)</button>
        </div>
      </div>

      <div class="kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(190px,1fr));margin-bottom:12px;">
        <div class="kpi-card">
          <div class="kpi-label">Chi Phí Ads (${tot.days_included} ngày)</div>
          <div class="kpi-val" style="font-size:19px;">${fmtVnd(tot.cost)}</div>
          <div class="kpi-sub"><span>TB/ngày: <b>${fmtVnd(tot.cost / Math.max(1, tot.days_included))}</b></span><span>CPM: <b>${fmtVnd(tot.cpm)}</b></span></div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Đơn Hàng &amp; CPS Trung Bình</div>
          <div class="kpi-val" style="font-size:19px;">${fmtNum(tot.orders)} đơn</div>
          <div class="kpi-sub"><span>CPS TB: <b>${tot.orders ? fmtVnd(tot.cps) : "-"}/đơn</b></span><span>CR: <b>${fmtPct(tot.cr_pct)}</b></span></div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Doanh Số &amp; ROAS</div>
          <div class="kpi-val ${roasClass(tot.roas, tot.cost)}" style="font-size:19px;">${fmtRoas(tot.roas)}</div>
          <div class="kpi-sub"><span>Thu: <b>${fmtVnd(tot.revenue)}</b></span><span>ACOS: <b>${fmtPct(tot.acos_pct)}</b></span></div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Lượt Xem · Click · CTR</div>
          <div class="kpi-val" style="font-size:19px;">${fmtPct(tot.ctr_pct)}</div>
          <div class="kpi-sub"><span>${fmtNum(tot.impressions)} xem · ${fmtNum(tot.clicks)} click</span><span>CPC: <b>${fmtVnd(tot.cpc)}</b></span></div>
        </div>
      </div>

      ${
        (ent.insights || []).length > 0
          ? `<div style="display:flex;flex-direction:column;gap:6px;margin-bottom:14px;">
               ${ent.insights
                 .map((ins) => {
                   const cls =
                     ins.tone === "danger"
                       ? "alert-danger"
                       : ins.tone === "warning"
                       ? "alert-warning"
                       : ins.tone === "emerald"
                       ? "alert-info"
                       : "alert-info";
                   const style =
                     ins.tone === "emerald"
                       ? "background:#f0fdf4;border-color:#bbf7d0;color:#14532d;margin-bottom:0;"
                       : "margin-bottom:0;";
                   return `<div class="alert-item ${cls}" style="${style}"><span>${esc(ins.icon)}</span> <b>${esc(ins.title)}:</b> ${esc(ins.text)}</div>`;
                 })
                 .join("")}
             </div>`
          : ""
      }

      <h4 style="margin:6px 0 8px;">📊 Bảng Tổng Hợp Theo Giờ (00h–23h · ${exPeak ? `Đã bỏ Ngày Sale Đỏ` : `Cộng dồn ${ha.days_count} ngày`})</h4>
      <div class="table-wrap" style="margin-bottom:16px;">
        <table>
          <thead>
            <tr>
              <th>Giờ</th>
              <th class="num">Đơn</th>
              <th class="num">% Đơn</th>
              <th class="num">Chi phí</th>
              <th class="num">% Chi phí</th>
              <th class="num">Doanh số</th>
              <th class="num">ROAS</th>
              <th class="num">CPS (VNĐ/đơn)</th>
              ${!exPeak && peakLbls.length ? `<th class="num">CPS bỏ Sale</th>` : ""}
              <th class="num">CPM</th>
              <th class="num">CTR / CR</th>
              <th>Đánh giá</th>
            </tr>
          </thead>
          <tbody>
            ${rows
              .map((h) => {
                const bg =
                  h.rating_code === "CHEAP"
                    ? "background:#f0fdf4;"
                    : h.rating_code === "ZERO_BURN" || h.rating_code === "EXPENSIVE"
                    ? "background:#fef2f2;"
                    : "";
                return `<tr style="${bg}">
                  <td><b>${esc(h.hour_label)}</b></td>
                  <td class="num"><b>${fmtNum(h.orders)}</b></td>
                  <td class="num text-muted">${h.order_share_pct}%</td>
                  <td class="num">${fmtVnd(h.cost)}</td>
                  <td class="num text-muted">${h.cost_share_pct}%</td>
                  <td class="num"><b>${fmtVnd(h.revenue)}</b></td>
                  <td class="num roas-strong ${roasClass(h.roas, h.cost)}">${h.cost > 0 ? fmtRoas(h.roas) : "-"}</td>
                  <td class="num">${h.orders > 0 ? `<b>${fmtVnd(h.cps)}</b>` : `<span class="text-muted">-</span>`}</td>
                  ${!exPeak && peakLbls.length ? `<td class="num text-muted">${h.orders_no_peak > 0 ? fmtVnd(h.cps_no_peak) : "-"}</td>` : ""}
                  <td class="num text-muted">${h.impressions > 0 ? fmtVnd(h.cpm) : "-"}</td>
                  <td class="num">${fmtPct(h.ctr_pct)}<br><span class="text-muted">CR ${fmtPct(h.cr_pct)}</span></td>
                  <td><span class="pill pill-${esc(h.rating_tone)}">${esc(h.rating_badge)}</span></td>
                </tr>`;
              })
              .join("")}
            <tr style="background:#f8fafc;font-weight:800;">
              <td>TỔNG</td>
              <td class="num">${fmtNum(tot.orders)}</td>
              <td class="num">100%</td>
              <td class="num">${fmtVnd(tot.cost)}</td>
              <td class="num">100%</td>
              <td class="num">${fmtVnd(tot.revenue)}</td>
              <td class="num ${roasClass(tot.roas, tot.cost)}">${fmtRoas(tot.roas)}</td>
              <td class="num">${tot.orders ? fmtVnd(tot.cps) : "-"}</td>
              ${!exPeak && peakLbls.length ? `<td class="num">${ent.totals_no_peak.orders ? fmtVnd(ent.totals_no_peak.cps) : "-"}</td>` : ""}
              <td class="num">${fmtVnd(tot.cpm)}</td>
              <td class="num">${fmtPct(tot.ctr_pct)} / ${fmtPct(tot.cr_pct)}</td>
              <td></td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <div class="card-head" style="margin-bottom:8px;">
        <div>
          <h3 class="card-title">🔥 Bản Đồ Nhiệt (Heatmap) Ngày × 24 Khung Giờ</h3>
          <p class="card-desc">Di chuột vào từng ô để xem chi tiết Đơn · Doanh số · Chi phí · ROAS · Click của đúng ngày và giờ đó.</p>
        </div>
        <div class="filter-group">
          <button class="filter-pill ${hmMetric === "orders" ? "active" : ""}" data-hmm="orders">Đơn hàng</button>
          <button class="filter-pill ${hmMetric === "revenue" ? "active" : ""}" data-hmm="revenue">Doanh số</button>
          <button class="filter-pill ${hmMetric === "cost" ? "active" : ""}" data-hmm="cost">Chi phí</button>
          <button class="filter-pill ${hmMetric === "roas" ? "active" : ""}" data-hmm="roas">ROAS</button>
        </div>
      </div>
      <div class="hm-wrap" style="margin-bottom:14px;">
        <table class="hm-table">
          <thead>
            <tr>
              <th style="text-align:left;">Ngày</th>
              ${Array.from({ length: 24 }, (_, h) => `<th>${String(h).padStart(2, "0")}h</th>`).join("")}
            </tr>
          </thead>
          <tbody>
            ${(ent.daily_rows || [])
              .map(
                (dr) => `<tr>
                  <td class="hm-day-lbl">${esc(dr.label)} ${dr.is_peak ? `<span class="pill pill-danger" style="font-size:9.5px;padding:1px 5px;">Sale</span>` : ""}</td>
                  ${(dr.hours || [])
                    .map((cell) => {
                      const val = hmMetric === "roas" ? Math.min(50, cell.roas) : Number(cell[hmMetric] || 0);
                      const ratio = val / maxVal;
                      const c = _heatColor(ratio);
                      const tip = `${dr.label} · ${String(cell.hour).padStart(2, "0")}h: ${cell.orders} đơn | Thu ${fmtVnd(cell.revenue)} | Chi ${fmtVnd(cell.cost)} | ROAS ${fmtRoas(cell.roas)} | ${cell.clicks} click`;
                      return `<td><div class="hm-cell" style="background:${c.bg};color:${c.fg};" title="${esc(tip)}">${fmtHmCell(cell)}</div></td>`;
                    })
                    .join("")}
                </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>

      <h4 style="margin:6px 0 8px;">📅 Tổng Hợp Theo Từng Ngày (${esc(ha.date_range)})</h4>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Ngày</th>
              <th>Loại ngày</th>
              <th class="num">Đơn</th>
              <th class="num">Chi phí</th>
              <th class="num">Doanh số</th>
              <th class="num">ROAS</th>
              <th class="num">CPS</th>
              <th>Giờ nhiều đơn nhất</th>
            </tr>
          </thead>
          <tbody>
            ${(ent.daily_rows || [])
              .map(
                (dr) => `<tr style="${dr.is_peak ? "background:#fff7ed;" : ""}">
                  <td><b>${esc(dr.label)}</b></td>
                  <td><span class="pill ${dr.is_peak ? "pill-danger" : "pill-slate"}">${esc(dr.peak_label)}</span></td>
                  <td class="num"><b>${fmtNum(dr.orders)}</b></td>
                  <td class="num">${fmtVnd(dr.cost)}</td>
                  <td class="num"><b>${fmtVnd(dr.revenue)}</b></td>
                  <td class="num roas-strong ${roasClass(dr.roas, dr.cost)}">${fmtRoas(dr.roas)}</td>
                  <td class="num">${dr.orders ? fmtVnd(dr.cps) : "-"}</td>
                  <td style="font-size:12px;">${esc(dr.top_hours)}</td>
                </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;

  document.getElementById("btnHourlyScan")?.addEventListener("click", () => triggerHourlyRefresh());
  document.getElementById("btnHourlyCopy")?.addEventListener("click", () => {
    copyText(ent.copy_text || "", "Đã copy Báo cáo Khung Giờ 24h");
  });
  document.getElementById("hourlyScopeSelect")?.addEventListener("change", (e) => {
    state.hourlyEntityId = e.target.value;
    renderHourly();
  });
  panel.querySelectorAll("[data-hpeak]").forEach((b) =>
    b.addEventListener("click", () => {
      state.hourlyExcludePeak = b.getAttribute("data-hpeak") === "1";
      renderHourly();
    })
  );
  panel.querySelectorAll("[data-hmm]").forEach((b) =>
    b.addEventListener("click", () => {
      state.hourlyHeatMetric = b.getAttribute("data-hmm");
      renderHourly();
    })
  );
}

function renderAll() {
  renderTagSelector();
  renderKpiStrip();
  renderExecutiveBrief();
  renderChecklist();
  renderBudget();
  renderCampaigns();
  renderHourly();
  renderScaleAndReturns();
  renderCskh();
  renderMiner();
  renderShopPlus();
  renderPtbh();
  renderChangelog();
  if (state.drawerCampId) {
    const camp = (state.data.campaigns || []).find((c) => c.id === state.drawerCampId);
    if (camp) renderDrawerContent(camp);
  }
}

document.querySelectorAll(".tab").forEach((t) =>
  t.addEventListener("click", () => switchTab(t.getAttribute("data-tab")))
);
document.getElementById("tagSelect").addEventListener("change", (e) => fetchDashboard(e.target.value));
document.getElementById("btnReload").addEventListener("click", async () => {
  await fetchDashboard(state.tag);
  showToast("Đã đọc lại file mới nhất từ ổ D");
});
document.getElementById("btnBackupDrive")?.addEventListener("click", triggerDriveBackup);
document.getElementById("btnRefreshInventory")?.addEventListener("click", triggerInventoryRefresh);
document.getElementById("btnUpdateShopeeStock")?.addEventListener("click", async () => {
  const btn = document.getElementById("btnUpdateShopeeStock");
  if (!btn) return;
  const origText = btn.textContent;
  btn.disabled = true;
  btn.textContent = "⏳ Đang xử lý...";
  try {
    const res = await fetch("/api/stock/update-shopee", { method: "POST" });
    const data = await res.json();
    if (!data.ok) {
      alert("Lỗi cập nhật tồn kho: " + (data.message || "Không xác định"));
      return;
    }
    alert(
      `✅ Đã xuất file: ${data.out_file}\n` +
      `• File nội bộ: ${data.tk_file} (${data.internal_barcodes} mã, ${data.clamped_to_zero} mã <=1 về 0)\n` +
      `• File mẫu Shopee: ${data.shopee_file}\n` +
      `• Đã cập nhật: ${data.updated_rows} dòng | Giữ nguyên: ${data.unchanged_same_qty} dòng\n` +
      `• Đường dẫn: ${data.out_path}`
    );
  } catch (err) {
    alert("Lỗi kết nối server: " + err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = origText;
  }
});
document.getElementById("btnRefreshShopPlus").addEventListener("click", triggerShopPlusRefresh);
document.getElementById("btnSyncFull").addEventListener("click", triggerFullSync);
document.getElementById("drawerClose").addEventListener("click", closeDrawer);
document.getElementById("drawerBackdrop").addEventListener("click", closeDrawer);
document.getElementById("drawerQuickLog").addEventListener("click", () => {
  const camp = (state.data.campaigns || []).find((c) => c.id === state.drawerCampId);
  const target = camp ? camp.sku_hint || camp.campaign_name.slice(0, 32) : "";
  closeDrawer();
  switchTab("changelog");
  renderChangelog(target);
  document.getElementById("logNote")?.focus();
});

fetchDashboard()
  .then(() => pollSyncStatus(false))
  .catch((err) => {
    document.getElementById("dateRangeLabel").textContent = `Lỗi tải dữ liệu: ${err.message}`;
  });
