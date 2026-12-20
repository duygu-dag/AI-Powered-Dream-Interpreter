/**
 * Global frontend bootstrap: starfield backdrop, mobile navbar, logout, and flash toasts.
 */
import { authApi } from "./api.js";
import { consumeFlashToast, queueFlashToast, showToast } from "./ui.js";

function initStarfield() {
  const field = document.getElementById("starfield");
  if (!field) return;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    return;
  }

  const fragment = document.createDocumentFragment();
  const count = 46;
  for (let i = 0; i < count; i += 1) {
    const star = document.createElement("span");
    star.className = "star";
    const size = (1 + (i % 3) * 0.7).toFixed(1);
    const left = ((i * 23.7) % 100).toFixed(2);
    const top = ((i * 37.3 + 7) % 100).toFixed(2);
    const duration = (3.6 + (i % 5) * 1.1).toFixed(1);
    const delay = ((i * 0.43) % 5).toFixed(2);

    star.style.width = `${size}px`;
    star.style.height = `${size}px`;
    star.style.left = `${left}%`;
    star.style.top = `${top}%`;
    star.style.setProperty("--twinkle-duration", `${duration}s`);
    star.style.setProperty("--twinkle-delay", `${delay}s`);
    fragment.appendChild(star);
  }
  field.appendChild(fragment);
}

function initMobileNav() {
  const toggle = document.getElementById("nav-toggle");
  const nav = document.getElementById("primary-navigation");
  if (!toggle || !nav) return;

  const closeMenu = () => {
    nav.classList.remove("is-open");
    toggle.setAttribute("aria-expanded", "false");
  };

  toggle.addEventListener("click", () => {
    const isOpen = nav.classList.toggle("is-open");
    toggle.setAttribute("aria-expanded", String(isOpen));
  });

  nav.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", closeMenu);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && nav.classList.contains("is-open")) {
      closeMenu();
      toggle.focus();
    }
  });
}

function initLogout() {
  const logoutBtn = document.getElementById("logout-btn");
  if (!logoutBtn) return;

  logoutBtn.addEventListener("click", async () => {
    logoutBtn.disabled = true;
    try {
      await authApi.logout();
      queueFlashToast("You have been signed out. Sweet dreams!", "info");
      window.location.assign("/");
    } catch (error) {
      logoutBtn.disabled = false;
      showToast(error.message || "Could not sign out right now.", "error");
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  initStarfield();
  initMobileNav();
  initLogout();
  consumeFlashToast();
});
