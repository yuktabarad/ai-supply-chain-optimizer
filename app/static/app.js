/* SupplyOps Console — plain, readable vanilla JS wired to FastAPI REST APIs. */

const state = {
  stockItems: [],
  suppliers: [],
  charts: { health: null, supplier: null, forecast: null },
};

const titles = {
  overview: ["Overview", "Operational stock status, supplier reliability, and open decisions"],
  inventory: ["Inventory Health", "Stock levels, days of cover, reorder points, and EOQ by warehouse"],
  forecasts: ["Demand Forecasts", "Recent actual sales compared against model predictions"],
  suppliers: ["Supplier Risk", "Delivery reliability, defect rates, and single-source exposure"],
  alerts: ["Alerts & Approvals", "Review open alerts and approve or reject proposed actions"],
  assistant: ["Analyst Assistant", "Query operational data and run the full recommendation workflow"],
    orders: ["Purchase Orders", "Track open deliveries, ETAs, and receive incoming shipments"],
};

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function showToast(msg, isError = false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = `px-4 py-2.5 text-sm rounded-md border shadow-sm ${
    isError ? "bg-red-50 border-red-200 text-red-800" : "bg-white border-slate-200 text-slate-800"
  }`;
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 4000);
}

async function api(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
  return data;
}

function statusBadge(status) {
  const map = {
    shortage_risk: ["badge-red", "Shortage Risk"],
    reorder_now: ["badge-amber", "Reorder Now"],
    overstock: ["badge-amber", "Overstock"],
    healthy: ["badge-green", "Healthy"],
    high: ["badge-red", "High"],
    critical: ["badge-red", "Critical"],
    medium: ["badge-amber", "Medium"],
    low: ["badge-green", "Low"],
    open: ["badge-red", "Open"],
    acknowledged: ["badge-blue", "Acknowledged"],
    resolved: ["badge-green", "Resolved"],
    pending: ["badge-blue", "Pending"],
    approved: ["badge-green", "Approved"],
    rejected: ["badge-gray", "Rejected"],
    ordered: ["badge-blue", "In Transit"],
    received: ["badge-green", "Received"],
    late: ["badge-amber", "Received Late"],
  };
  const [cls, label] = map[status] || ["badge-gray", status];
  return `<span class="badge ${cls}">${esc(label)}</span>`;
}

function switchView(view) {
  document.querySelectorAll("main > section").forEach((s) => s.classList.add("hidden"));
  document.getElementById(`view-${view}`).classList.remove("hidden");
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.view === view);
  });
  const [title, subtitle] = titles[view];
  document.getElementById("page-title").textContent = title;
  document.getElementById("page-subtitle").textContent = subtitle;

  if (view === "forecasts" && !document.getElementById("fc-sku").value) {
    loadProductsForForecast();
  }
  if (view === "alerts") {
    loadRecommendations();
    loadAlerts();
  }
    if (view === "orders") {
    loadPurchaseOrders();
  }
}

/* ---------- Load Overview & Core Data ---------- */
async function loadDashboard() {
  try {
    const [stockRes, supRes, alerts, recs, modelStatus] = await Promise.all([
      api("/analytics/stock-health"),
      api("/analytics/supplier-risk"),
      api("/alerts?status=open&limit=200"),
      api("/recommendations?status=pending"),
      api("/analytics/model-status"),
    ]);

    state.stockItems = stockRes.items || [];
    state.suppliers = supRes.suppliers || [];

    const shortages = state.stockItems.filter((i) => i.status === "shortage_risk").length;
    const overstock = state.stockItems.filter((i) => i.status === "overstock").length;
    const riskySup = state.suppliers.filter((s) => s.risk_level === "high").length;

    document.getElementById("kpi-shortages").textContent = shortages;
    document.getElementById("kpi-overstock").textContent = overstock;
    document.getElementById("kpi-risky-sup").textContent = riskySup;
    document.getElementById("kpi-alerts").textContent = alerts.length;
    document.getElementById("kpi-pending").textContent = recs.length;
    document.getElementById("model-status-line").textContent = modelStatus.should_retrain
      ? "Model: retrain suggested"
      : "Model: up to date";

    renderOverviewCharts();
    renderUrgentTable();
    renderInventoryTable();
    renderSuppliersTable();
  } catch (err) {
    showToast(`Failed to load dashboard: ${err.message}`, true);
  }
}

function renderOverviewCharts() {
  const counts = { healthy: 0, reorder_now: 0, overstock: 0, shortage_risk: 0 };
  state.stockItems.forEach((i) => {
    counts[i.status] = (counts[i.status] || 0) + 1;
  });

  if (state.charts.health) state.charts.health.destroy();
  state.charts.health = new Chart(document.getElementById("chart-stock-health"), {
    type: "doughnut",
    data: {
      labels: ["Healthy", "Reorder Now", "Overstock", "Shortage Risk"],
      datasets: [{
        data: [counts.healthy, counts.reorder_now, counts.overstock, counts.shortage_risk],
        backgroundColor: ["#059669", "#2563eb", "#d97706", "#dc2626"],
        borderWidth: 1,
        borderColor: "#ffffff",
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { position: "bottom", labels: { boxWidth: 12, font: { size: 12 } } } },
    },
  });

  if (state.charts.supplier) state.charts.supplier.destroy();
  state.charts.supplier = new Chart(document.getElementById("chart-supplier-risk"), {
    type: "bar",
    data: {
      labels: state.suppliers.map((s) => s.name),
      datasets: [{
        label: "Risk Score",
        data: state.suppliers.map((s) => s.risk_score),
        backgroundColor: state.suppliers.map((s) =>
          s.risk_level === "high" ? "#dc2626" : s.risk_level === "medium" ? "#d97706" : "#64748b"
        ),
        borderRadius: 4,
      }],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      scales: { x: { min: 0, max: 100 } },
      plugins: { legend: { display: false } },
    },
  });
}

function renderUrgentTable() {
  const urgent = state.stockItems.slice(0, 6);
  document.getElementById("overview-urgent-body").innerHTML = urgent.map((r) => `
    <tr>
      <td class="px-4 py-2.5 font-medium num">${esc(r.sku)}</td>
      <td class="px-4 py-2.5 text-slate-700">${esc(r.product_name)}</td>
      <td class="px-4 py-2.5 text-slate-600">${esc(r.warehouse_code)}</td>
      <td class="px-4 py-2.5 text-right num">${r.available_qty}</td>
      <td class="px-4 py-2.5 text-right num font-medium ${r.days_of_cover < r.lead_time_days ? "text-red-700" : ""}">${r.days_of_cover}d</td>
      <td class="px-4 py-2.5 text-right num text-slate-500">${r.lead_time_days}d</td>
      <td class="px-4 py-2.5 text-right num ${r.on_order_qty > 0 ? "text-blue-700 font-medium" : "text-slate-400"}">${r.on_order_qty > 0 ? r.on_order_qty : "—"}</td>
      <td class="px-4 py-2.5 text-xs ${r.next_arrival_date ? "text-blue-700 font-medium" : "text-slate-400"}">${esc(r.next_arrival_date || "—")}</td>
      <td class="px-4 py-2.5">${statusBadge(r.status)}</td>
    </tr>
  `).join("");
}

/* ---------- Inventory View ---------- */
function renderInventoryTable() {
  const q = document.getElementById("inv-search").value.trim().toLowerCase();
  const wh = document.getElementById("inv-warehouse").value;
  const st = document.getElementById("inv-status").value;

  const filtered = state.stockItems.filter((r) => {
    if (wh && r.warehouse_code !== wh) return false;
    if (st && r.status !== st) return false;
    if (q && !r.sku.toLowerCase().includes(q) && !r.product_name.toLowerCase().includes(q)) return false;
    return true;
  });

  document.getElementById("inv-count").textContent = `${filtered.length} rows`;
  document.getElementById("inv-table-body").innerHTML = filtered.map((r) => `
    <tr>
      <td class="px-4 py-2 font-medium num">${esc(r.sku)}</td>
      <td class="px-4 py-2 text-slate-700">${esc(r.product_name)}</td>
      <td class="px-4 py-2"><span class="badge badge-gray">${esc(r.abc_class)}</span></td>
      <td class="px-4 py-2 text-slate-600">${esc(r.warehouse_code)}</td>
      <td class="px-4 py-2 text-right num">${r.available_qty}</td>
      <td class="px-4 py-2 text-right num ${r.on_order_qty > 0 ? "text-blue-700 font-medium" : "text-slate-400"}">${r.on_order_qty > 0 ? r.on_order_qty : "—"}</td>
      <td class="px-4 py-2 text-xs ${r.next_arrival_date ? "text-blue-700 font-medium" : "text-slate-400"}">${esc(r.next_arrival_date || "—")}</td>
      <td class="px-4 py-2 text-right num">${r.avg_daily_demand}</td>
      <td class="px-4 py-2 text-right num font-medium ${r.days_of_cover < r.lead_time_days ? "text-red-700" : r.days_of_cover > 90 ? "text-amber-700" : "text-emerald-700"}">${r.days_of_cover}d</td>
      <td class="px-4 py-2 text-right num">${r.reorder_point}</td>
      <td class="px-4 py-2 text-right num">${r.eoq}</td>
      <td class="px-4 py-2">${statusBadge(r.status)}</td>
    </tr>
  `).join("");
}

/* ---------- Forecast View ---------- */
async function loadProductsForForecast() {
  try {
    const products = await api("/products?limit=200");
    const select = document.getElementById("fc-sku");
    select.innerHTML = products.map((p) =>
      `<option value="${esc(p.sku)}" ${p.sku === "SKU-365" ? "selected" : ""}>${esc(p.sku)} — ${esc(p.name)}</option>`
    ).join("");
    await loadForecast();
  } catch (err) {
    showToast(`Failed to load products: ${err.message}`, true);
  }
}

async function loadForecast() {
  const sku = document.getElementById("fc-sku").value || "SKU-365";
  const horizon = document.getElementById("fc-horizon").value;
  try {
    const fc = await api(`/analytics/forecast/${encodeURIComponent(sku)}?horizon_days=${horizon}`);
    document.getElementById("fc-model").textContent = fc.model_used;
    document.getElementById("fc-wape").textContent = fc.model_wape_pct != null ? `Holdout WAPE: ${fc.model_wape_pct}%` : "Baseline fallback";
    document.getElementById("fc-avg").textContent = fc.avg_forecast_daily;
    document.getElementById("fc-total").textContent = fc.total_forecast_qty;
    document.getElementById("fc-chart-title").textContent = `${fc.sku} — ${fc.product_name}`;

    const histLabels = fc.history.map((h) => h.date);
    const fcLabels = fc.forecast.map((f) => f.date);
    const labels = [...histLabels, ...fcLabels];

    const actualSeries = [...fc.history.map((h) => h.actual_qty), ...fc.forecast.map(() => null)];
    const pad = fc.history.map(() => null);
    const predSeries = [...pad, ...fc.forecast.map((f) => f.predicted_qty)];
    const upperSeries = [...pad, ...fc.forecast.map((f) => f.upper_bound)];
    const lowerSeries = [...pad, ...fc.forecast.map((f) => f.lower_bound)];

    if (state.charts.forecast) state.charts.forecast.destroy();
    state.charts.forecast = new Chart(document.getElementById("chart-forecast"), {
      type: "line",
      data: {
        labels,
        datasets: [
          { label: "Actual Sales", data: actualSeries, borderColor: "#111827", backgroundColor: "#111827", tension: 0.2, pointRadius: 2 },
          { label: "Forecast", data: predSeries, borderColor: "#1d4ed8", backgroundColor: "#1d4ed8", borderDash: [4, 3], tension: 0.2, pointRadius: 2 },
          { label: "Upper Bound", data: upperSeries, borderColor: "rgba(29,78,216,0.2)", pointRadius: 0, fill: "+1", backgroundColor: "rgba(29,78,216,0.08)" },
          { label: "Lower Bound", data: lowerSeries, borderColor: "rgba(29,78,216,0.2)", pointRadius: 0, fill: false },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        scales: { x: { ticks: { maxTicksLimit: 12 } }, y: { beginAtZero: true } },
      },
    });
  } catch (err) {
    showToast(`Forecast error: ${err.message}`, true);
  }
}

/* ---------- Suppliers View ---------- */
function renderSuppliersTable() {
  document.getElementById("sup-table-body").innerHTML = state.suppliers.map((s) => `
    <tr>
      <td class="px-4 py-2.5 font-medium">${esc(s.name)}</td>
      <td class="px-4 py-2.5 text-slate-600">${esc(s.country)}</td>
      <td class="px-4 py-2.5 text-slate-600">${esc(s.payment_terms)}</td>
      <td class="px-4 py-2.5 text-right num">${s.completed_pos}</td>
      <td class="px-4 py-2.5 text-right num ${s.on_time_rate_pct < 60 ? "text-red-700 font-medium" : ""}">${s.on_time_rate_pct}%</td>
      <td class="px-4 py-2.5 text-right num">${s.avg_delay_days}d</td>
      <td class="px-4 py-2.5 text-right num ${s.defect_rate_pct >= 10 ? "text-red-700 font-medium" : ""}">${s.defect_rate_pct}%</td>
      <td class="px-4 py-2.5 text-right num">${s.single_source_skus}</td>
      <td class="px-4 py-2.5 text-right num font-semibold">${s.risk_score}</td>
      <td class="px-4 py-2.5">${statusBadge(s.risk_level)}</td>
    </tr>
  `).join("");
}

/* ---------- Alerts & Recommendations View ---------- */
async function loadRecommendations() {
  const status = document.getElementById("rec-filter").value;
  const recs = await api(`/recommendations${status ? `?status=${status}` : ""}`);
  const container = document.getElementById("rec-list");
  if (!recs.length) {
    container.innerHTML = `<div class="card p-5 text-sm text-slate-500">No recommendations in this status.</div>`;
    return;
  }
  container.innerHTML = recs.map((r) => `
    <div class="card p-5 space-y-2.5">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex items-center gap-2">
          <span class="text-sm font-semibold text-slate-900">Recommendation #${r.id}</span>
          <span class="badge badge-gray">${esc(r.action_type)}</span>
          ${statusBadge(r.status)}
        </div>
        <div class="text-xs text-slate-500 num">
          Qty: <strong>${r.recommended_qty ?? 0}</strong> &nbsp;|&nbsp;
          Est. Cost: <strong>${r.estimated_cost != null ? `$${Number(r.estimated_cost).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2})}`: "-"}</strong>
        </div>
      </div>
      <p class="text-sm text-slate-700 leading-relaxed">${esc(r.rationale)}</p>
      <div class="flex flex-wrap gap-x-4 gap-y-1 text-xs bg-slate-50 border border-slate-200 rounded-md px-3 py-2 text-slate-700">
        <span><strong>Product:</strong> ${esc(r.sku || "—")} ${r.product_name ? `— ${esc(r.product_name)}` : ""}</span>
        <span><strong>Warehouse:</strong> ${esc(r.warehouse_code || "—")}</span>
        <span><strong>Supplier:</strong> ${esc(r.supplier_name || "—")}</span>
      </div>
      <div class="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100">
        <div class="text-xs text-slate-500">Policy basis: <span class="font-medium text-slate-700">${esc(r.policy_citation || "—")}</span></div>
        ${r.status === "pending" ? `
          <div class="flex gap-2">
            <button onclick="decideRec(${r.id}, 'approved')" class="px-3 py-1 text-xs bg-emerald-700 hover:bg-emerald-800 text-white rounded-md font-medium">Approve</button>
            <button onclick="decideRec(${r.id}, 'rejected')" class="px-3 py-1 text-xs border border-slate-300 hover:bg-slate-50 text-slate-700 rounded-md font-medium">Reject</button>
          </div>
        ` : `<div class="text-xs text-slate-500">Decided by ${esc(r.approved_by || "—")}</div>`}
      </div>
    </div>
  `).join("");
}

window.decideRec = async function (id, status) {
  const who = prompt(`Enter your name to mark Recommendation #${id} as ${status}:`, "Supply Chain Manager");
  if (!who) return;
  try {
    const res = await api(`/recommendations/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status, approved_by: who }),
    });
    showToast(
      res.created_po_number
        ? `Approved! Created ${res.created_po_number} (visible in Purchase Orders).`
        : `Recommendation #${id} marked ${status}.`
    );
    loadRecommendations();
    loadDashboard();
  } catch (err) {
    showToast(err.message, true);
  }
};

async function loadAlerts() {
  const st = document.getElementById("alert-status-filter").value;
  const alerts = await api(`/alerts?limit=100${st ? `&status=${st}` : ""}`);
  document.getElementById("alerts-table-body").innerHTML = alerts.map((a) => `
    <tr>
      <td class="px-4 py-2 num text-slate-500">#${a.id}</td>
      <td class="px-4 py-2 text-slate-700">${esc(a.alert_type)}</td>
      <td class="px-4 py-2">${statusBadge(a.severity)}</td>
      <td class="px-4 py-2 text-slate-700 max-w-md">${esc(a.message)}</td>
      <td class="px-4 py-2">${statusBadge(a.status)}</td>
      <td class="px-4 py-2 text-right whitespace-nowrap">
        ${a.status === "open" ? `<button onclick="setAlert(${a.id}, 'acknowledged')" class="text-xs text-blue-700 hover:underline mr-2">Ack</button>` : ""}
        ${a.status !== "resolved" ? `<button onclick="setAlert(${a.id}, 'resolved')" class="text-xs text-emerald-700 hover:underline">Resolve</button>` : ""}
      </td>
    </tr>
  `).join("");
}

window.setAlert = async function (id, status) {
  try {
    await api(`/alerts/${id}`, { method: "PATCH", body: JSON.stringify({ status }) });
    showToast(`Alert #${id} marked ${status}.`);
    loadAlerts();
    loadDashboard();
  } catch (err) {
    showToast(err.message, true);
  }
};

/* ---------- Assistant View ---------- */
async function sendChat(e) {
  e.preventDefault();
  const input = document.getElementById("chat-input");
  const question = input.value.trim();
  if (!question) return;
  input.value = "";

  const log = document.getElementById("chat-log");
  log.innerHTML += `<div class="bg-blue-50 border border-blue-100 text-slate-900 rounded-md p-2.5 ml-8">${esc(question)}</div>`;
  const pendingId = `msg-${Date.now()}`;
  log.innerHTML += `<div id="${pendingId}" class="text-xs text-slate-400">Checking operational data and policies...</div>`;
  log.scrollTop = log.scrollHeight;

  try {
    const res = await api("/agent/chat", { method: "POST", body: JSON.stringify({ question }) });
    const tools = (res.tools_used || []).map((t) => `<span class="badge badge-gray mr-1">${esc(t)}</span>`).join("");
    document.getElementById(pendingId).outerHTML = `
      <div class="bg-white border border-slate-200 rounded-md p-3 mr-6 space-y-2">
        <div class="whitespace-pre-wrap text-slate-800 leading-relaxed">${esc(res.answer)}</div>
        ${tools ? `<div class="pt-1.5 border-t border-slate-100 text-xs text-slate-500">Sources: ${tools}</div>` : ""}
      </div>`;
  } catch (err) {
    document.getElementById(pendingId).outerHTML = `<div class="text-xs text-red-700">Error: ${esc(err.message)}</div>`;
  }
  log.scrollTop = log.scrollHeight;
}

async function runAnalysis() {
  const out = document.getElementById("analysis-output");
  const sku = document.getElementById("an-sku").value.trim();
  const warehouse_code = document.getElementById("an-wh").value;
  out.innerHTML = `<div class="text-xs text-slate-500">Running 6-step analysis workflow...</div>`;
  try {
    const res = await api("/agent/analyze", {
      method: "POST",
      body: JSON.stringify({ sku, warehouse_code }),
    });
    const steps = (res.trace || []).map((line) =>
      `<div class="bg-white border border-slate-200 rounded px-2.5 py-1.5 text-xs text-slate-700">${esc(line)}</div>`
    ).join("");
    out.innerHTML = `
      <div class="text-xs font-semibold text-slate-800">Run ${esc(res.run_id)} — Saved Recommendation #${res.recommendation_id}</div>
      ${steps}
      <div class="bg-white border border-slate-200 rounded p-3 text-xs text-slate-700 space-y-1 mt-2">
        <div><strong>Action:</strong> ${esc(res.plan.action_type)} (qty: ${res.plan.recommended_qty})</div>
        <div><strong>Supplier:</strong> ${esc(res.plan.chosen_supplier_name || "—")}</div>
        <div><strong>Policies:</strong> ${esc(res.plan.policy_citation)}</div>
      </div>`;
    loadDashboard();
  } catch (err) {
    out.innerHTML = `<div class="text-xs text-red-700">Error: ${esc(err.message)}</div>`;
  }
}

/* ---------- Purchase Orders View ---------- */
let openPOsCache = [];
let activeReceivePO = null;

async function loadPurchaseOrders() {
  const st = document.getElementById("po-status-filter").value;
  try {
    const pos = await api(`/purchase-orders?limit=100${st ? `&status=${st}` : ""}`);
    openPOsCache = pos;
    document.getElementById("po-count").textContent = `${pos.length} orders`;
    document.getElementById("po-table-body").innerHTML = pos.length
      ? pos.map((po) => {
          const itemSummary = po.items
            .map((i) => `${esc(i.sku)} × ${i.qty_ordered}${i.defect_qty ? ` (${i.defect_qty} def)` : ""}`)
            .join(", ");
          const etaNote = po.status === "ordered" && po.days_until_arrival != null
            ? `<div class="text-xs text-slate-400">${po.days_until_arrival >= 0 ? `in ${po.days_until_arrival}d` : `${Math.abs(po.days_until_arrival)}d overdue`}</div>`
            : "";
          return `
            <tr>
              <td class="px-4 py-2.5 font-medium num">${esc(po.po_number)}</td>
              <td class="px-4 py-2.5 text-slate-700">${esc(po.supplier_name)}</td>
              <td class="px-4 py-2.5 text-slate-600">${esc(po.warehouse_code)}</td>
              <td class="px-4 py-2.5 text-xs text-slate-700">${itemSummary}</td>
              <td class="px-4 py-2.5 text-xs num text-slate-500">${esc(po.ordered_date)}</td>
              <td class="px-4 py-2.5 text-xs num font-medium">${esc(po.expected_date)}${etaNote}</td>
              <td class="px-4 py-2.5 text-right num font-medium">$${Number(po.total_cost).toLocaleString()}</td>
              <td class="px-4 py-2.5">${statusBadge(po.status)}</td>
              <td class="px-4 py-2.5 text-right">
                ${po.status === "ordered"
                  ? `<button onclick="openReceiveModal(${po.id})" class="px-2.5 py-1 text-xs bg-emerald-700 hover:bg-emerald-800 text-white rounded-md font-medium">Mark Received</button>`
                  : `<span class="text-xs text-slate-400">${esc(po.received_date || "")}</span>`}
              </td>
            </tr>`;
        }).join("")
      : `<tr><td colspan="9" class="px-4 py-6 text-center text-sm text-slate-500">No purchase orders in this status.</td></tr>`;
  } catch (err) {
    showToast(`Failed to load POs: ${err.message}`, true);
  }
}

window.openReceiveModal = function (poId) {
  const po = openPOsCache.find((p) => p.id === poId);
  if (!po) return;
  activeReceivePO = po;
  document.getElementById("receive-title").textContent = `Receive ${po.po_number} (${po.supplier_name})`;
  document.getElementById("receive-items").innerHTML = po.items.map((item) => `
    <div class="border border-slate-200 rounded-md p-3 space-y-2">
      <div class="text-sm font-medium text-slate-800">${esc(item.sku)} — ${esc(item.product_name)} <span class="text-xs text-slate-500">(Ordered: ${item.qty_ordered})</span></div>
      <div class="grid grid-cols-2 gap-3">
        <div>
          <label class="text-xs text-slate-600">Qty Received</label>
          <input data-item-id="${item.po_item_id}" data-field="qty_received" type="number" min="0" value="${item.qty_ordered}" class="w-full mt-0.5 px-2.5 py-1.5 text-sm border border-slate-300 rounded-md num" />
        </div>
        <div>
          <label class="text-xs text-slate-600">Defective Qty</label>
          <input data-item-id="${item.po_item_id}" data-field="defect_qty" type="number" min="0" value="0" class="w-full mt-0.5 px-2.5 py-1.5 text-sm border border-slate-300 rounded-md num" />
        </div>
      </div>
    </div>`).join("");
  document.getElementById("receive-modal").classList.remove("hidden");
};

function closeReceiveModal() {
  document.getElementById("receive-modal").classList.add("hidden");
  activeReceivePO = null;
}

async function submitReceivePO() {
  if (!activeReceivePO) return;
  const items = activeReceivePO.items.map((item) => {
    const recInput = document.querySelector(`input[data-item-id="${item.po_item_id}"][data-field="qty_received"]`);
    const defInput = document.querySelector(`input[data-item-id="${item.po_item_id}"][data-field="defect_qty"]`);
    return {
      po_item_id: item.po_item_id,
      qty_received: parseInt(recInput.value || "0", 10),
      defect_qty: parseInt(defInput.value || "0", 10),
    };
  });
  try {
    const res = await api(`/purchase-orders/${activeReceivePO.id}/receive`, {
      method: "POST",
      body: JSON.stringify({ items }),
    });
    closeReceiveModal();
    showToast(`Received ${res.po_number}: +${res.good_units_added} good units added (${res.defects_quarantined} defects quarantined).`);
    loadPurchaseOrders();
    loadDashboard();
  } catch (err) {
    showToast(err.message, true);
  }
}

/* ---------- Events ---------- */
document.querySelectorAll(".nav-btn").forEach((btn) =>
  btn.addEventListener("click", () => switchView(btn.dataset.view))
);
document.querySelectorAll("[data-jump]").forEach((btn) =>
  btn.addEventListener("click", () => switchView(btn.dataset.jump))
);
document.getElementById("inv-search").addEventListener("input", renderInventoryTable);
document.getElementById("inv-warehouse").addEventListener("change", renderInventoryTable);
document.getElementById("inv-status").addEventListener("change", renderInventoryTable);
document.getElementById("btn-load-fc").addEventListener("click", loadForecast);
document.getElementById("btn-retrain").addEventListener("click", async () => {
  try {
    const res = await api("/analytics/retrain", { method: "POST" });
    showToast(res.reason || res.notes || "Retrain check complete.");
  } catch (err) {
    showToast(err.message, true);
  }
});
document.getElementById("rec-filter").addEventListener("change", loadRecommendations);
document.getElementById("alert-status-filter").addEventListener("change", loadAlerts);
document.getElementById("chat-form").addEventListener("submit", sendChat);
document.getElementById("btn-run-analysis").addEventListener("click", runAnalysis);
document.getElementById("btn-quick-analyze").addEventListener("click", () => {
  switchView("assistant");
  runAnalysis();
});
document.getElementById("btn-refresh-alerts").addEventListener("click", async () => {
  try {
    const res = await api("/analytics/alerts/refresh", { method: "POST" });
    showToast(`Alerts refreshed: ${JSON.stringify(res.created)}`);
    loadDashboard();
  } catch (err) {
    showToast(err.message, true);
  }
});
document.getElementById("po-status-filter").addEventListener("change", loadPurchaseOrders);
document.getElementById("btn-cancel-receive").addEventListener("click", closeReceiveModal);
document.getElementById("btn-confirm-receive").addEventListener("click", submitReceivePO);

loadDashboard();