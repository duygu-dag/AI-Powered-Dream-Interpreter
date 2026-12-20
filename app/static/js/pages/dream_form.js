/**
 * Create & Edit Dream Form page (/dreams/new and /dreams/<id>/edit).
 */
import { ApiError, dreamsApi } from "../api.js";
import {
  clearFormErrors,
  getLocalTodayIso,
  hideAlert,
  queueFlashToast,
  setButtonLoading,
  setFieldError,
  showAlert,
} from "../ui.js";

let initialDream = null;

function updateCharCounter(inputId, counterId, maxLen) {
  const input = document.getElementById(inputId);
  const counter = document.getElementById(counterId);
  if (!input || !counter) return;

  const refresh = () => {
    counter.textContent = `${input.value.length.toLocaleString()} / ${maxLen.toLocaleString()}`;
  };
  input.addEventListener("input", refresh);
  refresh();
}

function normalizeOptional(value) {
  const trimmed = (value || "").trim();
  return trimmed === "" ? null : trimmed;
}

function updateContentWarning() {
  const warning = document.getElementById("edit-content-warning");
  const contentInput = document.getElementById("dream-content");
  if (!warning || !contentInput || !initialDream) return;

  const changed = contentInput.value.trim() !== (initialDream.content || "").trim();
  warning.hidden = !changed;
}

async function loadDreamForEdit(dreamId) {
  const loadingEl = document.getElementById("dream-form-loading");
  const cardEl = document.getElementById("dream-form-card");
  const alertEl = document.getElementById("dream-form-alert");
  const form = document.getElementById("dream-entry-form");

  try {
    const dream = await dreamsApi.get(dreamId);
    initialDream = dream;

    form.title.value = dream.title || "";
    form.content.value = dream.content || "";
    form.dream_date.value = dream.dream_date || getLocalTodayIso();
    form.dream_type.value = dream.dream_type || "";
    form.wake_mood.value = dream.wake_mood || "";
    form.note.value = dream.note || "";

    // Trigger counter refreshes
    form.title.dispatchEvent(new Event("input"));
    form.content.dispatchEvent(new Event("input"));
    form.note.dispatchEvent(new Event("input"));

    loadingEl.hidden = true;
    cardEl.hidden = false;
  } catch (error) {
    loadingEl.hidden = true;
    cardEl.hidden = false;
    showAlert(alertEl, error.message || "Could not load this dream for editing.", "error");
    form.querySelectorAll("input, textarea, select, button").forEach((ctrl) => {
      ctrl.disabled = true;
    });
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("dream-entry-form");
  if (!form) return;

  const mode = form.dataset.mode || "create";
  const dreamId = form.dataset.dreamId;
  const alertEl = document.getElementById("dream-form-alert");
  const dateInput = document.getElementById("dream-date");
  const todayIso = getLocalTodayIso();

  if (dateInput) {
    dateInput.max = todayIso;
    if (mode === "create" && !dateInput.value) {
      dateInput.value = todayIso;
    }
  }

  updateCharCounter("dream-title", "title-counter", 120);
  updateCharCounter("dream-content", "content-counter", 10000);
  updateCharCounter("dream-note", "note-counter", 5000);

  if (mode === "edit" && dreamId) {
    document.getElementById("dream-content")?.addEventListener("input", updateContentWarning);
    loadDreamForEdit(dreamId);
  }

  let requestedAction = "save";
  form.querySelectorAll('button[type="submit"]').forEach((btn) => {
    btn.addEventListener("click", () => {
      requestedAction = btn.dataset.action || "save";
    });
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearFormErrors(form);
    hideAlert(alertEl);

    const title = normalizeOptional(form.title.value);
    const content = form.content.value.trim();
    const dreamDate = form.dream_date.value;
    const dreamType = normalizeOptional(form.dream_type.value);
    const wakeMood = normalizeOptional(form.wake_mood.value);
    const note = normalizeOptional(form.note.value);

    let valid = true;
    if (!content) {
      setFieldError(form, "content", "Please describe your dream before saving.");
      valid = false;
    } else if (content.length > 10000) {
      setFieldError(form, "content", "Dream text must be 10,000 characters or fewer.");
      valid = false;
    }

    if (title && title.length > 120) {
      setFieldError(form, "title", "Title must be 120 characters or fewer.");
      valid = false;
    }

    if (!dreamDate) {
      setFieldError(form, "dream_date", "Select the date of your dream.");
      valid = false;
    } else if (dreamDate > getLocalTodayIso()) {
      setFieldError(form, "dream_date", "Dream date cannot be in the future.");
      valid = false;
    }

    if (note && note.length > 5000) {
      setFieldError(form, "note", "Note must be 5,000 characters or fewer.");
      valid = false;
    }

    if (!valid) return;

    const activeBtn = requestedAction === "save-and-interpret"
      ? document.getElementById("dream-save-interpret-btn")
      : document.getElementById("dream-save-btn");

    const allSubmitBtns = Array.from(form.querySelectorAll('button[type="submit"]'));
    allSubmitBtns.forEach((b) => { b.disabled = true; });
    setButtonLoading(activeBtn, true, mode === "edit" ? "Saving changes..." : "Saving dream...");

    try {
      if (mode === "edit" && initialDream) {
        const changes = {};
        if (title !== initialDream.title) changes.title = title;
        if (content !== initialDream.content) changes.content = content;
        if (dreamDate !== initialDream.dream_date) changes.dream_date = dreamDate;
        if (dreamType !== initialDream.dream_type) changes.dream_type = dreamType;
        if (wakeMood !== initialDream.wake_mood) changes.wake_mood = wakeMood;
        if (note !== initialDream.note) changes.note = note;

        if (Object.keys(changes).length === 0) {
          showAlert(alertEl, "No fields were changed.", "info");
          return;
        }

        await dreamsApi.update(dreamId, changes);
        queueFlashToast(
          changes.content
            ? "Dream updated. Existing AI interpretations were marked outdated."
            : "Dream updated successfully.",
          "success",
        );
        window.location.assign(`/dreams/${dreamId}`);
        return;
      }

      const created = await dreamsApi.create({
        title,
        content,
        dream_date: dreamDate,
        dream_type: dreamType,
        wake_mood: wakeMood,
        note,
      });

      if (requestedAction === "save-and-interpret") {
        queueFlashToast("Dream saved! Ready to generate your AI interpretation.", "success");
        window.location.assign(`/dreams/${created.id}/interpretation?auto=1`);
      } else {
        queueFlashToast("Dream saved to your journal.", "success");
        window.location.assign(`/dreams/${created.id}`);
      }
    } catch (error) {
      if (error instanceof ApiError && error.field) {
        const mapped = setFieldError(form, error.field, error.message);
        if (!mapped) showAlert(alertEl, error.message, "error");
      } else {
        showAlert(alertEl, error.message || "Could not save your dream.", "error");
      }
    } finally {
      setButtonLoading(activeBtn, false);
      allSubmitBtns.forEach((b) => { b.disabled = false; });
    }
  });
});
