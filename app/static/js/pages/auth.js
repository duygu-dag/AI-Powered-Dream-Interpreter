/**
 * Authentication pages: Register and Login flows.
 */
import { ApiError, authApi } from "../api.js";
import {
  clearFormErrors,
  hideAlert,
  initPasswordToggles,
  queueFlashToast,
  setButtonLoading,
  setFieldError,
  showAlert,
} from "../ui.js";

const USERNAME_RE = /^[\w.-]{3,30}$/;
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

function getSafeRedirect(form) {
  const target = form?.dataset.nextUrl || "/dreams";
  if (target.startsWith("/") && !target.startsWith("//")) {
    return target;
  }
  return "/dreams";
}

function initRegisterForm() {
  const form = document.getElementById("register-form");
  if (!form) return;

  const alertEl = document.getElementById("register-alert");
  const submitBtn = document.getElementById("register-submit");

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearFormErrors(form);
    hideAlert(alertEl);

    const username = form.username.value.trim();
    const email = form.email.value.trim();
    const password = form.password.value;
    const confirmPassword = form.password_confirm.value;

    let valid = true;
    if (!USERNAME_RE.test(username)) {
      setFieldError(form, "username", "Username must be 3–30 characters: letters, digits, '_', '.' or '-'.");
      valid = false;
    }
    if (!EMAIL_RE.test(email) || email.length > 254) {
      setFieldError(form, "email", "Enter a valid e-mail address.");
      valid = false;
    }
    if (password.length < 8 || password.length > 128) {
      setFieldError(form, "password", "Password must contain 8 to 128 characters.");
      valid = false;
    } else if (!password.trim()) {
      setFieldError(form, "password", "Password cannot consist only of spaces.");
      valid = false;
    }
    if (password !== confirmPassword) {
      setFieldError(form, "password_confirm", "Passwords do not match.");
      valid = false;
    }

    if (!valid) return;

    setButtonLoading(submitBtn, true, "Creating account...");
    try {
      const user = await authApi.register({ username, email, password });
      queueFlashToast(`Welcome to Somnia, ${user.username}! Your dream sanctuary is ready.`, "success");
      window.location.assign(getSafeRedirect(form));
    } catch (error) {
      setButtonLoading(submitBtn, false);
      if (error instanceof ApiError && error.field) {
        const mapped = setFieldError(form, error.field, error.message);
        if (!mapped) showAlert(alertEl, error.message, "error");
      } else {
        showAlert(alertEl, error.message || "Could not create your account.", "error");
      }
    }
  });
}

function initLoginForm() {
  const form = document.getElementById("login-form");
  if (!form) return;

  const alertEl = document.getElementById("login-alert");
  const submitBtn = document.getElementById("login-submit");

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearFormErrors(form);
    hideAlert(alertEl);

    const login = form.login.value.trim();
    const password = form.password.value;

    let valid = true;
    if (!login) {
      setFieldError(form, "login", "Enter your username or e-mail address.");
      valid = false;
    }
    if (!password) {
      setFieldError(form, "password", "Enter your password.");
      valid = false;
    }
    if (!valid) return;

    setButtonLoading(submitBtn, true, "Signing in...");
    try {
      const user = await authApi.login({ login, password });
      queueFlashToast(`Welcome back, ${user.username}!`, "success");
      window.location.assign(getSafeRedirect(form));
    } catch (error) {
      setButtonLoading(submitBtn, false);
      if (error instanceof ApiError && error.field) {
        const mapped = setFieldError(form, error.field, error.message);
        if (!mapped) showAlert(alertEl, error.message, "error");
      } else {
        showAlert(alertEl, error.message || "Invalid username/e-mail or password.", "error");
      }
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  initPasswordToggles();
  initRegisterForm();
  initLoginForm();
});
