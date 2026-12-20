/**
 * Dedicated Dream Interpretation Studio & Result page (/dreams/<id>/interpretation).
 */
import { aiApi, dreamsApi } from "../api.js";
import {
  clearNode,
  createDreamTypeBadge,
  createWakeMoodBadge,
  el,
  formatDateDisplay,
  formatDateTime,
  formatStyleLabel,
  hideAlert,
  renderEmotionMeters,
  renderParagraphs,
  renderSymbolCards,
  setButtonLoading,
  showAlert,
  showToast,
} from "../ui.js";

const state = {
  dreamId: null,
  dream: null,
  styles: [],
  selectedStyle: "psychological",
  interpretations: [],
  symbols: [],
  emotions: [],
  activeInterpretationId: null,
  latestFreshAnalysis: null,
  latestWasCached: null,
};

function renderStyleSelector() {
  const grid = document.getElementById("style-selector-grid");
  if (!grid) return;
  clearNode(grid);

  for (const style of state.styles) {
    const isSelected = style.code === state.selectedStyle;
    const card = el("button", {
      type: "button",
      role: "radio",
      "aria-checked": String(isSelected),
      className: `style-option-card${isSelected ? " is-selected" : ""}`,
      onClick: () => {
        state.selectedStyle = style.code;
        renderStyleSelector();
      },
    },
      el("span", { className: "style-option-title" }, style.label || formatStyleLabel(style.code)),
      el("span", { className: "style-option-desc" }, style.description || ""),
    );
    grid.appendChild(card);
  }
}

function renderDreamContext() {
  const dream = state.dream;
  if (!dream) return;

  const title = dream.title || `Dream on ${formatDateDisplay(dream.dream_date)}`;
  document.title = `Interpret: ${title} · Somnia`;
  document.getElementById("interp-page-title").textContent = title;
  document.getElementById("interp-dream-date").textContent = formatDateDisplay(dream.dream_date);
  document.getElementById("interp-dream-heading").textContent = title;
  document.getElementById("interp-dream-excerpt").textContent = dream.content || "";

  const badgesWrap = document.getElementById("interp-dream-badges");
  clearNode(badgesWrap);
  const typeBadge = createDreamTypeBadge(dream.dream_type);
  const moodBadge = createWakeMoodBadge(dream.wake_mood);
  if (typeBadge) badgesWrap.appendChild(typeBadge);
  if (moodBadge) badgesWrap.appendChild(moodBadge);
  if (dream.is_favorite) badgesWrap.appendChild(el("span", { className: "badge badge-warning" }, "★ Favorite"));
}

function renderActiveInterpretation() {
  const resultCard = document.getElementById("interp-result-card");
  const emptyCard = document.getElementById("interp-empty-card");
  const active = state.interpretations.find((item) => item.id === state.activeInterpretationId)
    || state.interpretations[0]
    || null;

  if (!active) {
    resultCard.hidden = true;
    emptyCard.hidden = false;
    return;
  }

  state.activeInterpretationId = active.id;
  emptyCard.hidden = true;
  resultCard.hidden = false;

  document.getElementById("result-style-title").textContent = `${formatStyleLabel(active.style)} Interpretation`;
  const modelText = active.model ? ` · Model: ${active.model}` : "";
  document.getElementById("result-meta-line").textContent = `Generated ${formatDateTime(active.created_at)}${modelText}`;

  const badgesEl = document.getElementById("result-status-badges");
  clearNode(badgesEl);
  if (active.is_outdated) {
    badgesEl.appendChild(el("span", { className: "badge badge-warning" }, "Outdated"));
  } else {
    badgesEl.appendChild(el("span", { className: "badge badge-success" }, "Current"));
  }
  if (state.latestWasCached === true && state.interpretations[0]?.id === active.id) {
    badgesEl.appendChild(el("span", { className: "badge" }, "Cached Result"));
  } else if (state.latestWasCached === false && state.interpretations[0]?.id === active.id) {
    badgesEl.appendChild(el("span", { className: "badge" }, "Fresh Analysis"));
  }

  const summaryWrap = document.getElementById("result-structured-summary");
  const summaryText = document.getElementById("result-summary-text");
  const reflectionWrap = document.getElementById("result-structured-reflection");
  const reflectionText = document.getElementById("result-reflection-text");
  const proseBody = document.getElementById("result-prose-body");

  const structured = state.latestFreshAnalysis && state.latestFreshAnalysis.interpretationId === active.id
    ? state.latestFreshAnalysis.analysis
    : null;

  if (structured) {
    if (structured.summary) {
      summaryText.textContent = structured.summary;
      summaryWrap.hidden = false;
    } else {
      summaryWrap.hidden = true;
    }
    renderParagraphs(proseBody, structured.interpretation || active.content);
    if (structured.reflection) {
      reflectionText.textContent = structured.reflection;
      reflectionWrap.hidden = false;
    } else {
      reflectionWrap.hidden = true;
    }
  } else {
    summaryWrap.hidden = true;
    reflectionWrap.hidden = true;
    renderParagraphs(proseBody, active.content);
  }
}

function renderSidebar() {
  const symbolsToShow = (state.latestFreshAnalysis?.analysis?.symbols_detail?.length)
    ? state.latestFreshAnalysis.analysis.symbols_detail
    : state.symbols;

  renderSymbolCards(
    document.getElementById("interp-symbols-list"),
    symbolsToShow,
    document.getElementById("interp-symbols-empty"),
  );
  renderEmotionMeters(
    document.getElementById("interp-emotions-list"),
    state.emotions,
    document.getElementById("interp-emotions-empty"),
  );

  const symbolsOutdated = state.symbols.some((s) => s.is_outdated);
  const emotionsOutdated = state.emotions.some((e) => e.is_outdated);
  document.getElementById("symbols-outdated-badge").hidden = !symbolsOutdated;
  document.getElementById("emotions-outdated-badge").hidden = !emotionsOutdated;

  const hasOutdated = symbolsOutdated
    || emotionsOutdated
    || (state.interpretations.length > 0 && state.interpretations.every((i) => i.is_outdated));
  document.getElementById("interp-outdated-alert").hidden = !hasOutdated;

  // History list
  const historyList = document.getElementById("interp-history-list");
  const historyEmpty = document.getElementById("interp-history-empty");
  clearNode(historyList);

  if (state.interpretations.length === 0) {
    historyEmpty.hidden = false;
    return;
  }

  historyEmpty.hidden = true;
  for (const item of state.interpretations) {
    const isActive = item.id === state.activeInterpretationId;
    const btn = el("button", {
      type: "button",
      className: `history-item-btn${isActive ? " is-active" : ""}`,
      onClick: () => {
        state.activeInterpretationId = item.id;
        renderActiveInterpretation();
        renderSidebar();
      },
    },
      el("div", { className: "history-item-top" },
        el("strong", {}, formatStyleLabel(item.style)),
        item.is_outdated
          ? el("span", { className: "badge badge-warning" }, "Outdated")
          : el("span", { className: "badge badge-success" }, "Current"),
      ),
      el("span", { className: "form-hint" }, formatDateTime(item.created_at)),
    );
    historyList.appendChild(btn);
  }
}

async function runInterpretation() {
  const runBtn = document.getElementById("run-interpret-btn");
  const forceCheckbox = document.getElementById("interp-force-checkbox");
  const actionAlert = document.getElementById("interp-action-alert");
  const generatingCard = document.getElementById("interp-generating-card");
  const resultCard = document.getElementById("interp-result-card");
  const emptyCard = document.getElementById("interp-empty-card");

  hideAlert(actionAlert);
  setButtonLoading(runBtn, true, "Interpreting...");
  generatingCard.hidden = false;
  resultCard.hidden = true;
  emptyCard.hidden = true;

  try {
    const force = Boolean(forceCheckbox?.checked);
    const response = await aiApi.interpret(state.dreamId, {
      style: state.selectedStyle,
      force,
    });

    state.latestWasCached = Boolean(response.cached);
    state.symbols = response.symbols || [];
    state.emotions = response.emotions || [];

    if (response.analysis) {
      state.latestFreshAnalysis = {
        interpretationId: response.interpretation.id,
        analysis: response.analysis,
      };
    } else {
      state.latestFreshAnalysis = null;
    }

    // Refresh full history from server so list ordering & outdated flags stay exact
    const historyData = await aiApi.listInterpretations(state.dreamId, { includeOutdated: true });
    state.interpretations = historyData.interpretations || [];
    state.symbols = historyData.symbols || state.symbols;
    state.emotions = historyData.emotions || state.emotions;
    state.activeInterpretationId = response.interpretation.id;

    if (forceCheckbox) forceCheckbox.checked = false;

    showToast(
      response.cached
        ? `Loaded saved ${formatStyleLabel(state.selectedStyle)} interpretation.`
        : `Fresh ${formatStyleLabel(state.selectedStyle)} interpretation complete!`,
      "success",
    );
  } catch (error) {
    showAlert(actionAlert, error.message || "Could not generate an AI interpretation right now.", "error");
    showToast(error.message || "Interpretation failed.", "error");
  } finally {
    generatingCard.hidden = true;
    setButtonLoading(runBtn, false);
    renderActiveInterpretation();
    renderSidebar();
  }
}

async function initStudio() {
  const root = document.getElementById("interpretation-root");
  if (!root) return;

  state.dreamId = root.dataset.dreamId;
  const loadingEl = document.getElementById("interp-loading");
  const errorEl = document.getElementById("interp-error");
  const studioEl = document.getElementById("interp-studio");

  try {
    const [dream, stylesData, historyData] = await Promise.all([
      dreamsApi.get(state.dreamId),
      aiApi.getStyles(),
      aiApi.listInterpretations(state.dreamId, { includeOutdated: true }),
    ]);

    state.dream = dream;
    state.styles = stylesData.styles || [];
    state.selectedStyle = stylesData.default_style || state.styles[0]?.code || "psychological";
    state.interpretations = historyData.interpretations || [];
    state.symbols = historyData.symbols || [];
    state.emotions = historyData.emotions || [];
    state.activeInterpretationId = state.interpretations[0]?.id ?? null;

    renderDreamContext();
    renderStyleSelector();
    renderActiveInterpretation();
    renderSidebar();

    loadingEl.hidden = true;
    studioEl.hidden = false;

    // If navigated from "Save & Interpret with AI" and no interpretation exists yet, auto-trigger
    const params = new URLSearchParams(window.location.search);
    if (params.get("auto") === "1" && state.interpretations.length === 0) {
      params.delete("auto");
      const cleanUrl = `${window.location.pathname}${params.toString() ? `?${params}` : ""}`;
      window.history.replaceState({}, "", cleanUrl);
      await runInterpretation();
    }
  } catch (error) {
    loadingEl.hidden = true;
    document.getElementById("interp-error-message").textContent = error.message || "Could not load interpretation studio.";
    errorEl.hidden = false;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("run-interpret-btn")?.addEventListener("click", runInterpretation);
  initStudio();
});
