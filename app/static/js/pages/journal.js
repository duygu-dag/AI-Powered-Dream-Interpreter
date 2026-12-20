/**
 * Dream Journal list page: search, filters, All/Favorites tabs, pagination,
 * favorite toggling, and deletion.
 */
import { dreamsApi } from "../api.js";
import {
  clearNode,
  confirmDialog,
  createDreamTypeBadge,
  createWakeMoodBadge,
  el,
  formatDateDisplay,
  hideAlert,
  showAlert,
  showToast,
} from "../ui.js";

const PAGE_SIZE = 12;

const state = {
  favoritesOnly: false,
  offset: 0,
  total: 0,
  dreams: [],
  filters: {
    search: "",
    dream_type: "",
    wake_mood: "",
    date_from: "",
    date_to: "",
  },
};

function hasActiveFilters() {
  return Object.values(state.filters).some((value) => Boolean(value));
}

function updateTabUi() {
  const tabAll = document.getElementById("tab-all-dreams");
  const tabFav = document.getElementById("tab-favorite-dreams");
  const heading = document.getElementById("journal-heading");

  tabAll?.classList.toggle("is-active", !state.favoritesOnly);
  tabAll?.setAttribute("aria-selected", String(!state.favoritesOnly));
  tabFav?.classList.toggle("is-active", state.favoritesOnly);
  tabFav?.setAttribute("aria-selected", String(state.favoritesOnly));

  if (heading) {
    heading.textContent = state.favoritesOnly ? "Favorite Dreams" : "Your Dream Journal";
  }
}

function syncFiltersFromForm() {
  const form = document.getElementById("journal-filter-form");
  if (!form) return;
  state.filters = {
    search: form.search.value.trim(),
    dream_type: form.dream_type.value,
    wake_mood: form.wake_mood.value,
    date_from: form.date_from.value,
    date_to: form.date_to.value,
  };
}

function buildDreamCard(dream) {
  const displayTitle = dream.title || `Dream on ${formatDateDisplay(dream.dream_date)}`;

  const favBtn = el("button", {
    type: "button",
    className: `icon-btn${dream.is_favorite ? " is-favorite" : ""}`,
    "aria-label": dream.is_favorite ? "Remove from favorites" : "Add to favorites",
    "aria-pressed": String(Boolean(dream.is_favorite)),
    title: dream.is_favorite ? "Remove from favorites" : "Add to favorites",
    onClick: () => handleToggleFavorite(dream, favBtn),
  }, dream.is_favorite ? "★" : "☆");

  const badges = [];
  const typeBadge = createDreamTypeBadge(dream.dream_type);
  const moodBadge = createWakeMoodBadge(dream.wake_mood);
  if (typeBadge) badges.push(typeBadge);
  if (moodBadge) badges.push(moodBadge);
  if (dream.note) badges.push(el("span", { className: "badge" }, "Has note"));
  if (dream.updated_at) badges.push(el("span", { className: "badge" }, "Edited"));

  const deleteBtn = el("button", {
    type: "button",
    className: "btn btn-ghost btn-sm",
    onClick: () => handleDeleteDream(dream),
  }, "Delete");

  return el("article", { className: "glass-card glass-card-interactive dream-card" },
    el("div", { className: "dream-card-top" },
      el("div", {},
        el("div", { className: "dream-date-label" }, formatDateDisplay(dream.dream_date)),
        el("h2", { className: "dream-card-title" },
          el("a", { href: `/dreams/${dream.id}` }, displayTitle),
        ),
      ),
      favBtn,
    ),
    el("p", { className: "dream-card-excerpt" }, dream.content),
    badges.length > 0 ? el("div", { className: "dream-card-badges" }, ...badges) : null,
    el("div", { className: "dream-card-footer" },
      el("div", { className: "dream-card-links" },
        el("a", { href: `/dreams/${dream.id}`, className: "btn btn-secondary btn-sm" }, "View"),
        el("a", { href: `/dreams/${dream.id}/interpretation`, className: "btn btn-primary btn-sm" }, "✦ Interpret"),
        el("a", { href: `/dreams/${dream.id}/edit`, className: "btn btn-ghost btn-sm" }, "Edit"),
      ),
      deleteBtn,
    ),
  );
}

async function handleToggleFavorite(dream, button) {
  const nextFavorite = !dream.is_favorite;
  button.disabled = true;
  try {
    const updated = await dreamsApi.setFavorite(dream.id, nextFavorite);
    dream.is_favorite = updated.is_favorite;
    showToast(
      updated.is_favorite ? "Added dream to favorites." : "Removed dream from favorites.",
      "success",
    );

    if (state.favoritesOnly && !updated.is_favorite) {
      await loadDreams();
      return;
    }

    button.classList.toggle("is-favorite", updated.is_favorite);
    button.setAttribute("aria-pressed", String(updated.is_favorite));
    button.setAttribute("aria-label", updated.is_favorite ? "Remove from favorites" : "Add to favorites");
    button.title = updated.is_favorite ? "Remove from favorites" : "Add to favorites";
    button.textContent = updated.is_favorite ? "★" : "☆";
  } catch (error) {
    showToast(error.message || "Could not update favorite status.", "error");
  } finally {
    button.disabled = false;
  }
}

async function handleDeleteDream(dream) {
  const title = dream.title || `Dream on ${formatDateDisplay(dream.dream_date)}`;
  const confirmed = await confirmDialog({
    title: "Delete this dream?",
    message: `“${title}” and all of its saved AI interpretations, symbols, and emotions will be permanently removed.`,
    confirmLabel: "Delete Dream",
  });
  if (!confirmed) return;

  try {
    await dreamsApi.remove(dream.id);
    showToast("Dream deleted from your journal.", "info");
    if (state.dreams.length === 1 && state.offset > 0) {
      state.offset = Math.max(0, state.offset - PAGE_SIZE);
    }
    await loadDreams();
  } catch (error) {
    showToast(error.message || "Could not delete dream.", "error");
  }
}

function renderPagination() {
  const nav = document.getElementById("journal-pagination");
  const prevBtn = document.getElementById("page-prev-btn");
  const nextBtn = document.getElementById("page-next-btn");
  const indicator = document.getElementById("page-indicator");

  if (!nav) return;
  const totalPages = Math.max(1, Math.ceil(state.total / PAGE_SIZE));
  const currentPage = Math.floor(state.offset / PAGE_SIZE) + 1;

  if (state.total <= PAGE_SIZE) {
    nav.hidden = true;
    return;
  }

  nav.hidden = false;
  prevBtn.disabled = state.offset <= 0;
  nextBtn.disabled = state.offset + PAGE_SIZE >= state.total;
  indicator.textContent = `Page ${currentPage} of ${totalPages}`;
}

async function loadDreams() {
  const loadingEl = document.getElementById("journal-loading");
  const errorWrap = document.getElementById("journal-error");
  const errorMsg = document.getElementById("journal-error-message");
  const emptyEl = document.getElementById("journal-empty");
  const emptyTitle = document.getElementById("journal-empty-title");
  const emptyText = document.getElementById("journal-empty-text");
  const emptyCta = document.getElementById("journal-empty-cta");
  const emptyReset = document.getElementById("journal-empty-reset");
  const gridEl = document.getElementById("journal-grid");
  const metaEl = document.getElementById("journal-results-meta");
  const filterAlert = document.getElementById("journal-filter-alert");

  hideAlert(filterAlert);

  if (state.filters.date_from && state.filters.date_to && state.filters.date_from > state.filters.date_to) {
    showAlert(filterAlert, "End date cannot be before the start date.", "error");
    return;
  }

  loadingEl.hidden = false;
  errorWrap.hidden = true;
  emptyEl.hidden = true;
  gridEl.hidden = true;

  try {
    const query = {
      limit: PAGE_SIZE,
      offset: state.offset,
      ...state.filters,
    };
    const data = await dreamsApi.list(query, { favoritesOnly: state.favoritesOnly });
    state.dreams = data.dreams || [];
    state.total = data.total ?? 0;

    loadingEl.hidden = true;

    const showingStart = state.total === 0 ? 0 : state.offset + 1;
    const showingEnd = Math.min(state.offset + state.dreams.length, state.total);
    metaEl.textContent = state.total === 0
      ? "0 matching dreams"
      : `Showing ${showingStart}–${showingEnd} of ${state.total} ${state.total === 1 ? "dream" : "dreams"}`;

    if (state.dreams.length === 0) {
      const filtered = hasActiveFilters();
      if (filtered) {
        emptyTitle.textContent = "No dreams match these filters";
        emptyText.textContent = "Try broadening your search keywords, date range, or dream type.";
        emptyCta.hidden = true;
        emptyReset.hidden = false;
      } else if (state.favoritesOnly) {
        emptyTitle.textContent = "No favorite dreams yet";
        emptyText.textContent = "Star any memorable dream in your journal to collect your favorites here.";
        emptyCta.hidden = true;
        emptyReset.hidden = true;
      } else {
        emptyTitle.textContent = "No dreams recorded yet";
        emptyText.textContent = "Capture your first dream while its imagery is still vivid to unlock AI interpretations and analytics.";
        emptyCta.hidden = false;
        emptyReset.hidden = true;
      }
      emptyEl.hidden = false;
      renderPagination();
      return;
    }

    clearNode(gridEl);
    const fragment = document.createDocumentFragment();
    for (const dream of state.dreams) {
      fragment.appendChild(buildDreamCard(dream));
    }
    gridEl.appendChild(fragment);
    gridEl.hidden = false;
    renderPagination();
  } catch (error) {
    loadingEl.hidden = true;
    errorMsg.textContent = error.message || "Could not load your dreams.";
    errorWrap.hidden = false;
    metaEl.textContent = "Unable to load dreams";
  }
}

function resetFilters() {
  const form = document.getElementById("journal-filter-form");
  if (form) form.reset();
  syncFiltersFromForm();
  state.offset = 0;
  loadDreams();
}

document.addEventListener("DOMContentLoaded", () => {
  const root = document.getElementById("journal-page-root");
  if (!root) return;

  state.favoritesOnly = root.dataset.initialFavorites === "true";
  updateTabUi();

  document.querySelectorAll("[data-favorites-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const nextFav = btn.dataset.favoritesTab === "true";
      if (state.favoritesOnly === nextFav) return;
      state.favoritesOnly = nextFav;
      state.offset = 0;
      updateTabUi();
      loadDreams();
    });
  });

  const filterForm = document.getElementById("journal-filter-form");
  filterForm?.addEventListener("submit", (event) => {
    event.preventDefault();
    syncFiltersFromForm();
    state.offset = 0;
    loadDreams();
  });

  // Live debounced search & instant dropdown filtering
  let searchDebounce = null;
  document.getElementById("filter-search")?.addEventListener("input", () => {
    clearTimeout(searchDebounce);
    searchDebounce = setTimeout(() => {
      syncFiltersFromForm();
      state.offset = 0;
      loadDreams();
    }, 320);
  });

  ["filter-dream-type", "filter-wake-mood", "filter-date-from", "filter-date-to"].forEach((id) => {
    document.getElementById(id)?.addEventListener("change", () => {
      syncFiltersFromForm();
      state.offset = 0;
      loadDreams();
    });
  });

  document.getElementById("filter-reset-btn")?.addEventListener("click", resetFilters);
  document.getElementById("journal-empty-reset")?.addEventListener("click", resetFilters);
  document.getElementById("journal-retry-btn")?.addEventListener("click", loadDreams);

  document.getElementById("page-prev-btn")?.addEventListener("click", () => {
    if (state.offset <= 0) return;
    state.offset = Math.max(0, state.offset - PAGE_SIZE);
    loadDreams();
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  document.getElementById("page-next-btn")?.addEventListener("click", () => {
    if (state.offset + PAGE_SIZE >= state.total) return;
    state.offset += PAGE_SIZE;
    loadDreams();
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  loadDreams();
});
