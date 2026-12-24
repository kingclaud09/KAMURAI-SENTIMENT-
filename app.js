let currentView = "weekly";
let dashboardData = null;

function formatSigned(val, suffix = "", decimals = 2) {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const num = Number(val);
  const sign = num > 0 ? "+" : "";
  return `${sign}${num.toFixed(decimals)}${suffix}`;
}

function formatNumber(val, decimals = 2) {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return Number(val).toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function arrowFor(dir) {
  if (dir === "up") return "▲";
  if (dir === "down") return "▼";
  return "◆";
}

function dirFromChange(val) {
  if (val > 0) return "up";
  if (val < 0) return "down";
  return "flat";
}

function buildSparkline(points, strokeColor) {
  if (!points || points.length < 2) return "";
  const vals = points.map((p) => p.value);
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const range = max - min || 1;
  const w = 240;
  const h = 44;
  const pad = 4;

  const coords = vals.map((v, i) => {
    const x = (i / (vals.length - 1)) * (w - pad * 2) + pad;
    const y = h - pad - ((v - min) / range) * (h - pad * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  return `
    <svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">
      <polyline
        fill="none"
        stroke="${strokeColor}"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
        points="${coords.join(" ")}"
      />
    </svg>
  `;
}

function renderPathStrip(points, decimals = 2) {
  if (!points || !points.length) return "";
  return `
    <div class="path-strip">
      ${points
        .map(
          (p) => `
        <div class="path-cell">
          <span class="p-lbl">${p.label || p.month}</span>
          <span class="p-val">${formatNumber(p.value, decimals)}</span>
        </div>
      `
        )
        .join("")}
    </div>
  `;
}

function renderDailyDrawer(id, dailyPath, decimals = 2) {
  if (!dailyPath || !dailyPath.length) return "";
  return `
    <button class="details-toggle" data-target="daily-${id}">Show Daily Path (Fridays bolded)</button>
    <div id="daily-${id}" class="daily-table-wrap">
      <table class="daily-table">
        <thead>
          <tr><th>Date</th><th>Close</th></tr>
        </thead>
        <tbody>
          ${dailyPath
            .slice()
            .reverse()
            .map(
              (r) => `
            <tr class="${r.is_friday ? "friday" : ""}">
              <td>${r.date}${r.is_friday ? " (Fri)" : ""}</td>
              <td>${formatNumber(r.value, decimals)}</td>
            </tr>
          `
            )
            .join("")}
        </tbody>
      </table>
    </div>
  `;
}

function renderIndices() {
  const grid = document.getElementById("indices-grid");
  const sub = document.getElementById("indices-subtitle");
  sub.textContent =
    currentView === "weekly"
      ? "Week-over-week growth & weekly path"
      : "Month-to-date growth & 6-month closes";

  const entries = Object.values(dashboardData.indices || {});
  grid.innerHTML = entries
    .map((idx) => {
      const changePct = currentView === "weekly" ? idx.wow_pct : idx.mtd_pct;
      const changeLabel = currentView === "weekly" ? "WoW" : "MTD";
      const dir = dirFromChange(changePct);
      const color =
        dir === "up" ? "var(--up)" : dir === "down" ? "var(--down)" : "var(--flat)";
      const points =
        currentView === "weekly" ? idx.weekly_path : idx.monthly_history;

      return `
        <article class="card">
          <div class="card-top">
            <div>
              <div class="card-title">${idx.name}</div>
              <div class="card-meta">${idx.ticker} · ${idx.latest_date}</div>
            </div>
            <span class="badge ${dir}">${arrowFor(dir)} ${formatSigned(changePct, "%")} ${changeLabel}</span>
          </div>
          <div class="stat-row">
            <div class="stat-value">${formatNumber(idx.latest, 2)}</div>
            <div class="stat-sub">Day: ${formatSigned(idx.day_pct, "%")}</div>
          </div>
          <div class="sparkline-wrap">${buildSparkline(points, color)}</div>
          ${renderPathStrip(points, 0)}
        </article>
      `;
    })
    .join("");
}

function renderIndicators() {
  const grid = document.getElementById("indicators-grid");
  const sub = document.getElementById("indicators-subtitle");
  sub.textContent =
    currentView === "weekly"
      ? "Weekly View — WoW growth & weekly path"
      : "Monthly View — Previous → Latest & 6-month history";

  const ind = dashboardData.indicators || {};
  const cards = [];

  // 1. ISM PMI
  if (ind.ism_pmi) {
    const d = ind.ism_pmi;
    const dir = d.direction || "flat";
    cards.push(`
      <article class="card">
        <div class="card-top">
          <div>
            <div class="card-title">${d.name}</div>
            <div class="card-meta">${d.frequency} · ${d.source}</div>
          </div>
          <span class="badge ${dir}">${arrowFor(dir)} ${formatSigned(d.change, " pts", 1)} MoM</span>
        </div>
        <div class="stat-row">
          <div class="stat-value">${formatNumber(d.latest, 1)}</div>
          <div class="stat-sub">Prev: ${formatNumber(d.previous, 1)} (${d.period_label || d.latest_date})</div>
        </div>
        <div class="path-strip">
          <div class="path-cell"><span class="p-lbl">Previous</span><span class="p-val">${formatNumber(d.previous, 1)}</span></div>
          <div class="path-cell"><span class="p-lbl">Latest</span><span class="p-val">${formatNumber(d.latest, 1)}</span></div>
          <div class="path-cell"><span class="p-lbl">Threshold</span><span class="p-val">50.0</span></div>
        </div>
        <p class="card-note">${d.note}</p>
      </article>
    `);
  }

  // 2. HY Credit Spread
  if (ind.hy_spread) {
    const d = ind.hy_spread;
    const chgBps = currentView === "weekly" ? d.wow_bps : d.mtd_bps;
    const chgLbl = currentView === "weekly" ? "WoW" : "MTD";
    // For HY spread, tightening (negative bps) is bullish/relaxed, widening (positive bps) is stress
    const badgeClass = chgBps < 0 ? "up" : chgBps > 0 ? "down" : "flat";
    const points = currentView === "weekly" ? d.weekly_path : d.monthly_history;
    cards.push(`
      <article class="card">
        <div class="card-top">
          <div>
            <div class="card-title">${d.name}</div>
            <div class="card-meta">${d.frequency} · ${d.source} · ${d.latest_date}</div>
          </div>
          <span class="badge ${d.warning_50bps ? "warn" : badgeClass}">
            ${arrowFor(dirFromChange(chgBps))} ${formatSigned(chgBps, " bps", 1)} ${chgLbl}
          </span>
        </div>
        <div class="stat-row">
          <div class="stat-value">${formatNumber(d.latest, 2)}%</div>
          <div class="stat-sub">Prev Month: ${formatNumber(d.prev_month_close, 2)}%</div>
        </div>
        ${renderPathStrip(points, 2)}
        ${renderDailyDrawer("hy", d.daily_path, 2)}
        <p class="card-note">${d.note}</p>
      </article>
    `);
  }

  // 3. S&P 500 EPS Growth
  if (ind.sp500_eps) {
    const d = ind.sp500_eps;
    const dir = d.direction || "flat";
    cards.push(`
      <article class="card">
        <div class="card-top">
          <div>
            <div class="card-title">${d.name}</div>
            <div class="card-meta">${d.frequency} · ${d.source}</div>
          </div>
          <span class="badge ${dir}">${arrowFor(dir)} ${formatNumber(d.latest, 1)}% Est.</span>
        </div>
        <div class="stat-row">
          <div class="stat-value">${formatSigned(d.latest, "%", 1)}</div>
          <div class="stat-sub">${d.latest_date}</div>
        </div>
        <p class="card-note">${d.headline ? `<strong>${d.headline}</strong><br/>` : ""}${d.note}</p>
      </article>
    `);
  }

  // 4. Initial Jobless Claims
  if (ind.jobless_claims) {
    const d = ind.jobless_claims;
    const chg = currentView === "weekly" ? d.wow_diff : d.mtd_abs;
    const chgLbl = currentView === "weekly" ? "WoW" : "MTD";
    // Falling claims = healthy (up/green), rising claims = caution (down/red)
    const badgeClass = chg < 0 ? "up" : chg > 0 ? "down" : "flat";
    const points = currentView === "weekly" ? d.weekly_path : d.monthly_history;
    cards.push(`
      <article class="card">
        <div class="card-top">
          <div>
            <div class="card-title">${d.name}</div>
            <div class="card-meta">${d.frequency} · ${d.source} · ${d.latest_date}</div>
          </div>
          <span class="badge ${badgeClass}">${arrowFor(dirFromChange(chg))} ${formatSigned(chg, "", 0)} ${chgLbl}</span>
        </div>
        <div class="stat-row">
          <div class="stat-value">${formatNumber(d.latest, 0)}</div>
          <div class="stat-sub">Latest 1-Wk: ${formatNumber(d.latest_1wk, 0)}</div>
        </div>
        ${renderPathStrip(points, 0)}
        <p class="card-note">${d.note}</p>
      </article>
    `);
  }

  // 5. Copper / Gold Ratio
  if (ind.copper_gold) {
    const d = ind.copper_gold;
    const chgPct = currentView === "weekly" ? d.wow_pct : d.mtd_pct;
    const chgLbl = currentView === "weekly" ? "WoW" : "MTD";
    const dir = dirFromChange(chgPct);
    const points = currentView === "weekly" ? d.weekly_path : d.monthly_history;
    cards.push(`
      <article class="card">
        <div class="card-top">
          <div>
            <div class="card-title">${d.name}</div>
            <div class="card-meta">${d.frequency} · ${d.source} · ${d.latest_date}</div>
          </div>
          <span class="badge ${dir}">${arrowFor(dir)} ${formatSigned(chgPct, "%", 2)} ${chgLbl}</span>
        </div>
        <div class="stat-row">
          <div class="stat-value">${formatNumber(d.latest, 3)}</div>
          <div class="stat-sub">vs 20D Avg (${formatNumber(d.ma20, 3)}): ${formatSigned(d.vs_ma20_pct, "%")}</div>
        </div>
        ${renderPathStrip(points, 3)}
        ${renderDailyDrawer("cuau", d.daily_path, 3)}
        <p class="card-note">${d.note}</p>
      </article>
    `);
  }

  // 6. Consumer Confidence
  if (ind.consumer_confidence) {
    const d = ind.consumer_confidence;
    const dir = d.direction || "flat";
    const hasWarn = d.expectations !== null && d.expectations < 80;
    cards.push(`
      <article class="card">
        <div class="card-top">
          <div>
            <div class="card-title">${d.name}</div>
            <div class="card-meta">${d.frequency} · ${d.source}</div>
          </div>
          <span class="badge ${hasWarn ? "warn" : dir}">
            ${arrowFor(dir)} ${formatSigned(d.change, " pts", 1)} MoM
          </span>
        </div>
        <div class="stat-row">
          <div class="stat-value">${formatNumber(d.latest, 1)}</div>
          <div class="stat-sub">Prev: ${formatNumber(d.previous, 1)}</div>
        </div>
        <div class="path-strip">
          <div class="path-cell"><span class="p-lbl">Previous</span><span class="p-val">${formatNumber(d.previous, 1)}</span></div>
          <div class="path-cell"><span class="p-lbl">Latest</span><span class="p-val">${formatNumber(d.latest, 1)}</span></div>
          <div class="path-cell"><span class="p-lbl">Expectations</span><span class="p-val">${d.expectations !== null ? formatNumber(d.expectations, 1) : "—"}</span></div>
        </div>
        <p class="card-note">${d.note}</p>
      </article>
    `);
  }

  // 7. Real Rate (Bond)
  if (ind.real_rate) {
    const d = ind.real_rate;
    const chgBps = currentView === "weekly" ? d.wow_bps : d.mtd_bps;
    const chgLbl = currentView === "weekly" ? "WoW" : "MTD";
    // Falling real rate = loose money (up/green), rising real rate = tight money (down/red)
    const badgeClass = chgBps < 0 ? "up" : chgBps > 0 ? "down" : "flat";
    const points = currentView === "weekly" ? d.weekly_path : d.monthly_history;
    cards.push(`
      <article class="card">
        <div class="card-top">
          <div>
            <div class="card-title">${d.name}</div>
            <div class="card-meta">${d.frequency} · ${d.source} · ${d.latest_date}</div>
          </div>
          <span class="badge ${d.expectations_warning ? "warn" : badgeClass}">
            ${arrowFor(dirFromChange(chgBps))} ${formatSigned(chgBps, " bps", 1)} ${chgLbl}
          </span>
        </div>
        <div class="stat-row">
          <div class="stat-value">${formatNumber(d.latest, 2)}%</div>
          <div class="stat-sub">US10Y: ${formatNumber(d.nominal_10y, 2)}% · Exp: ${formatNumber(d.expectations_10y, 2)}%</div>
        </div>
        ${renderPathStrip(points, 2)}
        ${renderDailyDrawer("real", d.daily_path, 2)}
        <p class="card-note">${d.note}</p>
      </article>
    `);
  }

  grid.innerHTML = cards.join("");

  // Wire daily drawer toggles
  grid.querySelectorAll(".details-toggle").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = document.getElementById(btn.dataset.target);
      if (!target) return;
      const isOpen = target.classList.toggle("open");
      btn.textContent = isOpen
        ? "Hide Daily Path"
        : "Show Daily Path (Fridays bolded)";
    });
  });
}

function renderAll() {
  if (!dashboardData) return;
  document.getElementById("updated-at").textContent =
    `Updated: ${dashboardData.updated_at_utc}`;
  renderIndices();
  renderIndicators();
}

async function init() {
  const btnWeekly = document.getElementById("btn-weekly");
  const btnMonthly = document.getElementById("btn-monthly");

  btnWeekly.addEventListener("click", () => {
    currentView = "weekly";
    btnWeekly.classList.add("active");
    btnMonthly.classList.remove("active");
    renderAll();
  });

  btnMonthly.addEventListener("click", () => {
    currentView = "monthly";
    btnMonthly.classList.add("active");
    btnWeekly.classList.remove("active");
    renderAll();
  });

  try {
    const resp = await fetch("data/sentiment.json", { cache: "no-store" });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    dashboardData = await resp.json();
    renderAll();
  } catch (err) {
    document.getElementById("updated-at").textContent = "Failed to load data";
    document.getElementById("indicators-grid").innerHTML = `
      <div class="card"><p class="card-note">Error loading <code>data/sentiment.json</code>: ${err.message}</p></div>
    `;
  }
}

init();
