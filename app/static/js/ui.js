/**
 * Reusable DOM, formatting, notification, modal, and validation helpers.
 * All dynamic text uses textContent to prevent XSS.
 */

const FLASH_TOAST_KEY = "somnia_flash_toast";

export const DREAM_TYPE_LABELS = {
  normal: "Normal Dream",
  nightmare: "Nightmare",
  lucid: "Lucid Dream",
  recurring: "Recurring Dream",
  unspecified: "Unspecified",
};

export const WAKE_MOOD_LABELS = {
  happy: "Happy",
  peaceful: "Peaceful",
  confused: "Confused",
  anxious: "Anxious",
  sad: "Sad",
  scared: "Scared",
};

export const STYLE_LABELS = {
  psychological: "Psychological",
  symbolic: "Symbolic",
  spiritual: "Spiritual",
  cultural: "Cultural",
};

/**
 * Safely create a DOM element with attributes and children (text or Nodes).
 */
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "className") {
      node.className = value;
    } else if (key === "dataset" && typeof value === "object") {
      for (const [dKey, dVal] of Object.entries(value)) {
        if (dVal !== undefined && dVal !== null) node.dataset[dKey] = String(dVal);
      }
    } else if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else if (key === "style" && typeof value === "object") {
      Object.assign(node.style, value);
    } else if (value === true) {
      node.setAttribute(key, "");
    } else {
      node.setAttribute(key, String(value));
    }
  }

  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    if (child instanceof Node) {
      node.appendChild(child);
    } else {
      node.appendChild(document.createTextNode(String(child)));
    }
  }
  return node;
}

export function clearNode(node) {
  while (node && node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

export function showToast(message, type = "info", durationMs = 4500) {
  const region = document.getElementById("toast-region");
  if (!region || !message) return;

  const closeBtn = el("button", {
    type: "button",
    className: "toast-close",
    "aria-label": "Dismiss notification",
  }, "×");

  const toast = el("div", {
    className: `toast toast-${type}`,
    role: type === "error" ? "alert" : "status",
  },
    el("span", {}, message),
    closeBtn,
  );

  let timer = null;
  const dismiss = () => {
    if (timer) clearTimeout(timer);
    if (toast.parentNode) toast.parentNode.removeChild(toast);
  };

  closeBtn.addEventListener("click", dismiss);
  region.appendChild(toast);

  if (durationMs > 0) {
    timer = setTimeout(dismiss, durationMs);
  }
}

export function queueFlashToast(message, type = "success") {
  try {
    sessionStorage.setItem(FLASH_TOAST_KEY, JSON.stringify({ message, type }));
  } catch {
    // Ignore storage errors in restricted browsing modes
  }
}

export function consumeFlashToast() {
  try {
    const raw = sessionStorage.getItem(FLASH_TOAST_KEY);
    if (!raw) return;
    sessionStorage.removeItem(FLASH_TOAST_KEY);
    const parsed = JSON.parse(raw);
    if (parsed?.message) {
      showToast(parsed.message, parsed.type || "info");
    }
  } catch {
    // Ignore malformed flash payload
  }
}

export function showAlert(container, message, type = "error") {
  if (!container) return;
  container.className = `alert alert-${type}`;
  container.textContent = message;
  container.hidden = false;
}

export function hideAlert(container) {
  if (!container) return;
  container.textContent = "";
  container.hidden = true;
}

export function clearFormErrors(form) {
  if (!form) return;
  form.querySelectorAll(".field-error").forEach((node) => {
    node.textContent = "";
  });
  form.querySelectorAll(".is-invalid").forEach((input) => {
    input.classList.remove("is-invalid");
    input.removeAttribute("aria-invalid");
  });
}

export function setFieldError(form, fieldName, message) {
  if (!form || !fieldName) return false;
  const errorNode = form.querySelector(`[data-error-for="${CSS.escape(fieldName)}"]`);
  const input = form.querySelector(`[name="${CSS.escape(fieldName)}"]`);
  if (input) {
    input.classList.add("is-invalid");
    input.setAttribute("aria-invalid", "true");
  }
  if (errorNode) {
    errorNode.textContent = message;
    return true;
  }
  return false;
}

export function setButtonLoading(button, isLoading, loadingText = "Please wait...") {
  if (!button) return;
  if (isLoading) {
    if (!button.dataset.originalText) {
      button.dataset.originalText = button.textContent.trim();
    }
    button.disabled = true;
    clearNode(button);
    button.append(
      el("span", { className: "btn-spinner", "aria-hidden": "true" }),
      el("span", {}, loadingText),
    );
  } else {
    button.disabled = false;
    const original = button.dataset.originalText;
    if (original !== undefined) {
      button.textContent = original;
    }
  }
}

export function initPasswordToggles(root = document) {
  root.querySelectorAll("[data-toggle-password]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.dataset.togglePassword;
      const input = document.getElementById(targetId);
      if (!input) return;
      const isPassword = input.type === "password";
      input.type = isPassword ? "text" : "password";
      btn.textContent = isPassword ? "Hide" : "Show";
      btn.setAttribute("aria-label", isPassword ? "Hide password" : "Show password");
    });
  });
}

export function confirmDialog({
  title = "Confirm action",
  message = "Are you sure you want to continue?",
  confirmLabel = "Confirm",
  confirmClass = "btn-danger",
} = {}) {
  const modal = document.getElementById("confirm-modal");
  const titleEl = document.getElementById("confirm-modal-title");
  const messageEl = document.getElementById("confirm-modal-message");
  const cancelBtn = document.getElementById("confirm-modal-cancel");
  const closeBtn = document.getElementById("confirm-modal-close");
  const confirmBtn = document.getElementById("confirm-modal-confirm");

  if (!modal || !confirmBtn || !cancelBtn) {
    return Promise.resolve(window.confirm(message));
  }

  titleEl.textContent = title;
  messageEl.textContent = message;
  confirmBtn.textContent = confirmLabel;
  confirmBtn.className = `btn ${confirmClass}`;
  modal.hidden = false;

  const previousFocus = document.activeElement;
  confirmBtn.focus();

  return new Promise((resolve) => {
    const cleanup = (result) => {
      modal.hidden = true;
      cancelBtn.removeEventListener("click", onCancel);
      closeBtn.removeEventListener("click", onCancel);
      confirmBtn.removeEventListener("click", onConfirm);
      modal.removeEventListener("click", onBackdrop);
      document.removeEventListener("keydown", onKeydown);
      if (previousFocus instanceof HTMLElement) {
        previousFocus.focus();
      }
      resolve(result);
    };

    const onCancel = () => cleanup(false);
    const onConfirm = () => cleanup(true);
    const onBackdrop = (event) => {
      if (event.target === modal) cleanup(false);
    };
    const onKeydown = (event) => {
      if (event.key === "Escape") cleanup(false);
    };

    cancelBtn.addEventListener("click", onCancel);
    closeBtn.addEventListener("click", onCancel);
    confirmBtn.addEventListener("click", onConfirm);
    modal.addEventListener("click", onBackdrop);
    document.addEventListener("keydown", onKeydown);
  });
}

export function getLocalTodayIso() {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function formatDateDisplay(yyyyMmDd) {
  if (!yyyyMmDd) return "";
  const [year, month, day] = yyyyMmDd.split("-").map(Number);
  if (!year || !month || !day) return yyyyMmDd;
  const localDate = new Date(year, month - 1, day);
  return localDate.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function formatDateTime(utcIso) {
  if (!utcIso) return "";
  const parsed = new Date(utcIso);
  if (Number.isNaN(parsed.getTime())) return utcIso;
  return parsed.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatDreamType(code) {
  if (!code) return null;
  return DREAM_TYPE_LABELS[code] || titleCase(code);
}

export function formatWakeMood(code) {
  if (!code) return null;
  return WAKE_MOOD_LABELS[code] || titleCase(code);
}

export function formatStyleLabel(code) {
  if (!code) return "Interpretation";
  return STYLE_LABELS[code] || titleCase(code);
}

export function titleCase(text) {
  if (!text) return "";
  return String(text)
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function createDreamTypeBadge(typeCode) {
  if (!typeCode) return null;
  const modifier = ["nightmare", "lucid", "recurring"].includes(typeCode)
    ? ` badge-type-${typeCode}`
    : "";
  return el("span", { className: `badge${modifier}` }, formatDreamType(typeCode));
}

export function createWakeMoodBadge(moodCode) {
  if (!moodCode) return null;
  return el("span", { className: "badge badge-mood" }, `Mood: ${formatWakeMood(moodCode)}`);
}

export function renderParagraphs(container, text) {
  clearNode(container);
  if (!text) return;
  const blocks = String(text)
    .split(/\n{2,}/)
    .map((chunk) => chunk.trim())
    .filter(Boolean);
  for (const block of blocks) {
    container.appendChild(el("p", {}, block));
  }
}

export function renderSymbolCards(container, symbols, emptyEl) {
  clearNode(container);
  if (!symbols || symbols.length === 0) {
    if (emptyEl) emptyEl.hidden = false;
    return;
  }
  if (emptyEl) emptyEl.hidden = true;

  for (const item of symbols) {
    const head = el("div", { className: "symbol-card-head" },
      el("span", { className: "symbol-name" }, item.symbol),
      item.category ? el("span", { className: "badge" }, titleCase(item.category)) : null,
    );
    const meaning = el(
      "p",
      { className: "symbol-meaning" },
      item.meaning || "Salient motif identified in this dream.",
    );
    container.appendChild(el("div", { className: "symbol-card" }, head, meaning));
  }
}

export function renderEmotionMeters(container, emotions, emptyEl) {
  clearNode(container);
  if (!emotions || emotions.length === 0) {
    if (emptyEl) emptyEl.hidden = false;
    return;
  }
  if (emptyEl) emptyEl.hidden = true;

  for (const item of emotions) {
    const hasScore = typeof item.score === "number" && Number.isFinite(item.score);
    const pct = hasScore ? Math.round(item.score * 100) : null;
    const widthPct = pct !== null ? Math.max(4, Math.min(100, pct)) : 0;

    const row = el("div", { className: "emotion-item" },
      el("div", { className: "emotion-item-head" },
        el("span", { className: "emotion-name" }, titleCase(item.emotion)),
        el("span", { className: "emotion-score" }, pct !== null ? `${pct}%` : "Detected"),
      ),
      el("div", { className: "meter-track", role: "progressbar", "aria-valuenow": pct ?? 0, "aria-valuemin": 0, "aria-valuemax": 100 },
        el("div", { className: "meter-fill", style: { width: `${widthPct}%` } }),
      ),
    );
    container.appendChild(row);
  }
}
