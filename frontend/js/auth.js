// RVKS WEB - Farm Owner / Admin Authentication Controller (Cookie + CSRF)
import { Api } from "./api.js";
import { showToast } from "./utils.js";

export const Auth = {
  user: null,

  getCurrentUser() {
    return this.user || Api.getUser();
  },

  isLoggedIn() {
    const user = Api.getUser();
    return Api.isLoggedIn() && user && (user.role === "owner_admin" || user.role === "admin");
  },

  async restoreSession() {
    try {
      const res = await Api.get("/api/auth/me", {}, { suppressAuthEvent: true });
      if (res && res.user && (res.user.role === "owner_admin" || res.user.role === "admin")) {
        Api.setUser(res.user);
        Auth.user = res.user;
        return res.user;
      }
    } catch {
      Api.clearAuth();
      Auth.user = null;
    }
    return null;
  },

  async handleLogin(e) {
    if (e) {
      e.preventDefault();
      e.stopPropagation();
    }
    const usernameInput = document.getElementById("loginUsername");
    const passwordInput = document.getElementById("loginPassword");
    const username = usernameInput ? usernameInput.value.trim() : "";
    const password = passwordInput ? passwordInput.value : "";

    if (!username || !password) {
      showToast("Missing Credentials", "error", "Please enter Admin username and password.");
      return false;
    }

    const submitBtn = document.getElementById("btnLoginSubmit") || document.querySelector("#formLogin button[type='submit']");
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.innerText = "Authenticating Admin...";
    }

    try {
      const res = await Api.post("/api/auth/login", { username, password });

      if (!res.user || (res.user.role !== "owner_admin" && res.user.role !== "admin")) {
        throw new Error("Access denied. Only Farm Owner / Admin can access this system.");
      }

      if (res.csrf_token) {
        Api.setCsrfToken(res.csrf_token);
      }
      Api.setUser(res.user);
      Auth.user = res.user;

      if (passwordInput) {
        passwordInput.value = "";
      }

      showToast("Login Successful", "success", "Welcome back, Farm Owner!");
      Auth.checkAuth();
    } catch (err) {
      console.error("[RVKS] Login error:", err.message || "Authentication failed");
      const errMsg = err.message || "";
      if (errMsg.toLowerCase().includes("too many")) {
        showToast("Account Temporarily Locked", "error", errMsg);
      } else if (
        errMsg.toLowerCase().includes("invalid") ||
        errMsg.toLowerCase().includes("credential") ||
        errMsg.toLowerCase().includes("password") ||
        errMsg.toLowerCase().includes("401")
      ) {
        showToast("Invalid username or password", "error", "Please check your admin credentials and try again.");
      } else if (errMsg.toLowerCase().includes("access denied")) {
        showToast("Access Denied", "error", "Admin / Farm Owner access only.");
      } else {
        showToast("Login Failed", "error", errMsg || "Check server or credentials.");
      }
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.innerText = "Sign In to Admin Dashboard";
      }
    }
    return false;
  },

  async handleChangePassword(e) {
    if (e) e.preventDefault();
    const curEl = document.getElementById("currentPasswordInput");
    const newEl = document.getElementById("newPasswordInput");
    const cfmEl = document.getElementById("confirmNewPasswordInput");
    const current_password = curEl ? curEl.value : "";
    const new_password = newEl ? newEl.value : "";
    const confirm_password = cfmEl ? cfmEl.value : "";

    if (new_password !== confirm_password) {
      showToast("Password Mismatch", "error", "New password and confirmation do not match.");
      return false;
    }

    try {
      const res = await Api.post("/api/auth/change-password", { current_password, new_password });
      if (res.csrf_token) {
        Api.setCsrfToken(res.csrf_token);
      }
      if (curEl) curEl.value = "";
      if (newEl) newEl.value = "";
      if (cfmEl) cfmEl.value = "";
      showToast("Password Updated", "success", "All previous sessions have been invalidated.");
    } catch (err) {
      showToast("Password Update Failed", "error", err.message || "Could not update password.");
    }
    return false;
  },

  async revokeAllSessions() {
    try {
      await Api.post("/api/auth/sessions/revoke-all", {});
      Api.clearAuth();
      Auth.user = null;
      Auth.checkAuth();
      showToast("Sessions Revoked", "success", "All active sessions have been signed out.");
    } catch (err) {
      showToast("Revocation Failed", "error", err.message || "Unable to revoke sessions.");
    }
  },

  async checkAuth(onLoggedInCallback) {
    let user = Api.getUser();
    const loginView = document.getElementById("loginView");
    const appView = document.getElementById("appView");

    if (!user) {
      user = await Auth.restoreSession();
    }

    if (user && (user.role === "owner_admin" || user.role === "admin")) {
      Auth.user = user;

      const userNameEl = document.getElementById("currentUserName");
      if (userNameEl) userNameEl.innerText = user.full_name || user.username || "Farm Owner";

      const userRoleEl = document.getElementById("currentUserRole");
      if (userRoleEl) userRoleEl.innerText = "Owner / Admin";

      const profileUsernameEl = document.getElementById("profileUsername");
      if (profileUsernameEl) profileUsernameEl.innerText = user.username || "-";

      const profileFullNameEl = document.getElementById("profileFullName");
      if (profileFullNameEl) profileFullNameEl.innerText = user.full_name || user.username || "Farm Owner (Admin)";

      if (loginView) loginView.style.display = "none";
      if (appView) appView.style.display = "flex";

      document.querySelectorAll(".admin-only").forEach(el => el.style.display = "");

      if (typeof onLoggedInCallback === "function") {
        onLoggedInCallback(user);
      } else if (window.onAuthSuccess) {
        window.onAuthSuccess(user);
      }
    } else {
      Auth.user = null;
      if (loginView) loginView.style.display = "flex";
      if (appView) appView.style.display = "none";
    }
  },

  applyRoleVisibility() {
    document.querySelectorAll(".admin-only").forEach(el => el.style.display = "");
  },

  async logout() {
    try {
      await Api.post("/api/auth/logout", {}).catch(() => {});
    } catch {
      // Ignore network errors on logout
    }
    Api.clearAuth();
    Auth.user = null;
    const uEl = document.getElementById("loginUsername");
    const pEl = document.getElementById("loginPassword");
    if (uEl) uEl.value = "";
    if (pEl) pEl.value = "";
    const loginView = document.getElementById("loginView");
    const appView = document.getElementById("appView");
    if (loginView) loginView.style.display = "flex";
    if (appView) appView.style.display = "none";

    showToast("Logged Out Successfully", "success", "See you again!");
  }
};

window.addEventListener("auth:unauthorized", () => {
  Api.clearAuth();
  Auth.user = null;
  const loginView = document.getElementById("loginView");
  const appView = document.getElementById("appView");
  if (loginView) loginView.style.display = "flex";
  if (appView) appView.style.display = "none";
  showToast("Session Expired", "warning", "Your session has expired. Please log in again.");
});

window.handleLogin = Auth.handleLogin.bind(Auth);
window.handleChangePassword = Auth.handleChangePassword.bind(Auth);
window.revokeAllSessions = Auth.revokeAllSessions.bind(Auth);
window.logout = Auth.logout.bind(Auth);
window.checkAuth = Auth.checkAuth.bind(Auth);
