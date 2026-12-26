// RVKS WEB - Secure API Client (HttpOnly Cookie Session + CSRF Protection)

const API_BASE = window.location.origin;

function readCookie(name) {
  const prefix = `${name}=`;
  const parts = document.cookie ? document.cookie.split(";") : [];
  for (const part of parts) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return "";
}

// Clear any legacy tokens previously persisted in browser localStorage
try {
  localStorage.removeItem("rvks_token");
  localStorage.removeItem("rvks_user");
} catch {
  // Ignore storage access errors
}

let _currentUser = null;
let _csrfToken = "";

export const Api = {
  getCsrfToken() {
    return _csrfToken || readCookie("rvks_csrf");
  },

  setCsrfToken(token) {
    _csrfToken = token || "";
  },

  getUser() {
    return _currentUser;
  },

  setUser(user) {
    _currentUser = user || null;
  },

  clearAuth() {
    _currentUser = null;
    _csrfToken = "";
    try {
      localStorage.removeItem("rvks_token");
      localStorage.removeItem("rvks_user");
    } catch {
      // Ignore storage access errors
    }
  },

  isLoggedIn() {
    return !!_currentUser;
  },

  async request(endpoint, options = {}) {
    const url = `${API_BASE}${endpoint}`;
    const method = (options.method || "GET").toUpperCase();
    const headers = {
      "Content-Type": "application/json",
      ...options.headers,
    };

    if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
      const csrf = this.getCsrfToken();
      if (csrf) {
        headers["X-CSRF-Token"] = csrf;
      }
    }

    try {
      const response = await fetch(url, {
        ...options,
        method,
        headers,
        credentials: "same-origin",
      });

      if (response.status === 401 && !endpoint.startsWith("/api/auth/login")) {
        this.clearAuth();
        if (!options.suppressAuthEvent) {
          window.dispatchEvent(new CustomEvent("auth:unauthorized"));
        }
        throw new Error("Session expired. Please log in again.");
      }

      const contentType = response.headers.get("content-type") || "";
      if (contentType.includes("text/csv")) {
        return await response.blob();
      }

      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error || data.message || "Request failed");
      }
      return data;
    } catch (error) {
      if (!navigator.onLine || (error.message && error.message.includes("Failed to fetch"))) {
        error.isOffline = true;
      }
      throw error;
    }
  },

  get(endpoint, params = {}, options = {}) {
    const query = new URLSearchParams(params).toString();
    const fullUrl = query ? `${endpoint}?${query}` : endpoint;
    return this.request(fullUrl, { method: "GET", ...options });
  },

  post(endpoint, body = {}, options = {}) {
    return this.request(endpoint, {
      method: "POST",
      body: JSON.stringify(body),
      ...options,
    });
  },

  put(endpoint, body = {}, options = {}) {
    return this.request(endpoint, {
      method: "PUT",
      body: JSON.stringify(body),
      ...options,
    });
  },

  patch(endpoint, body = {}, options = {}) {
    return this.request(endpoint, {
      method: "PATCH",
      body: JSON.stringify(body),
      ...options,
    });
  },

  delete(endpoint, body = {}, options = {}) {
    return this.request(endpoint, {
      method: "DELETE",
      body: JSON.stringify(body),
      ...options,
    });
  }
};
