/**
 * Dream Detail page (/dreams/<id>): full entry view, favorite toggle,
 * deletion, quick AI interpretation trigger, and symbols/emotions sidebar.
 */
import { aiApi, dreamsApi } from "../api.js";
import {
  clearNode,
  confirmDialog,
  createDreamTypeBadge,
  createWakeMoodBadge,
  el,
  formatDateDisplay,
  formatDateTime,
  formatStyleLabel,
  queueFlashToast,
  renderEmotionMeters,
  renderParagraphs,
  renderSymbolCards,
  setButtonLoading,
  showToast,
} from "../ui.js";

let currentDream = null;

function updateFavoriteButton(isFavorite) {
  const btn = document.getElementById("detail-favorite-btn");
  if (!btn) return;
  btn.classList.toggle("is-favorite", Boolean(isFavorite));
  btn.setAttribute("aria-pressed", String(Boolean(isFavorite)));
  btn.setAttribute("aria-label", isFavorite ? "Remove from favorites" : "Add to favorites");
  btn.title = isFavorite ? "Remove from favorites" : "Add to favorites";
  btn.textContent = isFavorite ? "★" : "☆";
}

function renderDreamDetail(dream) {
  currentDream = dream;
  const displayTitle = dream.title || `Dream on ${formatDateDisplay(dream.dream_date)}`;

  document.title = `${displayTitle} · Somnia`;
  document.getElementById("detail-title").textContent = displayTitle;
  document.getElementById("detail-subtitle").textContent = `Dreamed on ${formatDateDisplay(dream.dream_date)}`;

  // Action buttons
  updateFavoriteButton(dream.is_favorite);
  document.getElementById("detail-favorite-btn").hidden = false;
  document.getElementById("detail-edit-link").hidden = false;
  document.getElementById("detail-interpret-link").hidden = false;
  document.getElementById("detail-delete-btn").hidden = false;

  // Badges
  const badgesWrap = document.getElementById("detail-badges");
  clearNode(badgesWrap);
  badgesWrap.appendChild(el("span", { className: "badge" }, formatDateDisplay(dream.dream_date)));
  const typeBadge = createDreamTypeBadge(dream.dream_type);
  const moodBadge = createWakeMoodBadge(dream.wake_mood);
  if (typeBadge) badgesWrap.appendChild(typeBadge);
  if (moodBadge) badgesWrap.appendChild(moodBadge);
  if (dream.is_favorite) badgesWrap.appendChild(el("span", { className: "badge badge-warning" }, "★ Favorite"));

  // Narrative & personal note
  document.getElementById("detail-body").textContent = dream.content || "";

  const noteBox = document.getElementById("detail-note-box");
  const noteText = document.getElementById("detail-note-text");
  if (dream.note) {
    noteText.textContent = dream.note;
    noteBox.hidden = false;
  } else {
    noteBox.hidden = true;
  }

  // Timestamps
  const timestamps = document.getElementById("detail-timestamps");
  clearNode(timestamps);
  timestamps.appendChild(el("span", {}, `Logged: ${formatDateTime(dream.created_at)}`));
  if (dream.updated_at) {
    timestamps.appendChild(el("span", {}, `Last edited: ${formatDateTime(dream.updated_at)}`));
  }

  // Outdated notice
  const interpretations = dream.interpretations || [];
  const symbols = dream.symbols || [];
  const emotions = dream.emotions || [];
  const latestInterp = interpretations[0] || null;
  const hasOutdatedCurrent = Boolean(
    (latestInterp && latestInterp.is_outdated)
    || symbols.some((s) => s.is_outdated)
    || emotions.some((e) => e.is_outdated),
  );
  document.getElementById("detail-outdated-banner").hidden = !hasOutdatedCurrent;

  // Latest interpretation preview
  const interpEmpty = document.getElementById("detail-interp-empty");
  const interpPreview = document.getElementById("detail-interp-preview");
  const interpMeta = document.getElementById("detail-interp-meta");
  const interpBadges = document.getElementById("detail-interp-badges");
  const interpText = document.getElementById("detail-interp-text");

  if (!latestInterp) {
    interpEmpty.hidden = false;
    interpPreview.hidden = true;
    interpMeta.textContent = "This dream has not been interpreted yet.";
  } else {
    interpEmpty.hidden = true;
    interpPreview.hidden = false;
    interpMeta.textContent = `${interpretations.length} saved ${interpretations.length === 1 ? "interpretation" : "interpretations"} · Most recent from ${formatDateTime(latestInterp.created_at)}`;

    clearNode(interpBadges);
    interpBadges.appendChild(el("span", { className: "badge" }, `${formatStyleLabel(latestInterp.style)} Lens`));
    if (latestInterp.model) {
      interpBadges.appendChild(el("span", { className: "badge badge-mood" }, latestInterp.model));
    }
    if (latestInterp.is_outdated) {
      interpBadges.appendChild(el("span", { className: "badge badge-warning" }, "Outdated"));
    } else {
      interpBadges.appendChild(el("span", { className: "badge badge-success" }, "Up to date"));
    }
    renderParagraphs(interpText, latestInterp.content);
  }

  // Symbols & Emotions sidebar
  renderSymbolCards(
    document.getElementById("detail-symbols-list"),
    symbols,
    document.getElementById("detail-symbols-empty"),
  );
  renderEmotionMeters(
    document.getElementById("detail-emotions-list"),
    emotions,
    document.getElementById("detail-emotions-empty"),
  );
}

async function loadDream(dreamId) {
  const loadingEl = document.getElementById("detail-loading");
  const errorEl = document.getElementById("detail-error");
  const contentWrap = document.getElementById("detail-content-wrap");

  loadingEl.hidden = false;
  errorEl.hidden = true;
  contentWrap.hidden = true;

  try {
    const dream = await dreamsApi.get(dreamId);
    renderDreamDetail(dream);
    loadingEl.hidden = true;
    contentWrap.hidden = false;
  } catch (error) {
    loadingEl.hidden = true;
    document.getElementById("detail-title").textContent = "Dream Unavailable";
    document.getElementById("detail-error-message").textContent = error.message || "Could not load this dream.";
    errorEl.hidden = false;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const root = document.getElementById("dream-detail-root");
  if (!root) return;

  const dreamId = root.dataset.dreamId;

  document.getElementById("detail-favorite-btn")?.addEventListener("click", async (event) => {
    if (!currentDream) return;
    const btn = event.currentTarget;
    btn.disabled = true;
    try {
      const updated = await dreamsApi.setFavorite(dreamId, !currentDream.is_favorite);
      currentDream.is_favorite = updated.is_favorite;
      renderDreamDetail(currentDream);
      showToast(
        updated.is_favorite ? "Added dream to favorites." : "Removed dream from favorites.",
        "success",
      );
    } catch (error) {
      showToast(error.message || "Could not update favorite status.", "error");
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("detail-delete-btn")?.addEventListener("click", async () => {
    if (!currentDream) return;
    const title = currentDream.title || `Dream on ${formatDateDisplay(currentDream.dream_date)}`;
    const confirmed = await confirmDialog({
      title: "Delete this dream?",
      message: `“${title}” and all of its AI interpretations, symbols, and emotions will be permanently deleted.`,
      confirmLabel: "Delete Dream",
    });
    if (!confirmed) return;

    try {
      await dreamsApi.remove(dreamId);
      queueFlashToast("Dream deleted from your journal.", "info");
      window.location.assign("/dreams");
    } catch (error) {
      showToast(error.message || "Could not delete dream.", "error");
    }
  });

  document.getElementById("detail-quick-interpret-btn")?.addEventListener("click", async (event) => {
    const btn = event.currentTarget;
    const styleSelect = document.getElementById("detail-quick-style");
    const style = styleSelect?.value || "psychological";

    setButtonLoading(btn, true, "Interpreting...");
    try {
      await aiApi.interpret(dreamId, { style, force: false });
      showToast("AI interpretation generated!", "success");
      await loadDream(dreamId);
    } catch (error) {
      showToast(error.message || "AI interpretation failed.", "error");
    } finally {
      setButtonLoading(btn, false);
    }
  });

  loadDream(dreamId);
});
