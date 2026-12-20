/**
 * Shared same-origin JSON API client for Somnia.
 * Consumes existing Flask endpoints under /api/auth, /api/dreams, /api/ai, and /api/analytics.
 */

export class ApiError extends Error {
  constructor(status, code, message, field = null) {
    super(message || "An unexpected error occurred.");
    this.name = "ApiError";
    this.status = status;
    this.code = code || "request_error";
    this.field = field || null;
  }
}

function buildUrl(path, query) {
  if (!query) return path;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === "") continue;
    params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

export async function apiRequest(path, options = {}) {
  const {
    method = "GET",
    body,
    query,
    skipAuthRedirect = false,
  } = options;

  const url = buildUrl(path, query);
  const headers = { Accept: "application/json" };
  const fetchOptions = {
    method,
    credentials: "same-origin",
    headers,
  };

  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    fetchOptions.body = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(url, fetchOptions);
  } catch {
    throw new ApiError(0, "network_error", "Unable to reach the server. Please check your connection and try again.");
  }

  if (response.status === 401 && !skipAuthRedirect) {
    const next = encodeURIComponent(`${window.location.pathname}${window.location.search}`);
    window.location.assign(`/login?next=${next}`);
    throw new ApiError(401, "unauthorized", "Please sign in to continue.");
  }

  // 204 No Content has no response body (logout, password change, delete dream)
  if (response.status === 204) {
    return null;
  }

  let data = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    try {
      data = await response.json();
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    const message = data?.message || `Request failed with status ${response.status}.`;
    const code = data?.error || "http_error";
    const field = data?.field || null;
    throw new ApiError(response.status, code, message, field);
  }

  return data;
}

export const authApi = {
  register(payload) {
    return apiRequest("/api/auth/register", {
      method: "POST",
      body: payload,
      skipAuthRedirect: true,
    });
  },
  login(payload) {
    return apiRequest("/api/auth/login", {
      method: "POST",
      body: payload,
      skipAuthRedirect: true,
    });
  },
  logout() {
    return apiRequest("/api/auth/logout", {
      method: "POST",
      skipAuthRedirect: true,
    });
  },
  getProfile(options = {}) {
    return apiRequest("/api/auth/me", options);
  },
  updateProfile(payload) {
    return apiRequest("/api/auth/me", {
      method: "PATCH",
      body: payload,
    });
  },
  changePassword(payload) {
    return apiRequest("/api/auth/password", {
      method: "PUT",
      body: payload,
    });
  },
};

export const dreamsApi = {
  list(params = {}, { favoritesOnly = false } = {}) {
    const endpoint = favoritesOnly ? "/api/dreams/favorites" : "/api/dreams";
    return apiRequest(endpoint, { query: params });
  },
  get(dreamId) {
    return apiRequest(`/api/dreams/${encodeURIComponent(dreamId)}`);
  },
  create(payload) {
    return apiRequest("/api/dreams", {
      method: "POST",
      body: payload,
    });
  },
  update(dreamId, changes) {
    return apiRequest(`/api/dreams/${encodeURIComponent(dreamId)}`, {
      method: "PATCH",
      body: changes,
    });
  },
  remove(dreamId) {
    return apiRequest(`/api/dreams/${encodeURIComponent(dreamId)}`, {
      method: "DELETE",
    });
  },
  setFavorite(dreamId, isFavorite) {
    return apiRequest(`/api/dreams/${encodeURIComponent(dreamId)}/favorite`, {
      method: isFavorite ? "PUT" : "DELETE",
    });
  },
};

export const aiApi = {
  getStyles() {
    return apiRequest("/api/ai/styles");
  },
  interpret(dreamId, { style, force = false } = {}) {
    const body = { force: Boolean(force) };
    if (style) body.style = style;
    return apiRequest(`/api/dreams/${encodeURIComponent(dreamId)}/interpret`, {
      method: "POST",
      body,
    });
  },
  listInterpretations(dreamId, { includeOutdated = true } = {}) {
    return apiRequest(`/api/dreams/${encodeURIComponent(dreamId)}/interpretations`, {
      query: { include_outdated: includeOutdated ? "true" : "false" },
    });
  },
};

export const analyticsApi = {
  getOverview(params = {}) {
    return apiRequest("/api/analytics/overview", { query: params });
  },
};
