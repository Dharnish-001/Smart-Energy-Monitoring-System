/* =========================================================
   VOLTGUARD IoT — RBAC MULTI-HOUSE ENERGY MONITORING & BILLING
   Frontend Application Engine (Vanilla JS + Chart.js)
   ========================================================= */
"use strict";

const STATE = {
    user: null,
    permittedHouseIds: [],
    tariff: 8.5,
    dashboard: null,
    analyticsPeriod: "weekly",
    billingPeriod: "current_month",
    currentRoute: null,
    charts: [],
    pollTimer: null,
    adminData: {
        users: [],
        houses: [],
        settings: null,
        resets: [],
    },
};

const ROLE_MENUS = {
    admin: [
        { route: "admin/dashboard", label: "Dashboard", icon: "▦" },
        { route: "admin/houses", label: "All Houses", icon: "⌂" },
        { route: "admin/monitoring", label: "Energy Monitoring", icon: "⚡" },
        { route: "admin/analytics", label: "Consumption Analytics", icon: "◔" },
        { route: "admin/billing", label: "Electricity Billing", icon: "₹" },
        { route: "admin/users", label: "User Management", icon: "👥" },
        { route: "admin/house-management", label: "House Management", icon: "🔑" },
        { route: "admin/settings", label: "Settings", icon: "⚙" },
        { route: "logout", label: "Logout", icon: "⎋" },
    ],
    owner: [
        { route: "owner/dashboard", label: "Dashboard", icon: "▦" },
        { route: "owner/houses", label: "My Houses", icon: "⌂" },
        { route: "owner/monitoring", label: "Energy Monitoring", icon: "⚡" },
        { route: "owner/history", label: "Consumption History", icon: "◔" },
        { route: "owner/billing", label: "Billing", icon: "₹" },
        { route: "logout", label: "Logout", icon: "⎋" },
    ],
    tenant: [
        { route: "tenant/dashboard", label: "Dashboard", icon: "▦" },
        { route: "tenant/usage", label: "My Electricity Usage", icon: "⚡" },
        { route: "tenant/history", label: "Consumption History", icon: "◔" },
        { route: "tenant/billing", label: "My Bill", icon: "₹" },
        { route: "logout", label: "Logout", icon: "⎋" },
    ],
};

// =========================================================
// UTILITIES & API CLIENT
// =========================================================

function esc(value) {
    if (value === null || value === undefined) return "";
    return String(value)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function fmtNum(val, decimals = 2) {
    const n = Number(val);
    if (!Number.isFinite(n)) return "0.00";
    return n.toLocaleString("en-IN", {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals,
    });
}

function fmtTime(isoStr) {
    if (!isoStr) return "No readings";
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return String(isoStr);
    return d.toLocaleString("en-IN", {
        day: "2-digit",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
    });
}

function showToast(message, type = "info") {
    const container = document.getElementById("toastContainer");
    if (!container) return;
    const toast = document.createElement("div");
    toast.className = `toast toast-${type}`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => {
        toast.remove();
    }, 3600);
}

async function apiFetch(url, options = {}) {
    const resp = await fetch(url, {
        credentials: "same-origin",
        headers: {
            "Content-Type": "application/json",
            ...(options.headers || {}),
        },
        ...options,
    });

    let body = null;
    try {
        body = await resp.json();
    } catch (_err) {
        body = null;
    }

    if (resp.status === 401 && !url.startsWith("/api/auth/login")) {
        handleSessionExpired();
        throw new Error((body && body.detail) || "Session expired");
    }

    if (!resp.ok) {
        const msg = (body && body.detail) || `Request failed (${resp.status})`;
        throw new Error(msg);
    }

    return body;
}

function destroyCharts() {
    while (STATE.charts.length > 0) {
        const chart = STATE.charts.pop();
        try {
            chart.destroy();
        } catch (_e) {
            // Ignore cleanup errors
        }
    }
}

function openModal(title, htmlContent) {
    const backdrop = document.getElementById("appModalBackdrop");
    document.getElementById("appModalTitle").textContent = title;
    document.getElementById("appModalBody").innerHTML = htmlContent;
    backdrop.hidden = false;
}

function closeModal() {
    document.getElementById("appModalBackdrop").hidden = true;
    document.getElementById("appModalBody").innerHTML = "";
}

function closeMobileSidebar() {
    document.getElementById("appSidebar")?.classList.remove("open");
    const overlay = document.getElementById("sidebarOverlay");
    if (overlay) overlay.hidden = true;
}

// =========================================================
// AUTHENTICATION & SESSION BOOTSTRAP
// =========================================================

async function bootstrapApp() {
    bindStaticListeners();
    try {
        const ctx = await apiFetch("/api/auth/me");
        enterAuthenticatedApp(ctx);
    } catch (_err) {
        showLoginView();
    }
}

function showLoginView() {
    stopPolling();
    destroyCharts();
    STATE.user = null;
    STATE.permittedHouseIds = [];
    STATE.dashboard = null;
    document.getElementById("appShell").hidden = true;
    document.getElementById("loginView").hidden = false;
    if (window.location.hash) {
        history.replaceState(null, "", window.location.pathname);
    }
}

function handleSessionExpired() {
    if (STATE.user) {
        showToast("Your session expired. Please sign in again.", "warning");
    }
    showLoginView();
}

async function handleLoginSubmit(event) {
    event.preventDefault();
    const identifier = document.getElementById("loginIdentifier").value.trim();
    const password = document.getElementById("loginPassword").value;
    const errorBox = document.getElementById("loginErrorBox");
    const btn = document.getElementById("btnLoginSubmit");

    errorBox.hidden = true;
    if (!identifier || !password) {
        errorBox.textContent = "Please enter both your email/username and password.";
        errorBox.hidden = false;
        return;
    }

    btn.disabled = true;
    btn.textContent = "Signing in...";
    try {
        const res = await apiFetch("/api/auth/login", {
            method: "POST",
            body: JSON.stringify({ identifier, password }),
        });
        document.getElementById("loginPassword").value = "";
        enterAuthenticatedApp({
            user: res.user,
            permitted_house_ids: res.permitted_house_ids,
        });
        showToast(`Welcome, ${res.user.name}!`, "success");
    } catch (err) {
        errorBox.textContent = err.message;
        errorBox.hidden = false;
    } finally {
        btn.disabled = false;
        btn.textContent = "Sign In";
    }
}

async function handleLogout() {
    try {
        await apiFetch("/api/auth/logout", { method: "POST" });
    } catch (_e) {
        // Proceed with local cleanup
    }
    showLoginView();
    showToast("Logged out successfully.", "info");
}

function enterAuthenticatedApp(ctx) {
    STATE.user = ctx.user;
    STATE.permittedHouseIds = ctx.permitted_house_ids || [];
    if (ctx.tariff_per_kwh) STATE.tariff = Number(ctx.tariff_per_kwh);

    document.getElementById("loginView").hidden = true;
    document.getElementById("appShell").hidden = false;

    renderSidebarShell();
    startPolling();

    const defaultRoute = `${STATE.user.role}/dashboard`;
    const initialHash = window.location.hash.replace(/^#/, "");
    navigateTo(initialHash || defaultRoute);
}

function renderSidebarShell() {
    const user = STATE.user;
    document.getElementById("sidebarUserAvatar").textContent = (user.name || user.username || "U").charAt(0).toUpperCase();
    document.getElementById("sidebarUserName").textContent = user.name;

    const roleBadge = document.getElementById("sidebarUserRoleBadge");
    roleBadge.textContent = user.role === "tenant" ? "Rental Person" : user.role;
    roleBadge.className = `role-tag role-${user.role}`;

    const accessText = user.role === "admin"
        ? "Access: All Houses (Full Admin)"
        : STATE.permittedHouseIds.length > 0
            ? `Assigned Houses: ${STATE.permittedHouseIds.map(id => `House ${id}`).join(", ")}`
            : "Assigned Houses: None";
    document.getElementById("sidebarAccessSummary").textContent = accessText;

    const warnBtn = document.getElementById("demoPasswordWarnBtn");
    warnBtn.hidden = !user.must_change_password;

    const navEl = document.getElementById("sidebarNav");
    const menuItems = ROLE_MENUS[user.role] || [];
    navEl.innerHTML = menuItems
        .map(item => `
            <button type="button" class="nav-item-btn" data-route="${esc(item.route)}">
                <span class="nav-icon">${item.icon}</span>
                <span>${esc(item.label)}</span>
            </button>
        `)
        .join("");

    navEl.querySelectorAll(".nav-item-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            const route = btn.dataset.route;
            closeMobileSidebar();
            if (route === "logout") {
                handleLogout();
            } else {
                navigateTo(route);
            }
        });
    });
}

function startPolling() {
    stopPolling();
    STATE.pollTimer = setInterval(async () => {
        if (!STATE.user) return;
        const modalOpen = !document.getElementById("appModalBackdrop").hidden;
        if (modalOpen) return;
        if (STATE.currentRoute && (STATE.currentRoute.endsWith("/dashboard") || STATE.currentRoute.endsWith("/monitoring"))) {
            try {
                await renderCurrentRoute(true);
            } catch (_e) {
                // Silent background poll retry
            }
        }
    }, 12000);
}

function stopPolling() {
    if (STATE.pollTimer) {
        clearInterval(STATE.pollTimer);
        STATE.pollTimer = null;
    }
}

// =========================================================
// ROUTER WITH RBAC GUARD
// =========================================================

function getAllowedRoutesForRole(role) {
    return (ROLE_MENUS[role] || [])
        .map(i => i.route)
        .filter(r => r !== "logout");
}

async function navigateTo(route) {
    if (!STATE.user) {
        showLoginView();
        return;
    }

    const allowed = getAllowedRoutesForRole(STATE.user.role);
    let target = route;

    // Check house deep links like house/3
    if (target.startsWith("house/")) {
        const hid = Number(target.split("/")[1]);
        if (!STATE.permittedHouseIds.includes(hid)) {
            showToast(`Access denied: you are not authorized to access House ${hid}.`, "error");
            target = allowed[0];
        }
    } else if (!allowed.includes(target)) {
        if (route && route !== `${STATE.user.role}/dashboard`) {
            showToast("Access denied: that section is restricted to another role.", "error");
        }
        target = allowed[0];
    }

    STATE.currentRoute = target;
    window.location.hash = target;

    document.querySelectorAll("#sidebarNav .nav-item-btn").forEach(btn => {
        btn.classList.toggle("active", btn.dataset.route === target);
    });

    await renderCurrentRoute(false);
}

async function renderCurrentRoute(isBackgroundPoll = false) {
    const route = STATE.currentRoute;
    if (!route || !STATE.user) return;

    const mainEl = document.getElementById("mainContent");
    if (!isBackgroundPoll) {
        mainEl.innerHTML = `<div class="panel"><p class="muted-text">Loading data...</p></div>`;
    }

    try {
        if (route === "admin/dashboard") await renderAdminDashboard(isBackgroundPoll);
        else if (route === "admin/houses") await renderHousesOverview("All Monitored Houses", "Full meter inventory across House 1, House 2, and House 3.");
        else if (route === "admin/monitoring") await renderMonitoringView("Real-Time Energy Monitoring", "Live PZEM-004T electrical parameters and ESP32 API gateway status.");
        else if (route === "admin/analytics") await renderAnalyticsView("Consumption Analytics", "Daily, weekly, and monthly energy usage comparisons across all houses.");
        else if (route === "admin/billing") await renderBillingView("Electricity Billing", "Tariff-based estimated bills, snapshot generation, and billing history.", true);
        else if (route === "admin/users") await renderAdminUsersView();
        else if (route === "admin/house-management") await renderAdminHouseManagementView();
        else if (route === "admin/settings") await renderAdminSettingsView();
        else if (route === "owner/dashboard") await renderOwnerDashboard(isBackgroundPoll);
        else if (route === "owner/houses") await renderHousesOverview("My Assigned Houses", "Detailed monitoring and individual graphs for your assigned residences.");
        else if (route === "owner/monitoring") await renderMonitoringView("Energy Monitoring", "Live electrical metrics for your assigned houses.");
        else if (route === "owner/history") await renderAnalyticsView("Consumption History", "Daily, weekly, and monthly energy statistics for your houses.");
        else if (route === "owner/billing") await renderBillingView("House Billing", "Individual and combined estimated electricity bills for your assigned houses.", false);
        else if (route === "tenant/dashboard") await renderTenantDashboard(isBackgroundPoll);
        else if (route === "tenant/usage") await renderMonitoringView("My Electricity Usage", "Real-time PZEM-004T readings for your assigned residence.");
        else if (route === "tenant/history") await renderAnalyticsView("Consumption History", "Your daily, weekly, and monthly electricity consumption history.");
        else if (route === "tenant/billing") await renderBillingView("My Electricity Bill", "Estimated bill calculated from your meter energy readings and active tariff.", false);
    } catch (err) {
        mainEl.innerHTML = `<div class="alert-banner alert-red"><strong>Error:</strong> ${esc(err.message)}</div>`;
    }
}

function updateTopbarMeta(title, subtitle, dashData) {
    document.getElementById("pageTitle").textContent = title;
    document.getElementById("pageSubtitle").textContent = subtitle;

    if (dashData) {
        STATE.dashboard = dashData;
        STATE.tariff = Number(dashData.tariff_per_kwh || STATE.tariff);
        document.getElementById("topbarTariffPill").textContent = `Tariff: ₹${fmtNum(STATE.tariff, 2)} / kWh`;

        const pill = document.getElementById("dataSourcePill");
        pill.textContent = dashData.data_source_label || "Sample Demo Readings";
        if (dashData.data_source === "esp32") {
            pill.className = "pill pill-green";
        } else if (dashData.data_source === "mixed") {
            pill.className = "pill pill-blue";
        } else {
            pill.className = "pill pill-amber";
        }
    }
}

// =========================================================
// SHARED HOUSE CARD & CHART HELPERS
// =========================================================

function buildDataSourceBanner(dashData) {
    if (!dashData) return "";
    if (dashData.data_source === "esp32") {
        return `<div class="alert-banner alert-green"><strong>Live ESP32 Hardware Telemetry:</strong> Displaying readings transmitted directly by connected ESP32-WROOM-32 + PZEM-004T meters.</div>`;
    }
    return `<div class="alert-banner alert-amber"><strong>Sample Demo Readings Active (ESP32 Integration Ready):</strong> Current readings are realistic pre-seeded sample PZEM-004T telemetry for demonstration — not actual physical meter hardware readings. Once ESP32 devices POST to <code>/api/energy/{house_id}</code>, live readings will automatically replace sample status.</div>`;
}

function renderHouseCardHtml(house, options = {}) {
    const latest = house.latest;
    const isAlert = house.alert_status === "alert";
    const isOnline = house.connection_status === "online";
    const showMiniChart = Boolean(options.showMiniChart);

    const connPill = isOnline
        ? `<span class="pill pill-green">● ${esc(house.connection_label)}</span>`
        : `<span class="pill pill-red">● ${esc(house.connection_label)}</span>`;

    const alertPill = isAlert
        ? `<span class="pill pill-red">▲ High / Alert</span>`
        : `<span class="pill pill-green">✓ Normal Operation</span>`;

    const sourceBadge = latest.source === "esp32"
        ? `<span class="pill pill-green">ESP32 Live</span>`
        : `<span class="pill pill-amber">Sample Data</span>`;

    const occupantsText = [];
    if (house.owner_name) occupantsText.push(`Owner: ${house.owner_name}`);
    if (house.tenant_names && house.tenant_names.length > 0) occupantsText.push(`Tenant: ${house.tenant_names.join(", ")}`);

    return `
        <article class="house-card ${isAlert ? "status-alert" : "status-normal"}" data-house-id="${house.id}">
            <div class="house-card-top">
                <div>
                    <span class="house-number-tag">HOUSE ${house.id} · ${esc(house.house_number)}</span>
                    <h3>${esc(house.house_name)}</h3>
                    <p class="house-card-sub">${esc(occupantsText.join(" · ") || house.description || house.device_id)}</p>
                </div>
                <div class="status-badges-col">
                    ${connPill}
                    ${alertPill}
                </div>
            </div>

            ${isAlert && house.alerts?.length ? `<div class="house-alert-box">${house.alerts.map(a => esc(a)).join(" · ")}</div>` : ""}

            <div class="metrics-grid">
                <div class="metric-box">
                    <span class="metric-label">Voltage</span>
                    <strong class="metric-val mono">${fmtNum(latest.voltage, 1)} V</strong>
                </div>
                <div class="metric-box">
                    <span class="metric-label">Current</span>
                    <strong class="metric-val mono">${fmtNum(latest.current, 2)} A</strong>
                </div>
                <div class="metric-box metric-highlight">
                    <span class="metric-label">Active Power</span>
                    <strong class="metric-val mono">${fmtNum(latest.power, 1)} W</strong>
                </div>
                <div class="metric-box metric-highlight">
                    <span class="metric-label">Energy (Month / Total)</span>
                    <strong class="metric-val mono">${fmtNum(house.stats.monthly_kwh, 2)} / ${fmtNum(latest.energy, 1)} kWh</strong>
                </div>
                <div class="metric-box">
                    <span class="metric-label">Frequency</span>
                    <strong class="metric-val mono">${fmtNum(latest.frequency, 2)} Hz</strong>
                </div>
                <div class="metric-box">
                    <span class="metric-label">Power Factor</span>
                    <strong class="metric-val mono">${fmtNum(latest.pf, 2)}</strong>
                </div>
                <div class="metric-box metric-bill">
                    <div>
                        <span class="metric-label">Estimated Monthly Bill</span>
                        <strong class="metric-val mono">₹${fmtNum(house.stats.monthly_bill, 2)}</strong>
                    </div>
                    ${sourceBadge}
                </div>
            </div>

            ${showMiniChart ? `
                <div class="house-mini-chart-wrap">
                    <canvas id="houseMiniChart-${house.id}" aria-label="${esc(house.house_name)} consumption graph"></canvas>
                </div>
            ` : ""}

            <div class="house-card-footer">
                <span>Daily: <strong>${fmtNum(house.stats.daily_kwh, 2)} kWh</strong> · Weekly: <strong>${fmtNum(house.stats.weekly_kwh, 2)} kWh</strong></span>
                <span>Updated: ${esc(fmtTime(latest.timestamp))}</span>
            </div>
        </article>
    `;
}

function renderLineChart(canvasId, labels, datasets) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") return;

    const palette = ["#2563eb", "#16a34a", "#0d9488", "#6366f1"];
    const chart = new Chart(canvas.getContext("2d"), {
        type: "line",
        data: {
            labels,
            datasets: datasets.map((ds, idx) => ({
                label: ds.label,
                data: ds.data,
                borderColor: ds.color || palette[idx % palette.length],
                backgroundColor: (ds.color || palette[idx % palette.length]) + "1A",
                borderWidth: 2.2,
                tension: 0.3,
                fill: datasets.length === 1,
                pointRadius: 2.5,
            })),
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: "index", intersect: false },
            plugins: {
                legend: { position: "top", labels: { boxWidth: 12, usePointStyle: true } },
            },
            scales: {
                y: { beginAtZero: true, grid: { color: "#e2e8f0" } },
                x: { grid: { display: false } },
            },
        },
    });
    STATE.charts.push(chart);
}

function renderBarChart(canvasId, labels, datasets) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") return;

    const palette = ["#2563eb", "#0ea5e9", "#16a34a"];
    const chart = new Chart(canvas.getContext("2d"), {
        type: "bar",
        data: {
            labels,
            datasets: datasets.map((ds, idx) => ({
                label: ds.label,
                data: ds.data,
                backgroundColor: ds.colors || ds.color || palette[idx % palette.length],
                borderRadius: 6,
                maxBarThickness: 42,
            })),
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: datasets.length > 1, position: "top" },
            },
            scales: {
                y: { beginAtZero: true, grid: { color: "#e2e8f0" } },
                x: { grid: { display: false } },
            },
        },
    });
    STATE.charts.push(chart);
}

// =========================================================
// ADMIN DASHBOARD & SUBVIEWS
// =========================================================

async function renderAdminDashboard(isPoll) {
    const [dashData, analyticsData] = await Promise.all([
        apiFetch("/api/dashboard"),
        apiFetch(`/api/analytics?period=${encodeURIComponent(STATE.analyticsPeriod)}`),
    ]);

    updateTopbarMeta(
        "Admin Dashboard",
        "Complete system overview across House 1, House 2, and House 3",
        dashData,
    );

    if (!isPoll) destroyCharts();
    const t = dashData.totals;
    const main = document.getElementById("mainContent");

    if (!isPoll) {
        main.innerHTML = `
            ${buildDataSourceBanner(dashData)}

            <section class="kpi-grid">
                <div class="kpi-card">
                    <span class="kpi-label">Total Active Power</span>
                    <strong class="kpi-value mono">${fmtNum(t.total_power_w, 1)} W</strong>
                    <span class="kpi-sub">Across all ${t.house_count} monitored houses</span>
                </div>
                <div class="kpi-card kpi-indigo">
                    <span class="kpi-label">Monthly Consumption</span>
                    <strong class="kpi-value mono">${fmtNum(t.monthly_energy_kwh, 2)} kWh</strong>
                    <span class="kpi-sub">Today: ${fmtNum(t.daily_energy_kwh, 2)} kWh · 7d: ${fmtNum(t.weekly_energy_kwh, 2)} kWh</span>
                </div>
                <div class="kpi-card kpi-green">
                    <span class="kpi-label">Total Estimated Monthly Bill</span>
                    <strong class="kpi-value mono">₹${fmtNum(t.estimated_monthly_bill, 2)}</strong>
                    <span class="kpi-sub">@ ₹${fmtNum(dashData.tariff_per_kwh, 2)} / kWh (Estimated)</span>
                </div>
                <div class="kpi-card ${t.alert_count > 0 ? "kpi-red" : "kpi-green"}">
                    <span class="kpi-label">System Health &amp; Alerts</span>
                    <strong class="kpi-value">${t.online_count} / ${t.house_count} Connected</strong>
                    <span class="kpi-sub">${t.alert_count > 0 ? `${t.alert_count} house(s) exceeding alert threshold` : "All meters within normal limits"}</span>
                </div>
            </section>

            <section class="panel">
                <div class="panel-header">
                    <div>
                        <h2>House-Wise Live Telemetry (House 1 | House 2 | House 3)</h2>
                        <p>PZEM-004T electrical parameters, connection status, and estimated bills per house.</p>
                    </div>
                    <div class="actions-row">
                        <button type="button" id="btnAdminSimulateTick" class="btn btn-secondary btn-sm">
                            + Simulate Sample Reading
                        </button>
                        <button type="button" id="btnJumpHouseMgmt" class="btn btn-primary btn-sm">
                            Manage Assignments
                        </button>
                    </div>
                </div>
                <div class="houses-grid" id="adminHousesCardsWrap">
                    ${dashData.houses.map(h => renderHouseCardHtml(h)).join("")}
                </div>
            </section>

            <section class="charts-2col">
                <article class="panel">
                    <div class="panel-header">
                        <div>
                            <h3>Overall Consumption Trend (kWh)</h3>
                            <p>${esc(analyticsData.period_label)}</p>
                        </div>
                        <div class="period-tabs" id="adminDashPeriodTabs">
                            <button type="button" class="period-tab ${STATE.analyticsPeriod === "daily" ? "active" : ""}" data-period="daily">Daily</button>
                            <button type="button" class="period-tab ${STATE.analyticsPeriod === "weekly" ? "active" : ""}" data-period="weekly">Weekly</button>
                            <button type="button" class="period-tab ${STATE.analyticsPeriod === "current_month" ? "active" : ""}" data-period="current_month">Monthly</button>
                        </div>
                    </div>
                    <div class="chart-box">
                        <canvas id="adminTrendChart"></canvas>
                    </div>
                </article>

                <article class="panel">
                    <div class="panel-header">
                        <div>
                            <h3>House-Wise Consumption Comparison</h3>
                            <p>Monthly kWh consumption across House 1, House 2, and House 3</p>
                        </div>
                    </div>
                    <div class="chart-box">
                        <canvas id="adminCompareChart"></canvas>
                    </div>
                </article>
            </section>
        `;

        document.getElementById("btnAdminSimulateTick")?.addEventListener("click", async () => {
            await apiFetch("/api/admin/simulate-tick", { method: "POST" });
            showToast("Generated new sample reading tick (marked as sample data).", "success");
            await renderAdminDashboard(false);
        });
        document.getElementById("btnJumpHouseMgmt")?.addEventListener("click", () => navigateTo("admin/house-management"));
        document.querySelectorAll("#adminDashPeriodTabs .period-tab").forEach(tab => {
            tab.addEventListener("click", async () => {
                STATE.analyticsPeriod = tab.dataset.period;
                await renderAdminDashboard(false);
            });
        });
    } else {
        destroyCharts();
        const wrap = document.getElementById("adminHousesCardsWrap");
        if (wrap) wrap.innerHTML = dashData.houses.map(h => renderHouseCardHtml(h)).join("");
    }

    const lineColors = ["#2563eb", "#0ea5e9", "#16a34a"];
    renderLineChart(
        "adminTrendChart",
        analyticsData.labels,
        analyticsData.series.map((s, idx) => ({
            label: s.house_name,
            data: s.energy_kwh,
            color: lineColors[idx % lineColors.length],
        })),
    );
    renderBarChart("adminCompareChart", dashData.houses.map(h => `House ${h.id}`), [
        {
            label: "Monthly Energy (kWh)",
            data: dashData.houses.map(h => h.stats.monthly_kwh),
            colors: ["#2563eb", "#3b82f6", "#16a34a"],
        },
    ]);
}

// =========================================================
// OWNER DASHBOARD (ONLY HOUSE 1 & HOUSE 2)
// =========================================================

async function renderOwnerDashboard(isPoll) {
    const [dashData, analyticsData] = await Promise.all([
        apiFetch("/api/dashboard"),
        apiFetch(`/api/analytics?period=${encodeURIComponent(STATE.analyticsPeriod)}`),
    ]);

    updateTopbarMeta(
        "Owner Dashboard",
        `Monitoring your ${dashData.houses.length} assigned properties`,
        dashData,
    );

    if (!isPoll) destroyCharts();
    const t = dashData.totals;
    const main = document.getElementById("mainContent");

    if (!isPoll) {
        main.innerHTML = `
            ${buildDataSourceBanner(dashData)}

            <section class="kpi-grid">
                <div class="kpi-card">
                    <span class="kpi-label">Combined Active Power</span>
                    <strong class="kpi-value mono">${fmtNum(t.total_power_w, 1)} W</strong>
                    <span class="kpi-sub">Across your ${t.house_count} assigned houses</span>
                </div>
                <div class="kpi-card kpi-indigo">
                    <span class="kpi-label">Combined Monthly Usage</span>
                    <strong class="kpi-value mono">${fmtNum(t.monthly_energy_kwh, 2)} kWh</strong>
                    <span class="kpi-sub">Today: ${fmtNum(t.daily_energy_kwh, 2)} kWh · 7d: ${fmtNum(t.weekly_energy_kwh, 2)} kWh</span>
                </div>
                <div class="kpi-card kpi-green">
                    <span class="kpi-label">Combined Estimated Bill</span>
                    <strong class="kpi-value mono">₹${fmtNum(t.estimated_monthly_bill, 2)}</strong>
                    <span class="kpi-sub">@ ₹${fmtNum(dashData.tariff_per_kwh, 2)} / kWh (Estimated)</span>
                </div>
                <div class="kpi-card ${t.alert_count > 0 ? "kpi-red" : "kpi-green"}">
                    <span class="kpi-label">Property Meter Status</span>
                    <strong class="kpi-value">${t.online_count} / ${t.house_count} Connected</strong>
                    <span class="kpi-sub">${t.alert_count > 0 ? `${t.alert_count} property has a threshold alert` : "Normal electrical operation"}</span>
                </div>
            </section>

            <section class="panel">
                <div class="panel-header">
                    <div>
                        <h2>Assigned Property Cards &amp; Individual Consumption Graphs</h2>
                        <p>Strict owner isolation: only houses assigned to your account are accessible.</p>
                    </div>
                </div>
                <div class="houses-grid" id="ownerHousesWrap">
                    ${dashData.houses.map(h => renderHouseCardHtml(h, { showMiniChart: true })).join("")}
                </div>
            </section>

            <section class="charts-2col">
                <article class="panel">
                    <div class="panel-header">
                        <div>
                            <h3>Two-House Consumption Trend (kWh)</h3>
                            <p>${esc(analyticsData.period_label)}</p>
                        </div>
                        <div class="period-tabs" id="ownerDashPeriodTabs">
                            <button type="button" class="period-tab ${STATE.analyticsPeriod === "daily" ? "active" : ""}" data-period="daily">Daily</button>
                            <button type="button" class="period-tab ${STATE.analyticsPeriod === "weekly" ? "active" : ""}" data-period="weekly">Weekly</button>
                            <button type="button" class="period-tab ${STATE.analyticsPeriod === "current_month" ? "active" : ""}" data-period="current_month">Monthly</button>
                        </div>
                    </div>
                    <div class="chart-box">
                        <canvas id="ownerTrendChart"></canvas>
                    </div>
                </article>

                <article class="panel">
                    <div class="panel-header">
                        <div>
                            <h3>House-Wise Comparison</h3>
                            <p>Monthly energy share across your assigned houses</p>
                        </div>
                    </div>
                    <div class="chart-box">
                        <canvas id="ownerCompareChart"></canvas>
                    </div>
                </article>
            </section>
        `;

        document.querySelectorAll("#ownerDashPeriodTabs .period-tab").forEach(tab => {
            tab.addEventListener("click", async () => {
                STATE.analyticsPeriod = tab.dataset.period;
                await renderOwnerDashboard(false);
            });
        });
    } else {
        destroyCharts();
        const wrap = document.getElementById("ownerHousesWrap");
        if (wrap) wrap.innerHTML = dashData.houses.map(h => renderHouseCardHtml(h, { showMiniChart: true })).join("");
    }

    // Individual mini-chart inside each Owner house card
    const colors = ["#2563eb", "#0ea5e9", "#16a34a"];
    analyticsData.series.forEach((s, idx) => {
        renderLineChart(`houseMiniChart-${s.house_id}`, analyticsData.labels, [
            { label: "Energy (kWh)", data: s.energy_kwh, color: colors[idx % colors.length] },
        ]);
    });

    renderLineChart(
        "ownerTrendChart",
        analyticsData.labels,
        analyticsData.series.map((s, idx) => ({
            label: s.house_name,
            data: s.energy_kwh,
            color: colors[idx % colors.length],
        })),
    );
    renderBarChart("ownerCompareChart", dashData.houses.map(h => h.house_name), [
        {
            label: "Monthly Energy (kWh)",
            data: dashData.houses.map(h => h.stats.monthly_kwh),
            colors: ["#2563eb", "#0ea5e9"],
        },
    ]);
}

// =========================================================
// TENANT / RENTAL PERSON DASHBOARD (SINGLE HOUSE ONLY)
// =========================================================

async function renderTenantDashboard(isPoll) {
    const [dashData, analyticsData] = await Promise.all([
        apiFetch("/api/dashboard"),
        apiFetch(`/api/analytics?period=${encodeURIComponent(STATE.analyticsPeriod)}`),
    ]);

    const house = dashData.houses[0];
    updateTopbarMeta(
        "My Electricity Dashboard",
        house ? `${house.house_name} (${house.house_number})` : "No house assigned",
        dashData,
    );

    if (!isPoll) destroyCharts();
    const main = document.getElementById("mainContent");

    if (!house) {
        main.innerHTML = `<div class="alert-banner alert-amber">No house is currently assigned to your account. Contact the administrator.</div>`;
        return;
    }

    const latest = house.latest;
    const isAlert = house.alert_status === "alert";

    if (!isPoll) {
        main.innerHTML = `
            ${buildDataSourceBanner(dashData)}

            <section class="kpi-grid">
                <div class="kpi-card">
                    <span class="kpi-label">Live Power Load</span>
                    <strong class="kpi-value mono">${fmtNum(latest.power, 1)} W</strong>
                    <span class="kpi-sub">Instantaneous demand on your meter</span>
                </div>
                <div class="kpi-card kpi-indigo">
                    <span class="kpi-label">Today's Consumption</span>
                    <strong class="kpi-value mono">${fmtNum(house.stats.daily_kwh, 2)} kWh</strong>
                    <span class="kpi-sub">Weekly: ${fmtNum(house.stats.weekly_kwh, 2)} kWh</span>
                </div>
                <div class="kpi-card kpi-green">
                    <span class="kpi-label">Monthly Usage</span>
                    <strong class="kpi-value mono">${fmtNum(house.stats.monthly_kwh, 2)} kWh</strong>
                    <span class="kpi-sub">Meter Total: ${fmtNum(latest.energy, 2)} kWh</span>
                </div>
                <div class="kpi-card ${isAlert ? "kpi-red" : "kpi-green"}">
                    <span class="kpi-label">Estimated Monthly Bill</span>
                    <strong class="kpi-value mono">₹${fmtNum(house.stats.monthly_bill, 2)}</strong>
                    <span class="kpi-sub">@ ₹${fmtNum(dashData.tariff_per_kwh, 2)} / kWh (Estimated)</span>
                </div>
            </section>

            <section class="charts-2col">
                <div>${renderHouseCardHtml(house)}</div>
                <article class="panel">
                    <div class="panel-header">
                        <div>
                            <h3>My Consumption Graph (kWh)</h3>
                            <p>${esc(analyticsData.period_label)}</p>
                        </div>
                        <div class="period-tabs" id="tenantDashPeriodTabs">
                            <button type="button" class="period-tab ${STATE.analyticsPeriod === "daily" ? "active" : ""}" data-period="daily">Daily</button>
                            <button type="button" class="period-tab ${STATE.analyticsPeriod === "weekly" ? "active" : ""}" data-period="weekly">Weekly</button>
                            <button type="button" class="period-tab ${STATE.analyticsPeriod === "current_month" ? "active" : ""}" data-period="current_month">Monthly</button>
                        </div>
                    </div>
                    <div class="chart-box">
                        <canvas id="tenantUsageChart"></canvas>
                    </div>
                </article>
            </section>
        `;

        document.querySelectorAll("#tenantDashPeriodTabs .period-tab").forEach(tab => {
            tab.addEventListener("click", async () => {
                STATE.analyticsPeriod = tab.dataset.period;
                await renderTenantDashboard(false);
            });
        });
    } else {
        destroyCharts();
    }

    const s = analyticsData.series[0];
    if (s) {
        renderLineChart("tenantUsageChart", analyticsData.labels, [
            { label: `${house.house_name} (kWh)`, data: s.energy_kwh, color: "#2563eb" },
        ]);
    }
}

// =========================================================
// SHARED SCOPED SUB-VIEWS (HOUSES, MONITORING, ANALYTICS, BILLING)
// =========================================================

async function renderHousesOverview(title, subtitle) {
    const dashData = await apiFetch("/api/dashboard");
    updateTopbarMeta(title, subtitle, dashData);
    destroyCharts();

    const main = document.getElementById("mainContent");
    main.innerHTML = `
        ${buildDataSourceBanner(dashData)}
        <section class="houses-grid">
            ${dashData.houses.map(h => renderHouseCardHtml(h, { showMiniChart: true })).join("")}
        </section>
    `;

    const analyticsData = await apiFetch("/api/analytics?period=weekly");
    const colors = ["#2563eb", "#0ea5e9", "#16a34a"];
    analyticsData.series.forEach((s, idx) => {
        renderLineChart(`houseMiniChart-${s.house_id}`, analyticsData.labels, [
            { label: "Weekly kWh", data: s.energy_kwh, color: colors[idx % colors.length] },
        ]);
    });
}

async function renderMonitoringView(title, subtitle) {
    const dashData = await apiFetch("/api/dashboard");
    updateTopbarMeta(title, subtitle, dashData);
    destroyCharts();

    const firstHouseId = dashData.houses[0]?.id;
    let historyRows = [];
    let selectedHouseId = firstHouseId;
    if (firstHouseId) {
        const hist = await apiFetch(`/api/houses/${firstHouseId}/readings?limit=15`);
        historyRows = hist.data || [];
    }

    const main = document.getElementById("mainContent");
    main.innerHTML = `
        ${buildDataSourceBanner(dashData)}

        <section class="panel">
            <div class="panel-header">
                <div>
                    <h2>Live PZEM-004T Parameters</h2>
                    <p>Real-time electrical parameters across your permitted meters.</p>
                </div>
            </div>
            <div class="table-wrap">
                <table class="data-table">
                    <thead>
                        <tr>
                            <th>House</th>
                            <th>Status</th>
                            <th>Voltage</th>
                            <th>Current</th>
                            <th>Active Power</th>
                            <th>Total Energy</th>
                            <th>Frequency</th>
                            <th>PF</th>
                            <th>Source</th>
                            <th>Last Updated</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${dashData.houses.map(h => `
                            <tr>
                                <td><strong>${esc(h.house_name)}</strong><br><small class="muted-text">${esc(h.device_id)}</small></td>
                                <td><span class="pill ${h.alert_status === "alert" ? "pill-red" : "pill-green"}">${h.alert_status === "alert" ? "Alert" : "Normal"}</span></td>
                                <td class="mono">${fmtNum(h.latest.voltage, 1)} V</td>
                                <td class="mono">${fmtNum(h.latest.current, 2)} A</td>
                                <td class="mono"><strong>${fmtNum(h.latest.power, 1)} W</strong></td>
                                <td class="mono">${fmtNum(h.latest.energy, 3)} kWh</td>
                                <td class="mono">${fmtNum(h.latest.frequency, 2)} Hz</td>
                                <td class="mono">${fmtNum(h.latest.pf, 2)}</td>
                                <td><span class="pill ${h.latest.source === "esp32" ? "pill-green" : "pill-amber"}">${esc(h.latest.source)}</span></td>
                                <td>${esc(fmtTime(h.latest.timestamp))}</td>
                            </tr>
                        `).join("")}
                    </tbody>
                </table>
            </div>
        </section>

        <section class="panel">
            <div class="panel-header">
                <div>
                    <h3>Recent Meter Reading Log</h3>
                    <p>Inspect stored readings for an authorized house.</p>
                </div>
                ${dashData.houses.length > 1 ? `
                    <select id="monitoringHouseSelect" style="padding:7px 12px;border:1px solid var(--border-strong);border-radius:8px;">
                        ${dashData.houses.map(h => `<option value="${h.id}">${esc(h.house_name)}</option>`).join("")}
                    </select>
                ` : ""}
            </div>
            <div class="table-wrap" id="monitoringReadingsTableWrap">
                ${buildReadingsTableHtml(historyRows)}
            </div>
        </section>

        ${STATE.user.role === "admin" ? `
            <section class="panel">
                <div class="panel-header">
                    <div>
                        <h3>ESP32-WROOM-32 Wi-Fi API Integration</h3>
                        <p>Send hardware PZEM-004T readings directly from ESP32 via HTTP POST.</p>
                    </div>
                </div>
                <pre class="code-block">POST /api/energy/{house_id}
Headers:
  Content-Type: application/json
  X-API-Key: &lt;configured in Settings&gt;

Body:
{
  "voltage": 231.4,
  "current": 4.25,
  "power": 942.5,
  "energy": 189.420,
  "frequency": 50.0,
  "pf": 0.96
}</pre>
            </section>
        ` : ""}
    `;

    const sel = document.getElementById("monitoringHouseSelect");
    if (sel) {
        sel.value = String(selectedHouseId);
        sel.addEventListener("change", async () => {
            const hist = await apiFetch(`/api/houses/${sel.value}/readings?limit=15`);
            document.getElementById("monitoringReadingsTableWrap").innerHTML = buildReadingsTableHtml(hist.data || []);
        });
    }
}

function buildReadingsTableHtml(rows) {
    if (!rows.length) return `<p class="muted-text">No readings recorded yet.</p>`;
    return `
        <table class="data-table">
            <thead>
                <tr>
                    <th>ID</th>
                    <th>Timestamp</th>
                    <th>Voltage</th>
                    <th>Current</th>
                    <th>Power</th>
                    <th>Energy</th>
                    <th>Freq</th>
                    <th>PF</th>
                    <th>Source</th>
                </tr>
            </thead>
            <tbody>
                ${rows.map(r => `
                    <tr>
                        <td class="mono">#${r.id}</td>
                        <td>${esc(fmtTime(r.timestamp))}</td>
                        <td class="mono">${fmtNum(r.voltage, 1)} V</td>
                        <td class="mono">${fmtNum(r.current, 2)} A</td>
                        <td class="mono">${fmtNum(r.power, 1)} W</td>
                        <td class="mono">${fmtNum(r.energy, 3)} kWh</td>
                        <td class="mono">${fmtNum(r.frequency, 2)} Hz</td>
                        <td class="mono">${fmtNum(r.pf, 2)}</td>
                        <td><span class="pill ${r.source === "esp32" ? "pill-green" : "pill-amber"}">${esc(r.source)}</span></td>
                    </tr>
                `).join("")}
            </tbody>
        </table>
    `;
}

async function renderAnalyticsView(title, subtitle) {
    const [dashData, analyticsData] = await Promise.all([
        apiFetch("/api/dashboard"),
        apiFetch(`/api/analytics?period=${encodeURIComponent(STATE.analyticsPeriod)}`),
    ]);
    updateTopbarMeta(title, subtitle, dashData);
    destroyCharts();

    const main = document.getElementById("mainContent");
    main.innerHTML = `
        ${buildDataSourceBanner(dashData)}

        <section class="panel">
            <div class="panel-header">
                <div>
                    <h2>Consumption Statistics (${esc(analyticsData.period_label)})</h2>
                    <p>Energy consumed, power demand, and estimated bill across permitted houses.</p>
                </div>
                <div class="period-tabs" id="analyticsPeriodTabs">
                    <button type="button" class="period-tab ${STATE.analyticsPeriod === "daily" ? "active" : ""}" data-period="daily">Daily</button>
                    <button type="button" class="period-tab ${STATE.analyticsPeriod === "weekly" ? "active" : ""}" data-period="weekly">Weekly</button>
                    <button type="button" class="period-tab ${STATE.analyticsPeriod === "current_month" ? "active" : ""}" data-period="current_month">Current Month</button>
                    <button type="button" class="period-tab ${STATE.analyticsPeriod === "previous_month" ? "active" : ""}" data-period="previous_month">Previous Month</button>
                </div>
            </div>

            <div class="charts-2col">
                <div class="chart-box"><canvas id="analyticsLineChart"></canvas></div>
                <div class="chart-box"><canvas id="analyticsPowerChart"></canvas></div>
            </div>
        </section>

        <section class="panel">
            <div class="panel-header">
                <div>
                    <h3>Period Summary Table</h3>
                    <p>Calculated directly from stored SQLite energy readings.</p>
                </div>
            </div>
            <div class="table-wrap">
                <table class="data-table">
                    <thead>
                        <tr>
                            <th>House</th>
                            <th>Energy Consumed</th>
                            <th>Average Power</th>
                            <th>Peak Power</th>
                            <th>Average Voltage</th>
                            <th>Avg PF</th>
                            <th>Estimated Bill</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${analyticsData.houses_summary.map(row => `
                            <tr>
                                <td><strong>${esc(row.house_name)}</strong> (${esc(row.house_number)})</td>
                                <td class="mono"><strong>${fmtNum(row.energy_kwh, 3)} kWh</strong></td>
                                <td class="mono">${fmtNum(row.avg_power_w, 1)} W</td>
                                <td class="mono">${fmtNum(row.peak_power_w, 1)} W</td>
                                <td class="mono">${fmtNum(row.avg_voltage_v, 1)} V</td>
                                <td class="mono">${fmtNum(row.avg_pf, 2)}</td>
                                <td class="mono"><strong>₹${fmtNum(row.estimated_bill, 2)}</strong></td>
                            </tr>
                        `).join("")}
                    </tbody>
                </table>
            </div>
        </section>
    `;

    document.querySelectorAll("#analyticsPeriodTabs .period-tab").forEach(tab => {
        tab.addEventListener("click", async () => {
            STATE.analyticsPeriod = tab.dataset.period;
            await renderAnalyticsView(title, subtitle);
        });
    });

    const colors = ["#2563eb", "#0ea5e9", "#16a34a"];
    renderLineChart(
        "analyticsLineChart",
        analyticsData.labels,
        analyticsData.series.map((s, idx) => ({
            label: `${s.house_name} (kWh)`,
            data: s.energy_kwh,
            color: colors[idx % colors.length],
        })),
    );
    renderBarChart(
        "analyticsPowerChart",
        analyticsData.labels,
        analyticsData.series.map((s, idx) => ({
            label: `${s.house_name} Avg W`,
            data: s.avg_power_w,
            color: colors[idx % colors.length],
        })),
    );
}

async function renderBillingView(title, subtitle, isAdmin) {
    const [dashData, billingData] = await Promise.all([
        apiFetch("/api/dashboard"),
        apiFetch(`/api/billing?period=${encodeURIComponent(STATE.billingPeriod)}`),
    ]);
    updateTopbarMeta(title, subtitle, dashData);
    destroyCharts();

    const main = document.getElementById("mainContent");
    main.innerHTML = `
        <div class="alert-banner alert-blue">
            <strong>Estimated Electricity Bill Notice:</strong> ${esc(billingData.disclaimer)}
        </div>

        <section class="kpi-grid">
            <div class="kpi-card">
                <span class="kpi-label">Billing Period</span>
                <strong class="kpi-value">${esc(billingData.period_label)}</strong>
                <span class="kpi-sub">Scoped to ${billingData.houses.length} house(s)</span>
            </div>
            <div class="kpi-card kpi-indigo">
                <span class="kpi-label">Total Units Consumed</span>
                <strong class="kpi-value mono">${fmtNum(billingData.total_units_kwh, 3)} kWh</strong>
                <span class="kpi-sub">Sum of permitted houses</span>
            </div>
            <div class="kpi-card">
                <span class="kpi-label">Configured Tariff Rate</span>
                <strong class="kpi-value mono">₹${fmtNum(billingData.tariff_per_kwh, 2)} / kWh</strong>
                <span class="kpi-sub">${isAdmin ? "Configurable in Admin Settings" : "Set by Administrator"}</span>
            </div>
            <div class="kpi-card kpi-green">
                <span class="kpi-label">Estimated Total Bill</span>
                <strong class="kpi-value mono">₹${fmtNum(billingData.total_estimated_amount, 2)}</strong>
                <span class="kpi-sub">Units × Tariff (Estimated)</span>
            </div>
        </section>

        <section class="panel">
            <div class="panel-header">
                <div>
                    <h2>House-Wise Bill Breakdown</h2>
                    <p>Units Consumed (kWh) × Rate per Unit (₹/kWh) = Estimated Bill</p>
                </div>
                <div class="actions-row">
                    <div class="period-tabs" id="billingPeriodTabs">
                        <button type="button" class="period-tab ${STATE.billingPeriod === "daily" ? "active" : ""}" data-period="daily">Daily</button>
                        <button type="button" class="period-tab ${STATE.billingPeriod === "weekly" ? "active" : ""}" data-period="weekly">Weekly</button>
                        <button type="button" class="period-tab ${STATE.billingPeriod === "current_month" ? "active" : ""}" data-period="current_month">Current Month</button>
                        <button type="button" class="period-tab ${STATE.billingPeriod === "previous_month" ? "active" : ""}" data-period="previous_month">Previous Month</button>
                    </div>
                    <button type="button" id="btnExportBillCsv" class="btn btn-secondary btn-sm">Download CSV</button>
                    <button type="button" id="btnPrintBill" class="btn btn-secondary btn-sm">Print Statement</button>
                    ${isAdmin ? `<button type="button" id="btnSnapshotBills" class="btn btn-primary btn-sm">Save Billing Snapshot</button>` : ""}
                </div>
            </div>

            <div class="table-wrap">
                <table class="data-table">
                    <thead>
                        <tr>
                            <th>House</th>
                            <th>Period</th>
                            <th>Units Consumed (kWh)</th>
                            <th>Rate / Unit (₹)</th>
                            <th>Estimated Bill (₹)</th>
                            <th>Status</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${billingData.houses.map(b => `
                            <tr>
                                <td><strong>${esc(b.house_name)}</strong> (${esc(b.house_number)})</td>
                                <td>${esc(b.billing_period)}</td>
                                <td class="mono">${fmtNum(b.units_consumed_kwh, 3)} kWh</td>
                                <td class="mono">₹${fmtNum(b.rate_per_unit, 2)}</td>
                                <td class="mono"><strong>₹${fmtNum(b.estimated_amount, 2)}</strong></td>
                                <td><span class="pill pill-amber">Estimated</span></td>
                            </tr>
                        `).join("")}
                    </tbody>
                </table>
            </div>
        </section>

        <section class="panel">
            <div class="panel-header">
                <div>
                    <h3>Stored Billing Statements</h3>
                    <p>Persisted billing ledger records for your accessible houses.</p>
                </div>
            </div>
            <div class="table-wrap">
                <table class="data-table">
                    <thead>
                        <tr>
                            <th>Bill ID</th>
                            <th>House</th>
                            <th>Period</th>
                            <th>Units (kWh)</th>
                            <th>Tariff (₹)</th>
                            <th>Amount (₹)</th>
                            <th>Status</th>
                            ${isAdmin ? "<th>Action</th>" : ""}
                        </tr>
                    </thead>
                    <tbody>
                        ${billingData.history.length ? billingData.history.map(item => `
                            <tr>
                                <td class="mono">#${item.id}</td>
                                <td>${esc(item.house_name)}</td>
                                <td>${esc(item.billing_period)}</td>
                                <td class="mono">${fmtNum(item.energy_consumed, 3)}</td>
                                <td class="mono">₹${fmtNum(item.tariff, 2)}</td>
                                <td class="mono"><strong>₹${fmtNum(item.total_amount, 2)}</strong></td>
                                <td><span class="pill ${item.status === "paid" ? "pill-green" : item.status === "generated" ? "pill-blue" : "pill-amber"}">${esc(item.status)}</span></td>
                                ${isAdmin ? `
                                    <td>
                                        <select class="bill-status-select" data-bill-id="${item.id}" style="padding:4px 8px;border:1px solid var(--border-strong);border-radius:6px;">
                                            <option value="estimated" ${item.status === "estimated" ? "selected" : ""}>estimated</option>
                                            <option value="generated" ${item.status === "generated" ? "selected" : ""}>generated</option>
                                            <option value="paid" ${item.status === "paid" ? "selected" : ""}>paid</option>
                                        </select>
                                    </td>
                                ` : ""}
                            </tr>
                        `).join("") : `<tr><td colspan="${isAdmin ? 8 : 7}" class="muted-text">No billing statements recorded yet.</td></tr>`}
                    </tbody>
                </table>
            </div>
        </section>
    `;

    document.querySelectorAll("#billingPeriodTabs .period-tab").forEach(tab => {
        tab.addEventListener("click", async () => {
            STATE.billingPeriod = tab.dataset.period;
            await renderBillingView(title, subtitle, isAdmin);
        });
    });

    document.getElementById("btnPrintBill")?.addEventListener("click", () => window.print());
    document.getElementById("btnExportBillCsv")?.addEventListener("click", () => {
        const headers = ["House", "Number", "Period", "Units_kWh", "Rate_INR", "Estimated_Amount_INR", "Note"];
        const lines = [headers.join(",")];
        billingData.houses.forEach(b => {
            lines.push([
                `"${b.house_name}"`,
                `"${b.house_number}"`,
                `"${b.billing_period}"`,
                b.units_consumed_kwh,
                b.rate_per_unit,
                b.estimated_amount,
                `"Estimated"`,
            ].join(","));
        });
        const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `voltguard-bill-${STATE.billingPeriod}.csv`;
        a.click();
        URL.revokeObjectURL(url);
    });

    document.getElementById("btnSnapshotBills")?.addEventListener("click", async () => {
        await apiFetch("/api/billing/generate", {
            method: "POST",
            body: JSON.stringify({
                billing_period: billingData.period_label,
                period_scope: STATE.billingPeriod,
                status: "generated",
            }),
        });
        showToast("Billing snapshot saved for all houses.", "success");
        await renderBillingView(title, subtitle, isAdmin);
    });

    document.querySelectorAll(".bill-status-select").forEach(sel => {
        sel.addEventListener("change", async () => {
            await apiFetch(`/api/billing/${sel.dataset.billId}/status?status_value=${encodeURIComponent(sel.value)}`, {
                method: "PATCH",
            });
            showToast("Billing status updated.", "success");
            await renderBillingView(title, subtitle, isAdmin);
        });
    });
}

// =========================================================
// ADMIN MANAGEMENT VIEWS (USERS, HOUSES, SETTINGS)
// =========================================================

async function renderAdminUsersView() {
    const [dashData, usersData, resetsData, housesData] = await Promise.all([
        apiFetch("/api/dashboard"),
        apiFetch("/api/admin/users"),
        apiFetch("/api/admin/password-resets"),
        apiFetch("/api/admin/houses"),
    ]);

    STATE.adminData.users = usersData.users;
    STATE.adminData.houses = housesData.houses;
    STATE.adminData.resets = resetsData.requests;

    updateTopbarMeta("User Management", "Create accounts, assign roles, reset passwords, and manage access.", dashData);
    destroyCharts();

    const main = document.getElementById("mainContent");
    main.innerHTML = `
        <section class="panel">
            <div class="panel-header">
                <div>
                    <h2>Registered Accounts (${usersData.users.length})</h2>
                    <p>Users cannot change their own roles. Roles and permissions are managed here.</p>
                </div>
                <button type="button" id="btnOpenCreateUser" class="btn btn-primary btn-sm">+ Create User</button>
            </div>

            <div class="table-wrap">
                <table class="data-table">
                    <thead>
                        <tr>
                            <th>ID</th>
                            <th>Username</th>
                            <th>Name &amp; Email</th>
                            <th>Role</th>
                            <th>Assigned Houses</th>
                            <th>Status</th>
                            <th>Actions</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${usersData.users.map(u => `
                            <tr>
                                <td class="mono">#${u.id}</td>
                                <td><strong>${esc(u.username)}</strong> ${u.is_demo ? `<span class="pill pill-amber">Demo</span>` : ""}</td>
                                <td><strong>${esc(u.name)}</strong><br><small class="muted-text">${esc(u.email)}</small></td>
                                <td><span class="role-tag role-${esc(u.role)}">${esc(u.role)}</span></td>
                                <td>${u.assigned_house_ids.length ? u.assigned_house_ids.map(id => `<span class="pill pill-blue">House ${id}</span>`).join(" ") : `<span class="muted-text">None</span>`}</td>
                                <td><span class="pill ${u.is_active ? "pill-green" : "pill-red"}">${u.is_active ? "Active" : "Disabled"}</span></td>
                                <td>
                                    <div class="actions-row">
                                        <button type="button" class="btn btn-secondary btn-sm btn-edit-user" data-uid="${u.id}">Edit</button>
                                        <button type="button" class="btn btn-secondary btn-sm btn-reset-pwd" data-uid="${u.id}">Reset Password</button>
                                        ${u.id !== STATE.user.id ? `<button type="button" class="btn btn-danger-outline btn-sm btn-del-user" data-uid="${u.id}" data-uname="${esc(u.username)}">Delete</button>` : ""}
                                    </div>
                                </td>
                            </tr>
                        `).join("")}
                    </tbody>
                </table>
            </div>
        </section>

        <section class="panel">
            <div class="panel-header">
                <div>
                    <h3>Password Reset Requests</h3>
                    <p>Requests submitted via the login page Forgot Password option.</p>
                </div>
            </div>
            <div class="table-wrap">
                <table class="data-table">
                    <thead>
                        <tr>
                            <th>Request ID</th>
                            <th>Identifier Submitted</th>
                            <th>Matched User</th>
                            <th>Status</th>
                            <th>Requested At</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${resetsData.requests.length ? resetsData.requests.map(r => `
                            <tr>
                                <td class="mono">#${r.id}</td>
                                <td>${esc(r.identifier)}</td>
                                <td>${r.username ? `${esc(r.name)} (${esc(r.username)})` : `<span class="muted-text">Unmatched</span>`}</td>
                                <td><span class="pill ${r.status === "resolved" ? "pill-green" : "pill-amber"}">${esc(r.status)}</span></td>
                                <td>${esc(fmtTime(r.requested_at))}</td>
                            </tr>
                        `).join("") : `<tr><td colspan="5" class="muted-text">No password reset requests recorded.</td></tr>`}
                    </tbody>
                </table>
            </div>
        </section>
    `;

    document.getElementById("btnOpenCreateUser")?.addEventListener("click", () => openCreateUserModal(housesData.houses));
    document.querySelectorAll(".btn-edit-user").forEach(btn => {
        btn.addEventListener("click", () => {
            const u = STATE.adminData.users.find(x => x.id === Number(btn.dataset.uid));
            if (u) openEditUserModal(u);
        });
    });
    document.querySelectorAll(".btn-reset-pwd").forEach(btn => {
        btn.addEventListener("click", () => {
            const u = STATE.adminData.users.find(x => x.id === Number(btn.dataset.uid));
            if (u) openAdminResetPwdModal(u);
        });
    });
    document.querySelectorAll(".btn-del-user").forEach(btn => {
        btn.addEventListener("click", async () => {
            if (!window.confirm(`Delete user "${btn.dataset.uname}"?`)) return;
            try {
                await apiFetch(`/api/admin/users/${btn.dataset.uid}`, { method: "DELETE" });
                showToast("User deleted.", "success");
                await renderAdminUsersView();
            } catch (err) {
                showToast(err.message, "error");
            }
        });
    });
}

function openCreateUserModal(houses) {
    openModal("Create New User Account", `
        <form id="createUserForm">
            <div class="form-grid-2">
                <div class="form-group">
                    <label for="cuUsername">Username</label>
                    <input type="text" id="cuUsername" required placeholder="e.g. owner2">
                </div>
                <div class="form-group">
                    <label for="cuRole">Role</label>
                    <select id="cuRole">
                        <option value="tenant">Rental Person (Tenant)</option>
                        <option value="owner">House Owner</option>
                        <option value="admin">Admin</option>
                    </select>
                </div>
            </div>
            <div class="form-group">
                <label for="cuName">Full Name</label>
                <input type="text" id="cuName" required placeholder="Full Name">
            </div>
            <div class="form-group">
                <label for="cuEmail">Email Address</label>
                <input type="email" id="cuEmail" required placeholder="user@voltguard.local">
            </div>
            <div class="form-group">
                <label for="cuPassword">Initial Password (min 6 chars)</label>
                <input type="password" id="cuPassword" required minlength="6">
            </div>
            <div class="form-group">
                <label>Assign Houses</label>
                <div class="checkbox-grid">
                    ${houses.map(h => `
                        <label class="checkbox-chip">
                            <input type="checkbox" name="cuHouses" value="${h.id}">
                            <span>House ${h.id} (${esc(h.house_number)})</span>
                        </label>
                    `).join("")}
                </div>
            </div>
            <button type="submit" class="btn btn-primary btn-block">Create User</button>
        </form>
    `);

    document.getElementById("createUserForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        const houseIds = Array.from(document.querySelectorAll('input[name="cuHouses"]:checked')).map(cb => Number(cb.value));
        try {
            await apiFetch("/api/admin/users", {
                method: "POST",
                body: JSON.stringify({
                    username: document.getElementById("cuUsername").value.trim(),
                    name: document.getElementById("cuName").value.trim(),
                    email: document.getElementById("cuEmail").value.trim(),
                    password: document.getElementById("cuPassword").value,
                    role: document.getElementById("cuRole").value,
                    house_ids: houseIds,
                }),
            });
            closeModal();
            showToast("User created successfully.", "success");
            await renderAdminUsersView();
        } catch (err) {
            showToast(err.message, "error");
        }
    });
}

function openEditUserModal(u) {
    openModal(`Edit User: ${u.username}`, `
        <form id="editUserForm">
            <div class="form-group">
                <label for="euName">Full Name</label>
                <input type="text" id="euName" value="${esc(u.name)}" required>
            </div>
            <div class="form-group">
                <label for="euEmail">Email</label>
                <input type="email" id="euEmail" value="${esc(u.email)}" required>
            </div>
            <div class="form-grid-2">
                <div class="form-group">
                    <label for="euRole">Role</label>
                    <select id="euRole">
                        <option value="admin" ${u.role === "admin" ? "selected" : ""}>Admin</option>
                        <option value="owner" ${u.role === "owner" ? "selected" : ""}>House Owner</option>
                        <option value="tenant" ${u.role === "tenant" ? "selected" : ""}>Rental Person (Tenant)</option>
                    </select>
                </div>
                <div class="form-group">
                    <label for="euActive">Account Status</label>
                    <select id="euActive">
                        <option value="true" ${u.is_active ? "selected" : ""}>Active</option>
                        <option value="false" ${!u.is_active ? "selected" : ""}>Disabled</option>
                    </select>
                </div>
            </div>
            <button type="submit" class="btn btn-primary btn-block">Save User Changes</button>
        </form>
    `);

    document.getElementById("editUserForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
            await apiFetch(`/api/admin/users/${u.id}`, {
                method: "PUT",
                body: JSON.stringify({
                    name: document.getElementById("euName").value.trim(),
                    email: document.getElementById("euEmail").value.trim(),
                    role: document.getElementById("euRole").value,
                    is_active: document.getElementById("euActive").value === "true",
                }),
            });
            closeModal();
            showToast("User updated.", "success");
            await renderAdminUsersView();
        } catch (err) {
            showToast(err.message, "error");
        }
    });
}

function openAdminResetPwdModal(u) {
    openModal(`Reset Password: ${u.username}`, `
        <form id="adminResetPwdForm">
            <p class="muted-text" style="margin-bottom:12px;">Setting a new password will immediately invalidate any active sessions for this user.</p>
            <div class="form-group">
                <label for="arpNewPwd">New Password (min 6 chars)</label>
                <input type="password" id="arpNewPwd" required minlength="6">
            </div>
            <button type="submit" class="btn btn-primary btn-block">Update Password</button>
        </form>
    `);

    document.getElementById("adminResetPwdForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
            await apiFetch(`/api/admin/users/${u.id}/reset-password`, {
                method: "POST",
                body: JSON.stringify({ new_password: document.getElementById("arpNewPwd").value }),
            });
            closeModal();
            showToast(`Password reset for ${u.username}.`, "success");
            await renderAdminUsersView();
        } catch (err) {
            showToast(err.message, "error");
        }
    });
}

async function renderAdminHouseManagementView() {
    const [dashData, housesData, usersData] = await Promise.all([
        apiFetch("/api/dashboard"),
        apiFetch("/api/admin/houses"),
        apiFetch("/api/admin/users"),
    ]);

    updateTopbarMeta("House Management", "Configure houses, assign owners, and manage rental person access permissions.", dashData);
    destroyCharts();

    const owners = usersData.users.filter(u => u.role === "owner");
    const tenants = usersData.users.filter(u => u.role === "tenant");

    const main = document.getElementById("mainContent");
    main.innerHTML = `
        <section class="houses-grid">
            ${housesData.houses.map(h => `
                <article class="house-card">
                    <div class="house-card-top">
                        <div>
                            <span class="house-number-tag">HOUSE ${h.id} · ${esc(h.house_number)}</span>
                            <h3>${esc(h.house_name)}</h3>
                            <p class="house-card-sub">Device: ${esc(h.device_id)}</p>
                        </div>
                        <span class="pill pill-blue">Admin: Full</span>
                    </div>

                    <form class="house-assign-form" data-house-id="${h.id}">
                        <div class="form-grid-2">
                            <div class="form-group">
                                <label>House Name</label>
                                <input type="text" name="house_name" value="${esc(h.house_name)}" required>
                            </div>
                            <div class="form-group">
                                <label>Alert Threshold (W)</label>
                                <input type="number" name="threshold" value="${h.high_power_threshold_w}" min="100" step="50" required>
                            </div>
                        </div>

                        <div class="form-group">
                            <label>Assigned Owner</label>
                            <select name="owner_id">
                                <option value="">None (Admin &amp; Tenant Only)</option>
                                ${owners.map(o => `<option value="${o.id}" ${h.assigned_owner_id === o.id ? "selected" : ""}>${esc(o.name)} (${esc(o.username)})</option>`).join("")}
                            </select>
                        </div>

                        <div class="form-group">
                            <label>Assigned Rental Persons (Tenants)</label>
                            <div class="checkbox-grid">
                                ${tenants.map(t => `
                                    <label class="checkbox-chip">
                                        <input type="checkbox" name="tenant_ids" value="${t.id}" ${h.assigned_tenant_ids.includes(t.id) ? "checked" : ""}>
                                        <span>${esc(t.name)} (${esc(t.username)})</span>
                                    </label>
                                `).join("")}
                            </div>
                        </div>

                        <button type="submit" class="btn btn-primary btn-block">Save House &amp; Assignments</button>
                    </form>
                </article>
            `).join("")}
        </section>

        <section class="panel">
            <div class="panel-header">
                <div>
                    <h3>Active Role-Based Access Control Matrix</h3>
                    <p>Live summary of which accounts currently have backend permission for each house.</p>
                </div>
            </div>
            <div class="table-wrap">
                <table class="data-table">
                    <thead>
                        <tr>
                            <th>User</th>
                            <th>Role</th>
                            <th>House 1</th>
                            <th>House 2</th>
                            <th>House 3</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${usersData.users.map(u => `
                            <tr>
                                <td><strong>${esc(u.name)}</strong> (${esc(u.username)})</td>
                                <td><span class="role-tag role-${esc(u.role)}">${esc(u.role)}</span></td>
                                ${[1, 2, 3].map(hid => `
                                    <td>${u.assigned_house_ids.includes(hid) ? `<span class="pill pill-green">Allowed</span>` : `<span class="pill pill-grey">Denied</span>`}</td>
                                `).join("")}
                            </tr>
                        `).join("")}
                    </tbody>
                </table>
            </div>
        </section>
    `;

    document.querySelectorAll(".house-assign-form").forEach(form => {
        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            const hid = Number(form.dataset.houseId);
            const ownerVal = form.querySelector('select[name="owner_id"]').value;
            const tenantIds = Array.from(form.querySelectorAll('input[name="tenant_ids"]:checked')).map(cb => Number(cb.value));

            try {
                await apiFetch(`/api/admin/houses/${hid}`, {
                    method: "PUT",
                    body: JSON.stringify({
                        house_name: form.querySelector('input[name="house_name"]').value.trim(),
                        high_power_threshold_w: Number(form.querySelector('input[name="threshold"]').value),
                    }),
                });
                await apiFetch(`/api/admin/houses/${hid}/assignments`, {
                    method: "POST",
                    body: JSON.stringify({
                        owner_id: ownerVal ? Number(ownerVal) : null,
                        tenant_ids: tenantIds,
                    }),
                });
                showToast(`House ${hid} settings and permissions updated.`, "success");
                await renderAdminHouseManagementView();
            } catch (err) {
                showToast(err.message, "error");
            }
        });
    });
}

async function renderAdminSettingsView() {
    const [dashData, sysSettings] = await Promise.all([
        apiFetch("/api/dashboard"),
        apiFetch("/api/admin/settings"),
    ]);

    updateTopbarMeta("System Settings", "Configure electricity tariff (₹/kWh), alert limits, and ESP32 API authentication.", dashData);
    destroyCharts();

    const main = document.getElementById("mainContent");
    main.innerHTML = `
        <section class="charts-2col">
            <article class="panel">
                <div class="panel-header">
                    <div>
                        <h2>Tariff &amp; Alert Configuration</h2>
                        <p>Changes take effect immediately across billing calculations and alert indicators.</p>
                    </div>
                </div>
                <form id="adminSettingsForm">
                    <div class="form-grid-2">
                        <div class="form-group">
                            <label for="setTariff">Electricity Tariff (₹ / kWh)</label>
                            <input type="number" id="setTariff" step="0.1" min="0.5" max="100" value="${sysSettings.tariff_per_kwh}" required>
                        </div>
                        <div class="form-group">
                            <label for="setHighPower">High Power Alert Threshold (W)</label>
                            <input type="number" id="setHighPower" step="50" min="100" max="50000" value="${sysSettings.high_power_threshold_w}" required>
                        </div>
                    </div>
                    <div class="form-grid-3">
                        <div class="form-group">
                            <label for="setVMin">Min Voltage (V)</label>
                            <input type="number" id="setVMin" step="1" value="${sysSettings.alert_voltage_min}" required>
                        </div>
                        <div class="form-group">
                            <label for="setVMax">Max Voltage (V)</label>
                            <input type="number" id="setVMax" step="1" value="${sysSettings.alert_voltage_max}" required>
                        </div>
                        <div class="form-group">
                            <label for="setPfMin">Min Power Factor</label>
                            <input type="number" id="setPfMin" step="0.01" min="0.1" max="1" value="${sysSettings.alert_pf_min}" required>
                        </div>
                    </div>
                    <div class="form-group">
                        <label for="setEspKey">ESP32 Ingestion API Key (<code>X-API-Key</code>)</label>
                        <input type="text" id="setEspKey" minlength="8" value="${esc(sysSettings.esp32_api_key)}" required>
                    </div>
                    <button type="submit" class="btn btn-primary">Save Settings</button>
                </form>
            </article>

            <article class="panel">
                <div class="panel-header">
                    <div>
                        <h2>Security &amp; Demo Readiness</h2>
                        <p>Update your administrator password before production deployment.</p>
                    </div>
                </div>
                <p class="muted-text" style="margin-bottom:14px;">
                    All demonstration accounts ship with standard test passwords. Use the button below to change your password,
                    and manage all user passwords in User Management.
                </p>
                <button type="button" id="btnSettingsChangePwd" class="btn btn-secondary">Change My Password</button>
            </article>
        </section>
    `;

    document.getElementById("adminSettingsForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
            await apiFetch("/api/admin/settings", {
                method: "PUT",
                body: JSON.stringify({
                    tariff_per_kwh: Number(document.getElementById("setTariff").value),
                    high_power_threshold_w: Number(document.getElementById("setHighPower").value),
                    alert_voltage_min: Number(document.getElementById("setVMin").value),
                    alert_voltage_max: Number(document.getElementById("setVMax").value),
                    alert_pf_min: Number(document.getElementById("setPfMin").value),
                    esp32_api_key: document.getElementById("setEspKey").value.trim(),
                }),
            });
            showToast("System settings updated successfully.", "success");
            await renderAdminSettingsView();
        } catch (err) {
            showToast(err.message, "error");
        }
    });
    document.getElementById("btnSettingsChangePwd")?.addEventListener("click", openChangePasswordModal);
}

// =========================================================
// PASSWORD MODALS & EVENT BINDINGS
// =========================================================

function openForgotPasswordModal() {
    openModal("Forgot Password", `
        <form id="forgotPasswordForm">
            <p class="muted-text" style="margin-bottom:14px;">
                Enter your registered username or email. A password reset request will be logged for your administrator.
            </p>
            <div class="form-group">
                <label for="fpIdentifier">Username or Email</label>
                <input type="text" id="fpIdentifier" required placeholder="e.g. owner or tenant1@voltguard.local">
            </div>
            <div id="fpFeedback" class="alert-banner alert-blue" hidden></div>
            <button type="submit" class="btn btn-primary btn-block">Submit Reset Request</button>
        </form>
    `);

    document.getElementById("forgotPasswordForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        const ident = document.getElementById("fpIdentifier").value.trim();
        const fb = document.getElementById("fpFeedback");
        try {
            const res = await apiFetch("/api/auth/forgot-password", {
                method: "POST",
                body: JSON.stringify({ identifier: ident }),
            });
            fb.textContent = res.message;
            fb.hidden = false;
        } catch (err) {
            showToast(err.message, "error");
        }
    });
}

function openChangePasswordModal() {
    openModal("Change Password", `
        <form id="changePasswordForm">
            <div class="form-group">
                <label for="cpCurrent">Current Password</label>
                <input type="password" id="cpCurrent" required>
            </div>
            <div class="form-group">
                <label for="cpNew">New Password (minimum 6 characters)</label>
                <input type="password" id="cpNew" required minlength="6">
            </div>
            <button type="submit" class="btn btn-primary btn-block">Update Password</button>
        </form>
    `);

    document.getElementById("changePasswordForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
            await apiFetch("/api/auth/change-password", {
                method: "POST",
                body: JSON.stringify({
                    current_password: document.getElementById("cpCurrent").value,
                    new_password: document.getElementById("cpNew").value,
                }),
            });
            if (STATE.user) {
                STATE.user.must_change_password = false;
                document.getElementById("demoPasswordWarnBtn").hidden = true;
            }
            closeModal();
            showToast("Password updated successfully.", "success");
        } catch (err) {
            showToast(err.message, "error");
        }
    });
}

function bindStaticListeners() {
    document.getElementById("loginForm")?.addEventListener("submit", handleLoginSubmit);
    document.getElementById("btnOpenForgotModal")?.addEventListener("click", openForgotPasswordModal);
    document.getElementById("btnCloseModal")?.addEventListener("click", closeModal);
    document.getElementById("appModalBackdrop")?.addEventListener("click", (e) => {
        if (e.target.id === "appModalBackdrop") closeModal();
    });

    document.getElementById("toggleLoginPassword")?.addEventListener("click", () => {
        const input = document.getElementById("loginPassword");
        const btn = document.getElementById("toggleLoginPassword");
        const isPwd = input.type === "password";
        input.type = isPwd ? "text" : "password";
        btn.textContent = isPwd ? "Hide" : "Show";
    });

    document.querySelectorAll(".demo-fill-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            document.getElementById("loginIdentifier").value = btn.dataset.user;
            document.getElementById("loginPassword").value = btn.dataset.pass;
            document.getElementById("loginErrorBox").hidden = true;
        });
    });

    document.getElementById("btnSidebarLogout")?.addEventListener("click", handleLogout);
    document.getElementById("btnSidebarChangePassword")?.addEventListener("click", openChangePasswordModal);
    document.getElementById("demoPasswordWarnBtn")?.addEventListener("click", openChangePasswordModal);
    document.getElementById("btnRefreshData")?.addEventListener("click", () => renderCurrentRoute(false));

    document.getElementById("btnMobileMenu")?.addEventListener("click", () => {
        document.getElementById("appSidebar")?.classList.toggle("open");
        const overlay = document.getElementById("sidebarOverlay");
        if (overlay) overlay.hidden = !document.getElementById("appSidebar")?.classList.contains("open");
    });
    document.getElementById("sidebarOverlay")?.addEventListener("click", closeMobileSidebar);

    window.addEventListener("hashchange", () => {
        if (!STATE.user) return;
        const route = window.location.hash.replace(/^#/, "");
        if (route && route !== STATE.currentRoute) {
            navigateTo(route);
        }
    });
}

document.addEventListener("DOMContentLoaded", bootstrapApp);
