import hashlib
import os
import secrets
import sys
import tempfile
import time
import unittest
from pathlib import Path

_TEST_TMP_DB = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_TEST_TMP_DB.close()
os.environ["DATABASE_PATH"] = _TEST_TMP_DB.name
os.environ["RVKS_ENV"] = "development"
os.environ["RVKS_COOKIE_SECURE"] = "false"
os.environ["RVKS_SECRET_KEY"] = secrets.token_urlsafe(48)
os.environ["RVKS_LOGIN_MAX_ATTEMPTS"] = "4"
os.environ["RVKS_LOGIN_LOCKOUT_SECONDS"] = "120"

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = Path(BASE_DIR).parent
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import config
import setup_admin
from app import app
from database import db
from routes.auth import create_token, hash_password, verify_password
from security import sanitize_csv_cell, validate_password_strength, validate_username


class TestSecurityControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.DB_FILE = _TEST_TMP_DB.name
        db.init_db()
        cls.admin_user = f"farmowner_{secrets.token_hex(3)}"
        cls.admin_pass = f"Strong!{secrets.token_urlsafe(14)}9X"
        cls.alt_pass = f"Rotated!{secrets.token_urlsafe(14)}8Z"
        os.environ["RVKS_NEW_ADMIN_USERNAME"] = cls.admin_user
        os.environ["RVKS_NEW_ADMIN_PASSWORD"] = cls.admin_pass
        os.environ["RVKS_NEW_ADMIN_FULL_NAME"] = "Test Farm Owner"
        assert setup_admin.cmd_setup() == 0

    @classmethod
    def tearDownClass(cls):
        for suffix in ("", "-wal", "-shm"):
            p = _TEST_TMP_DB.name + suffix
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

    def test_missing_or_weak_secret_fails_closed(self):
        orig = os.environ.get("RVKS_SECRET_KEY")
        try:
            os.environ.pop("RVKS_SECRET_KEY", None)
            with self.assertRaises(RuntimeError):
                config.get_secret_key()
            os.environ["RVKS_SECRET_KEY"] = "too-short"
            with self.assertRaises(RuntimeError):
                config.get_secret_key()
            os.environ["RVKS_SECRET_KEY"] = "REPLACE_WITH_RANDOM_48_BYTE_URLSAFE_SECRET"
            with self.assertRaises(RuntimeError):
                config.get_secret_key()
        finally:
            if orig is not None:
                os.environ["RVKS_SECRET_KEY"] = orig

    def test_scrypt_hashing_and_legacy_rejection(self):
        h1 = hash_password(self.admin_pass)
        h2 = hash_password(self.admin_pass)
        self.assertTrue(h1.startswith("scrypt:"))
        self.assertNotEqual(h1, h2, "Per-user random salt must produce distinct hashes")
        self.assertTrue(verify_password(h1, self.admin_pass))
        self.assertFalse(verify_password(h1, "wrong-password"))
        legacy_sha256 = hashlib.sha256(b"static_salt_example").hexdigest()
        self.assertFalse(verify_password(legacy_sha256, "example"))

    def test_username_and_password_policy(self):
        self.assertFalse(validate_username("admin")[0])
        self.assertFalse(validate_username("ab")[0])
        self.assertTrue(validate_username("owner_rvks_01")[0])
        self.assertFalse(validate_password_strength("short")[0])
        self.assertFalse(validate_password_strength("password123456")[0])
        self.assertTrue(validate_password_strength(self.admin_pass, self.admin_user)[0])

    def test_default_and_legacy_credentials_rejected(self):
        client = app.test_client()
        # Reject generic legacy username with arbitrary password
        res = client.post("/api/auth/login", json={"username": "admin", "password": secrets.token_urlsafe(8)})
        self.assertEqual(res.status_code, 401)
        # Reject wrong password for valid user
        res2 = client.post("/api/auth/login", json={"username": self.admin_user, "password": "WrongPassword!99"})
        self.assertEqual(res2.status_code, 401)

    def test_query_string_and_expired_tokens_rejected(self):
        client = app.test_client()
        valid_token = create_token(1, self.admin_user, "owner_admin", token_version=1)
        # Query string tokens must NOT be accepted
        res_qs = client.get(f"/api/dashboard/summary?token={valid_token}")
        self.assertEqual(res_qs.status_code, 401)
        # Expired tokens must NOT be accepted
        expired_token = create_token(1, self.admin_user, "owner_admin", token_version=1, ttl_seconds=-10)
        res_exp = client.get("/api/dashboard/summary", headers={"Authorization": f"Bearer {expired_token}"})
        self.assertEqual(res_exp.status_code, 401)

    def test_logout_revokes_token_immediately(self):
        client = app.test_client()
        login = client.post("/api/auth/login", json={"username": self.admin_user, "password": self.admin_pass})
        self.assertEqual(login.status_code, 200)
        token = login.get_json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        self.assertEqual(client.get("/api/auth/status", headers=headers).status_code, 200)
        logout = client.post("/api/auth/logout", headers=headers)
        self.assertEqual(logout.status_code, 200)
        # Reusing the revoked token must fail with 401
        self.assertEqual(client.get("/api/auth/status", headers=headers).status_code, 401)

    def test_cookie_csrf_enforcement(self):
        client = app.test_client()
        login = client.post("/api/auth/login", json={"username": self.admin_user, "password": self.admin_pass})
        self.assertEqual(login.status_code, 200)
        csrf = login.get_json()["csrf_token"]
        # GET works with HttpOnly cookie
        self.assertEqual(client.get("/api/auth/status").status_code, 200)
        # Mutating POST without X-CSRF-Token must be blocked with 403
        blocked = client.post("/api/auth/logout", json={})
        self.assertEqual(blocked.status_code, 403)
        # Mutating POST with matching X-CSRF-Token succeeds
        allowed = client.post("/api/auth/logout", json={}, headers={"X-CSRF-Token": csrf})
        self.assertEqual(allowed.status_code, 200)

    def test_password_rotation_invalidates_prior_sessions(self):
        client = app.test_client()
        login = client.post("/api/auth/login", json={"username": self.admin_user, "password": self.admin_pass})
        old_token = login.get_json()["token"]
        old_headers = {"Authorization": f"Bearer {old_token}"}
        chg = client.post(
            "/api/auth/change-password",
            json={"current_password": self.admin_pass, "new_password": self.alt_pass},
            headers=old_headers,
        )
        self.assertEqual(chg.status_code, 200)
        new_token = chg.get_json()["token"]
        # Old token invalidated immediately via token_version increment + jti revocation
        self.assertEqual(client.get("/api/auth/status", headers=old_headers).status_code, 401)
        # New token works
        self.assertEqual(client.get("/api/auth/status", headers={"Authorization": f"Bearer {new_token}"}).status_code, 200)
        # Rotate back so subsequent tests keep fixture consistent
        back = client.post(
            "/api/auth/change-password",
            json={"current_password": self.alt_pass, "new_password": self.admin_pass},
            headers={"Authorization": f"Bearer {new_token}"},
        )
        self.assertEqual(back.status_code, 200)

    def test_login_rate_limiting_lockout(self):
        client = app.test_client()
        # Use distinct spoofed test remote_addr via environ_base so other tests aren't affected
        env = {"REMOTE_ADDR": "198.51.100.77"}
        statuses = []
        for _ in range(5):
            r = client.post(
                "/api/auth/login",
                json={"username": self.admin_user, "password": "IncorrectPassword!1"},
                environ_base=env,
            )
            statuses.append(r.status_code)
        self.assertIn(429, statuses)

    def test_security_headers_and_no_wildcard_cors(self):
        client = app.test_client()
        res = client.get("/api/dashboard/summary", headers={"Origin": "https://evil.example.com"})
        self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(res.headers.get("X-Frame-Options"), "DENY")
        self.assertIn("Content-Security-Policy", res.headers)
        self.assertIn("no-store", res.headers.get("Cache-Control", ""))
        self.assertIsNone(res.headers.get("Access-Control-Allow-Origin"))

    def test_csv_formula_injection_neutralized(self):
        self.assertEqual(sanitize_csv_cell("=CMD|' /C calc'!A0"), "'=CMD|' /C calc'!A0")
        self.assertEqual(sanitize_csv_cell("+1+1"), "'+1+1")
        self.assertEqual(sanitize_csv_cell("-2+3"), "'-2+3")
        self.assertEqual(sanitize_csv_cell("@SUM(A1:A2)"), "'@SUM(A1:A2)")
        self.assertEqual(sanitize_csv_cell("Normal Name"), "Normal Name")
        self.assertEqual(sanitize_csv_cell(42), 42)

    def test_input_validation_and_safe_api_404(self):
        client = app.test_client()
        login = client.post("/api/auth/login", json={"username": self.admin_user, "password": self.admin_pass})
        headers = {"Authorization": f"Bearer {login.get_json()['token']}"}
        # Negative amount rejected with 400
        res = client.post(
            "/api/finance/expenses",
            json={"description": "Test", "amount": -50},
            headers=headers,
        )
        self.assertEqual(res.status_code, 400)
        # Malformed numeric rejected with 400 (not 500)
        res2 = client.post(
            "/api/birds/batches",
            json={"batch_name": "Bad Batch", "initial_quantity": "abc"},
            headers=headers,
        )
        self.assertEqual(res2.status_code, 400)
        # Unknown API route returns JSON 404 (not SPA HTML)
        res404 = client.get("/api/does-not-exist")
        self.assertEqual(res404.status_code, 404)
        self.assertTrue(res404.is_json)
        # Dotfile blocked
        res_dot = client.get("/.env")
        self.assertEqual(res_dot.status_code, 404)

    def test_frontend_has_no_prefilled_creds_or_localstorage_token(self):
        import re
        for rel in ("frontend/index.html", "frontend/pages/login.html"):
            content = (PROJECT_ROOT / rel).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"auto-?fill\s+admin", content, re.I))
            self.assertIsNone(
                re.search(r'<input[^>]+id=["\']login(?:Username|Password)["\'][^>]+value=["\'][^"\']+["\']', content, re.I)
            )
        api_js = (PROJECT_ROOT / "frontend/js/api.js").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r'localStorage\.setItem\(["\']rvks_token["\']', api_js))

    def test_strict_csp_vendored_chartjs_and_no_inline_handlers(self):
        import re
        client = app.test_client()
        res = client.get("/")
        csp = res.headers.get("Content-Security-Policy", "")
        self.assertIn("script-src 'self';", csp)
        self.assertNotIn("cdn.jsdelivr.net", csp)
        vendor_chart = PROJECT_ROOT / "frontend/assets/vendor/chart.umd.min.js"
        self.assertTrue(vendor_chart.is_file(), "Vendored Chart.js must exist")
        for html_file in (PROJECT_ROOT / "frontend").rglob("*.html"):
            txt = html_file.read_text(encoding="utf-8")
            self.assertNotIn("cdn.jsdelivr.net", txt, f"External CDN found in {html_file}")
            self.assertIsNone(
                re.search(r"\bon(?:click|submit|change|input|keydown|keyup|focus|blur|load)\s*=", txt, re.I),
                f"Inline event handler found in {html_file}",
            )


if __name__ == "__main__":
    unittest.main()
