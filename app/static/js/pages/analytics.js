/**
 * Dream Analytics & Statistics Dashboard (/analytics).
 * Consumes GET /api/analytics/overview and renders Chart.js visualizations,
 * recurring symbol rankings, and wake mood comparison cards.
 */
import { analyticsApi } from "../api.js";
import {
  clearNode,
  el,
  formatDreamType,
  formatStyleLabel,
  formatWakeMood,
  hideAlert,
  showAlert,
  titleCase,
} from "../ui.js";

const chartInstances = {
  timeline: null,
  emotions: null,
  types: null,
  styles: null,
};

const PALETTE = {
  lavender: "#c4b5fd",
  violet: "#8b5cf6",
  purple: "#6d28d9",
  aurora: "#67e8f9",
  starlight: "#fde68a",
  rose: "#fda4af",
  mint: "#86efac",
  indigo: "#818cf8",
  grid: "rgba(196, 181, 253, 0.12)",
  tick: "#9aa5cb",
};

function destroyCharts() {
  for (const key of Object.keys(chartInstances)) {
    if (chartInstances[key]) {
      chartInstances[key].destroy();
      chartInstances[key] = null;
    }
  }
}

function getBaseChartOptions() {
  return {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: {
        labels: {
          color: "#d4dcf5",
          font: { family: "'Plus Jakarta Sans', sans-serif", size: 12 },
          padding: 14,
        },
      },
      tooltip: {
        backgroundColor: "rgba(11, 17, 40, 0.94)",
        borderColor: "rgba(196, 181, 253, 0.35)",
        borderWidth: 1,
        titleColor: "#f5f3ff",
        bodyColor: "#d4dcf5",
        padding: 12,
      },
    },
  };
}

function renderFallbackBars(wrapEl, items) {
  clearNode(wrapEl);
  const list = el("div", { className: "ranked-symbols-list", style: { height: "100%", overflowY: "auto" } });
  const maxVal = Math.max(1, ...items.map((item) => item.value));

  for (const item of items) {
    const pct = Math.round((item.value / maxVal) * 100);
    list.appendChild(
      el("div", { className: "ranked-symbol-row" },
        el("div", { className: "ranked-symbol-meta" },
          el("span", {}, item.label),
          el("span", { className: "emotion-score" }, item.displayValue ?? String(item.value)),
        ),
        el("div", { className: "meter-track" },
          el("div", { className: "meter-fill", style: { width: `${Math.max(4, pct)}%` } }),
        ),
      ),
    );
  }
  wrapEl.appendChild(list);
}

function renderKpis(summary) {
  document.getElementById("kpi-total-dreams").textContent = String(summary.total_dreams ?? 0);
  document.getElementById("kpi-interpreted-dreams").textContent = String(summary.interpreted_dreams ?? 0);
  document.getElementById("kpi-uninterpreted-dreams").textContent = String(summary.uninterpreted_dreams ?? 0);
  document.getElementById("kpi-total-interpretations").textContent = String(summary.total_interpretations ?? 0);
  document.getElementById("kpi-favorite-dreams").textContent = String(summary.favorite_dreams ?? 0);
  document.getElementById("kpi-outdated-dreams").textContent = String(summary.outdated_dreams ?? 0);
}

function renderTimelineChart(timeline) {
  const wrap = document.getElementById("timeline-chart-wrap");
  const empty = document.getElementById("timeline-empty");
  if (!timeline || timeline.length === 0) {
    wrap.hidden = true;
    empty.hidden = false;
    return;
  }
  wrap.hidden = false;
  empty.hidden = true;

  if (typeof window.Chart === "undefined") {
    renderFallbackBars(
      wrap,
      timeline.map((row) => ({
        label: row.period,
        value: row.dream_count,
        displayValue: `${row.dream_count} dreams (${row.interpreted_count} interpreted)`,
      })),
    );
    return;
  }

  const canvas = document.getElementById("timeline-chart");
  const base = getBaseChartOptions();
  chartInstances.timeline = new window.Chart(canvas, {
    type: "line",
    data: {
      labels: timeline.map((row) => row.period),
      datasets: [
        {
          label: "Dreams Logged",
          data: timeline.map((row) => row.dream_count),
          borderColor: PALETTE.lavender,
          backgroundColor: "rgba(196, 181, 253, 0.16)",
          fill: true,
          tension: 0.34,
        },
        {
          label: "Interpreted",
          data: timeline.map((row) => row.interpreted_count),
          borderColor: PALETTE.aurora,
          backgroundColor: "transparent",
          tension: 0.34,
        },
        {
          label: "Nightmares",
          data: timeline.map((row) => row.nightmare_count),
          borderColor: PALETTE.rose,
          backgroundColor: "transparent",
          borderDash: [5, 5],
          tension: 0.34,
        },
        {
          label: "Favorites",
          data: timeline.map((row) => row.favorite_count),
          borderColor: PALETTE.starlight,
          backgroundColor: "transparent",
          tension: 0.34,
        },
      ],
    },
    options: {
      ...base,
      scales: {
        x: {
          ticks: { color: PALETTE.tick },
          grid: { color: PALETTE.grid },
        },
        y: {
          beginAtZero: true,
          ticks: { color: PALETTE.tick, precision: 0 },
          grid: { color: PALETTE.grid },
        },
      },
    },
  });
}

function renderEmotionsChart(emotions) {
  const wrap = document.getElementById("emotions-chart-wrap");
  const empty = document.getElementById("emotions-empty");
  if (!emotions || emotions.length === 0) {
    wrap.hidden = true;
    empty.hidden = false;
    return;
  }
  wrap.hidden = false;
  empty.hidden = true;

  if (typeof window.Chart === "undefined") {
    renderFallbackBars(
      wrap,
      emotions.map((item) => ({
        label: titleCase(item.emotion),
        value: item.average_score !== null ? Math.round(item.average_score * 100) : item.count,
        displayValue: `${item.count}x · avg ${item.average_score !== null ? Math.round(item.average_score * 100) + "%" : "n/a"}`,
      })),
    );
    return;
  }

  const canvas = document.getElementById("emotions-chart");
  const base = getBaseChartOptions();
  chartInstances.emotions = new window.Chart(canvas, {
    type: "bar",
    data: {
      labels: emotions.map((item) => titleCase(item.emotion)),
      datasets: [
        {
          label: "Avg Intensity (%)",
          data: emotions.map((item) => (item.average_score !== null ? Math.round(item.average_score * 100) : 0)),
          backgroundColor: "rgba(139, 92, 246, 0.72)",
          borderColor: PALETTE.lavender,
          borderWidth: 1,
          borderRadius: 8,
        },
        {
          label: "Occurrences",
          data: emotions.map((item) => item.count),
          backgroundColor: "rgba(103, 232, 249, 0.55)",
          borderColor: PALETTE.aurora,
          borderWidth: 1,
          borderRadius: 8,
        },
      ],
    },
    options: {
      ...base,
      scales: {
        x: {
          ticks: { color: PALETTE.tick },
          grid: { display: false },
        },
        y: {
          beginAtZero: true,
          ticks: { color: PALETTE.tick },
          grid: { color: PALETTE.grid },
        },
      },
    },
  });
}

function renderDreamTypesChart(dreamTypes) {
  const wrap = document.getElementById("types-chart-wrap");
  const empty = document.getElementById("types-empty");
  if (!dreamTypes || dreamTypes.length === 0) {
    wrap.hidden = true;
    empty.hidden = false;
    return;
  }
  wrap.hidden = false;
  empty.hidden = true;

  if (typeof window.Chart === "undefined") {
    renderFallbackBars(
      wrap,
      dreamTypes.map((item) => ({
        label: formatDreamType(item.dream_type),
        value: item.count,
      })),
    );
    return;
  }

  const colors = [PALETTE.violet, PALETTE.aurora, PALETTE.rose, PALETTE.starlight, PALETTE.indigo];
  const canvas = document.getElementById("types-chart");
  const base = getBaseChartOptions();
  chartInstances.types = new window.Chart(canvas, {
    type: "doughnut",
    data: {
      labels: dreamTypes.map((item) => formatDreamType(item.dream_type)),
      datasets: [
        {
          data: dreamTypes.map((item) => item.count),
          backgroundColor: dreamTypes.map((_, idx) => colors[idx % colors.length]),
          borderColor: "#0c1228",
          borderWidth: 3,
        },
      ],
    },
    options: {
      ...base,
      cutout: "60%",
    },
  });
}

function renderStylesChart(styles) {
  const wrap = document.getElementById("styles-chart-wrap");
  const empty = document.getElementById("styles-empty");
  if (!styles || styles.length === 0) {
    wrap.hidden = true;
    empty.hidden = false;
    return;
  }
  wrap.hidden = false;
  empty.hidden = true;

  if (typeof window.Chart === "undefined") {
    renderFallbackBars(
      wrap,
      styles.map((item) => ({
        label: formatStyleLabel(item.style),
        value: item.count,
      })),
    );
    return;
  }

  const canvas = document.getElementById("styles-chart");
  const base = getBaseChartOptions();
  chartInstances.styles = new window.Chart(canvas, {
    type: "bar",
    data: {
      labels: styles.map((item) => formatStyleLabel(item.style)),
      datasets: [
        {
          label: "Interpretations",
          data: styles.map((item) => item.count),
          backgroundColor: [
            "rgba(139, 92, 246, 0.78)",
            "rgba(103, 232, 249, 0.68)",
            "rgba(253, 230, 138, 0.68)",
            "rgba(253, 164, 175, 0.68)",
          ],
          borderColor: PALETTE.lavender,
          borderWidth: 1,
          borderRadius: 8,
        },
      ],
    },
    options: {
      ...base,
      indexAxis: "y",
      plugins: {
        ...base.plugins,
        legend: { display: false },
      },
      scales: {
        x: {
          beginAtZero: true,
          ticks: { color: PALETTE.tick, precision: 0 },
          grid: { color: PALETTE.grid },
        },
        y: {
          ticks: { color: PALETTE.tick },
          grid: { display: false },
        },
      },
    },
  });
}

function renderTopSymbols(topSymbols) {
  const list = document.getElementById("top-symbols-list");
  const empty = document.getElementById("top-symbols-empty");
  clearNode(list);

  if (!topSymbols || topSymbols.length === 0) {
    empty.hidden = false;
    return;
  }
  empty.hidden = true;

  const maxCount = Math.max(1, ...topSymbols.map((s) => s.count));
  for (const item of topSymbols) {
    const barPct = Math.max(6, Math.round((item.count / maxCount) * 100));
    list.appendChild(
      el("div", { className: "ranked-symbol-row" },
        el("div", { className: "ranked-symbol-meta" },
          el("strong", { style: { textTransform: "capitalize" } }, item.symbol),
          el("span", { className: "emotion-score" }, `${item.count} ${item.count === 1 ? "dream" : "dreams"} (${item.dream_percentage}%)`),
        ),
        el("div", { className: "meter-track" },
          el("div", { className: "meter-fill", style: { width: `${barPct}%` } }),
        ),
      ),
    );
  }
}

function renderWakeMoodComparison(rows) {
  const grid = document.getElementById("wake-mood-grid");
  const empty = document.getElementById("wake-mood-empty");
  clearNode(grid);

  if (!rows || rows.length === 0) {
    empty.hidden = false;
    return;
  }
  empty.hidden = true;

  for (const row of rows) {
    const typeBadges = Object.entries(row.dream_types || {}).map(([typeCode, count]) =>
      el("span", { className: "badge" }, `${formatDreamType(typeCode)}: ${count}`),
    );

    const emotionBadges = (row.emotions || []).slice(0, 4).map((em) => {
      const scoreText = em.average_score !== null ? ` ${Math.round(em.average_score * 100)}%` : "";
      return el("span", { className: "badge badge-mood" }, `${titleCase(em.emotion)}${scoreText}`);
    });

    grid.appendChild(
      el("article", { className: "mood-card" },
        el("div", { className: "mood-card-head" },
          el("h3", { className: "mood-card-title" }, formatWakeMood(row.wake_mood)),
          el("span", { className: "badge" }, `${row.dream_count} ${row.dream_count === 1 ? "dream" : "dreams"}`),
        ),
        typeBadges.length > 0
          ? el("div", {},
              el("div", { className: "form-hint", style: { marginBottom: "6px" } }, "Dream types"),
              el("div", { className: "dream-card-badges" }, ...typeBadges),
            )
          : null,
        emotionBadges.length > 0
          ? el("div", {},
              el("div", { className: "form-hint", style: { marginBottom: "6px" } }, "Top AI emotions"),
              el("div", { className: "dream-card-badges" }, ...emotionBadges),
            )
          : el("p", { className: "form-hint" }, "No AI emotions analyzed for this mood yet."),
      ),
    );
  }
}

function getFilterParams() {
  const form = document.getElementById("analytics-filter-form");
  return {
    date_from: form.date_from.value || undefined,
    date_to: form.date_to.value || undefined,
    granularity: form.granularity.value || "month",
    top_n: form.top_n.value || "10",
    include_outdated: form.include_outdated.checked ? "true" : "false",
  };
}

function updateActiveRangeLabel(filters) {
  const label = document.getElementById("analytics-active-range");
  if (!label) return;
  if (filters.date_from && filters.date_to) {
    label.textContent = `Showing ${filters.date_from} to ${filters.date_to}`;
  } else if (filters.date_from) {
    label.textContent = `Showing from ${filters.date_from} onward`;
  } else if (filters.date_to) {
    label.textContent = `Showing up to ${filters.date_to}`;
  } else {
    label.textContent = "All-time overview";
  }
}

async function loadAnalytics() {
  const loadingEl = document.getElementById("analytics-loading");
  const errorWrap = document.getElementById("analytics-error");
  const errorMsg = document.getElementById("analytics-error-message");
  const emptyEl = document.getElementById("analytics-empty");
  const emptyReset = document.getElementById("analytics-empty-reset");
  const dashboardEl = document.getElementById("analytics-dashboard");
  const filterAlert = document.getElementById("analytics-filter-alert");

  hideAlert(filterAlert);
  const params = getFilterParams();

  if (params.date_from && params.date_to && params.date_from > params.date_to) {
    showAlert(filterAlert, "End date cannot be before the start date.", "error");
    return;
  }

  loadingEl.hidden = false;
  errorWrap.hidden = true;
  emptyEl.hidden = true;
  dashboardEl.hidden = true;
  destroyCharts();

  try {
    const data = await analyticsApi.getOverview(params);
    loadingEl.hidden = true;
    updateActiveRangeLabel(data.filters || {});

    const totalDreams = data.summary?.total_dreams ?? 0;
    if (totalDreams === 0) {
      emptyReset.hidden = !(params.date_from || params.date_to);
      emptyEl.hidden = false;
      return;
    }

    dashboardEl.hidden = false;
    renderKpis(data.summary || {});
    renderTimelineChart(data.timeline || []);
    renderEmotionsChart(data.emotions || []);
    renderDreamTypesChart(data.dream_types || []);
    renderStylesChart(data.styles || []);
    renderTopSymbols(data.top_symbols || []);
    renderWakeMoodComparison(data.wake_mood_comparison || []);
  } catch (error) {
    loadingEl.hidden = true;
    errorMsg.textContent = error.message || "Could not load analytics data.";
    errorWrap.hidden = false;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("analytics-filter-form");
  if (!form) return;

  const resetAll = () => {
    form.reset();
    document.getElementById("analytics-top-n").value = "10";
    loadAnalytics();
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    loadAnalytics();
  });

  ["analytics-granularity", "analytics-top-n", "analytics-include-outdated"].forEach((id) => {
    document.getElementById(id)?.addEventListener("change", loadAnalytics);
  });

  document.getElementById("analytics-reset-btn")?.addEventListener("click", resetAll);
  document.getElementById("analytics-empty-reset")?.addEventListener("click", resetAll);
  document.getElementById("analytics-retry-btn")?.addEventListener("click", loadAnalytics);

  loadAnalytics();
});
