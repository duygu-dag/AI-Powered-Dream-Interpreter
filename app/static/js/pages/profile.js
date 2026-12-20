/**
 * Profile page: load user profile + stats, edit username/email, and change password.
 */
import { ApiError, authApi } from "../api.js";
import {
  clearFormErrors,
  formatDateTime,
  hideAlert,
  initPasswordToggles,
  setButtonLoading,
  setFieldError,
  showAlert,
  showToast,
} from "../ui.js";

const USERNAME_RE = /^[\w.-]{3,30}$/;
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

let currentProfile = null;

function renderProfile(profile) {
  currentProfile = profile;

  const avatar = document.getElementById("profile-avatar");
  const usernameDisplay = document.getElementById("profile-display-username");
  const emailDisplay = document.getElementById("profile-display-email");
  const createdDisplay = document.getElementById("profile-display-created");
  const dreamCount = document.getElementById("profile-dream-count");
  const favCount = document.getElementById("profile-favorite-count");

  avatar.textContent = (profile.username || "D").charAt(0).toUpperCase();
  usernameDisplay.textContent = profile.username;
  emailDisplay.textContent = profile.email;
  createdDisplay.textContent = `Member since ${formatDateTime(profile.created_at)}`;
  dreamCount.textContent = String(profile.dream_count ?? 0);
  favCount.textContent = String(profile.favorite_count ?? 0);

  // Sync navbar pill if username changed
  const navAvatar = document.querySelector(".user-pill .user-avatar");
  const navName = document.querySelector(".user-pill .user-pill-name");
  if (navAvatar) navAvatar.textContent = (profile.username || "D").charAt(0).toUpperCase();
  if (navName) navName.textContent = profile.username;

  // Populate edit form
  const usernameInput = document.getElementById("profile-username-input");
  const emailInput = document.getElementById("profile-email-input");
  const currentPwInput = document.getElementById("profile-email-current-password");
  if (usernameInput) usernameInput.value = profile.username || "";
  if (emailInput) emailInput.value = profile.email || "";
  if (currentPwInput) currentPwInput.value = "";
  updateEmailPasswordVisibility();
}

function updateEmailPasswordVisibility() {
  const emailInput = document.getElementById("profile-email-input");
  const confirmGroup = document.getElementById("email-password-confirm-group");
  if (!emailInput || !confirmGroup || !currentProfile) return;

  const emailChanged = emailInput.value.trim().toLowerCase() !== (currentProfile.email || "").toLowerCase();
  confirmGroup.hidden = !emailChanged;
}

async function loadProfile() {
  const loadingEl = document.getElementById("profile-loading");
  const errorEl = document.getElementById("profile-error");
  const contentEl = document.getElementById("profile-content");

  loadingEl.hidden = false;
  hideAlert(errorEl);
  contentEl.hidden = true;

  try {
    const profile = await authApi.getProfile();
    renderProfile(profile);
    loadingEl.hidden = true;
    contentEl.hidden = false;
  } catch (error) {
    loadingEl.hidden = true;
    showAlert(errorEl, error.message || "Could not load your profile.", "error");
  }
}

function initProfileEditForm() {
  const form = document.getElementById("profile-edit-form");
  if (!form) return;

  const alertEl = document.getElementById("profile-edit-alert");
  const saveBtn = document.getElementById("profile-save-btn");
  const emailInput = document.getElementById("profile-email-input");

  emailInput?.addEventListener("input", updateEmailPasswordVisibility);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!currentProfile) return;

    clearFormErrors(form);
    hideAlert(alertEl);

    const username = form.username.value.trim();
    const email = form.email.value.trim();
    const currentPassword = form.current_password.value;

    const usernameChanged = username !== currentProfile.username;
    const emailChanged = email.toLowerCase() !== currentProfile.email.toLowerCase();

    if (!usernameChanged && !emailChanged) {
      showAlert(alertEl, "No changes detected. Update your username or e-mail first.", "info");
      return;
    }

    let valid = true;
    if (usernameChanged && !USERNAME_RE.test(username)) {
      setFieldError(form, "username", "Username must be 3–30 characters: letters, digits, '_', '.' or '-'.");
      valid = false;
    }
    if (emailChanged && (!EMAIL_RE.test(email) || email.length > 254)) {
      setFieldError(form, "email", "Enter a valid e-mail address.");
      valid = false;
    }
    if (emailChanged && !currentPassword) {
      setFieldError(form, "current_password", "Enter your current password to confirm your new e-mail.");
      valid = false;
    }
    if (!valid) return;

    const payload = {};
    if (usernameChanged) payload.username = username;
    if (emailChanged) {
      payload.email = email;
      payload.current_password = currentPassword;
    }

    setButtonLoading(saveBtn, true, "Saving...");
    try {
      const updated = await authApi.updateProfile(payload);
      renderProfile(updated);
      showAlert(alertEl, "Your account details have been updated.", "success");
      showToast("Profile updated successfully.", "success");
    } catch (error) {
      if (error instanceof ApiError && error.field) {
        const mapped = setFieldError(form, error.field, error.message);
        if (!mapped) showAlert(alertEl, error.message, "error");
      } else {
        showAlert(alertEl, error.message || "Could not update your profile.", "error");
      }
    } finally {
      setButtonLoading(saveBtn, false);
    }
  });
}

function initPasswordChangeForm() {
  const form = document.getElementById("password-change-form");
  if (!form) return;

  const alertEl = document.getElementById("password-change-alert");
  const saveBtn = document.getElementById("password-save-btn");

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearFormErrors(form);
    hideAlert(alertEl);

    const currentPassword = form.current_password.value;
    const newPassword = form.new_password.value;
    const confirmPassword = form.confirm_password.value;

    let valid = true;
    if (!currentPassword) {
      setFieldError(form, "current_password", "Enter your current password.");
      valid = false;
    }
    if (newPassword.length < 8 || newPassword.length > 128) {
      setFieldError(form, "new_password", "Password must contain 8 to 128 characters.");
      valid = false;
    } else if (!newPassword.trim()) {
      setFieldError(form, "new_password", "Password cannot consist only of spaces.");
      valid = false;
    } else if (newPassword === currentPassword) {
      setFieldError(form, "new_password", "The new password must be different from the current one.");
      valid = false;
    }
    if (newPassword !== confirmPassword) {
      setFieldError(form, "confirm_password", "New passwords do not match.");
      valid = false;
    }
    if (!valid) return;

    setButtonLoading(saveBtn, true, "Updating...");
    try {
      await authApi.changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      form.reset();
      showAlert(alertEl, "Password updated successfully. You remain signed in.", "success");
      showToast("Password changed.", "success");
    } catch (error) {
      if (error instanceof ApiError && error.field) {
        const mapped = setFieldError(form, error.field, error.message);
        if (!mapped) showAlert(alertEl, error.message, "error");
      } else {
        showAlert(alertEl, error.message || "Could not change your password.", "error");
      }
    } finally {
      setButtonLoading(saveBtn, false);
    }
  });
}

document.addEventListener("DOMContentLoaded", () => {
  initPasswordToggles();
  initProfileEditForm();
  initPasswordChangeForm();
  loadProfile();
});
