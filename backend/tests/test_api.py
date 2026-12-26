import os
import secrets
import sys
import tempfile
import unittest

# Configure isolated environment BEFORE importing app/config
_TEST_TMP_DB = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_TEST_TMP_DB.close()
os.environ["DATABASE_PATH"] = _TEST_TMP_DB.name
os.environ["RVKS_ENV"] = "development"
os.environ["RVKS_COOKIE_SECURE"] = "false"
os.environ["RVKS_SECRET_KEY"] = secrets.token_urlsafe(48)
os.environ["RVKS_ADMIN_USERNAME"] = f"owner_{secrets.token_hex(4)}"
os.environ["RVKS_ADMIN_PASSWORD"] = f"Rvks!{secrets.token_urlsafe(16)}9A"

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from app import app
from database import db
from database.seed_data import seed
from routes.auth import create_token


class TestFarmAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.DB_FILE = _TEST_TMP_DB.name
        cls.client = app.test_client()
        cls.admin_user = os.environ["RVKS_ADMIN_USERNAME"]
        cls.admin_pass = os.environ["RVKS_ADMIN_PASSWORD"]

        db.init_db()
        seed()

        res = cls.client.post(
            "/api/auth/login",
            json={"username": cls.admin_user, "password": cls.admin_pass},
        )
        assert res.status_code == 200, f"Test login failed: {res.get_json()}"
        data = res.get_json()
        cls.admin_token = data.get("token")
        cls.headers = {"Authorization": f"Bearer {cls.admin_token}"}

        # Crafted Non-Admin / Worker Token to verify security rejection
        cls.non_admin_token = create_token(999, "worker_fake", "worker")

    @classmethod
    def tearDownClass(cls):
        for suffix in ("", "-wal", "-shm"):
            p = _TEST_TMP_DB.name + suffix
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

    def test_admin_login_success(self):
        """Configured admin can log in successfully and receive authentication token and HttpOnly cookie."""
        res = self.client.post(
            "/api/auth/login",
            json={"username": self.admin_user, "password": self.admin_pass},
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn("token", data)
        self.assertEqual(data["user"]["role"], "owner_admin")
        set_cookies = " ".join(res.headers.getlist("Set-Cookie"))
        self.assertIn("rvks_session=", set_cookies)
        self.assertIn("HttpOnly", set_cookies)

    def test_worker_login_forbidden_or_rejected(self):
        """Workers must NOT have user login access. Any non-admin credentials must fail."""
        res = self.client.post(
            "/api/auth/login",
            json={"username": "worker_nonexistent", "password": secrets.token_urlsafe(12)},
        )
        self.assertIn(res.status_code, [401, 403])

    def test_unauthenticated_request_rejected(self):
        """Unauthenticated requests to protected APIs must be rejected with 401."""
        anon_client = app.test_client()
        self.assertEqual(anon_client.get("/api/dashboard/summary").status_code, 401)
        self.assertEqual(anon_client.get("/api/workers").status_code, 401)

    def test_non_admin_role_denied_access_to_all_resources(self):
        """If a non-admin token is presented, access must be strictly denied with 403 Forbidden."""
        protected_endpoints = [
            "/api/dashboard/summary",
            "/api/workers",
            "/api/workers/attendance",
            "/api/workers/payments",
            "/api/finance/summary",
            "/api/feed/stock",
            "/api/reports/complete",
            "/api/admin/status",
            "/api/materials",
        ]
        for ep in protected_endpoints:
            res = self.client.get(ep, headers={"Authorization": f"Bearer {self.non_admin_token}"})
            self.assertEqual(res.status_code, 403, f"Endpoint {ep} should return 403 for non-admin")

    def test_dashboard_summary_returns_valid_kpis(self):
        """Admin dashboard returns complete real-time KPIs."""
        res = self.client.get("/api/dashboard/summary", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        for key in ("birds", "workers", "feed", "raw_materials", "eggs", "expenses"):
            self.assertIn(key, data)
        self.assertGreater(data["birds"]["total_birds"], 0)
        self.assertGreater(data["birds"]["edd_batch_1"], 0)

    def test_admin_worker_record_crud(self):
        """Admin has full control to create, view, edit, view history, and delete worker data records."""
        worker_payload = {
            "name": "Arun Kumar",
            "job_role": "Feed Assistant",
            "phone": "9000000001",
            "address": "South Shed Quarters",
            "date_of_joining": "2026-02-01",
            "salary_type": "Monthly",
            "salary_amount": 14000.0,
            "payment_status": "Pending",
            "payment_method": "UPI",
            "notes": "Night shift feed assistant",
        }
        res_create = self.client.post("/api/workers", json=worker_payload, headers=self.headers)
        self.assertEqual(res_create.status_code, 201)
        worker_id = res_create.get_json()["worker_id"]

        res_get = self.client.get(f"/api/workers/{worker_id}", headers=self.headers)
        self.assertEqual(res_get.status_code, 200)
        self.assertEqual(res_get.get_json()["worker"]["name"], "Arun Kumar")

        update_payload = dict(worker_payload, name="Arun Kumar M", job_role="Senior Feed Assistant", salary_amount=16000.0, status="Active")
        res_update = self.client.put(f"/api/workers/{worker_id}", json=update_payload, headers=self.headers)
        self.assertEqual(res_update.status_code, 200)

        res_history = self.client.get(f"/api/workers/{worker_id}/history", headers=self.headers)
        self.assertEqual(res_history.status_code, 200)
        self.assertIn("attendance", res_history.get_json())
        self.assertIn("payments", res_history.get_json())

        res_del = self.client.delete(f"/api/workers/{worker_id}", headers=self.headers)
        self.assertEqual(res_del.status_code, 200)

    def test_record_worker_attendance_and_payments(self):
        """Admin records attendance and payments for worker data records."""
        res_att = self.client.post(
            "/api/workers/attendance",
            json={
                "worker_id": 1,
                "date": "2026-09-20",
                "status": "Present",
                "check_in_time": "06:45",
                "check_out_time": "18:00",
                "notes": "Routine inspection",
            },
            headers=self.headers,
        )
        self.assertEqual(res_att.status_code, 200)

        res_pay = self.client.post(
            "/api/workers/payments",
            json={
                "worker_id": 1,
                "salary_period": "Sep 2026 Advance",
                "payment_date": "2026-09-21",
                "amount": 5000.0,
                "payment_method": "UPI",
                "status": "Paid",
                "notes": "Mid-month advance settlement",
            },
            headers=self.headers,
        )
        self.assertEqual(res_pay.status_code, 201)

    def test_feed_production_shortage_validation_api(self):
        """API returns 400 with detailed shortage description when materials are insufficient."""
        res = self.client.post(
            "/api/feed/produce",
            json={
                "feed_type": "Layer Feed",
                "quantity_produced": 1000000.0,
                "recipe_id": 1,
                "produced_by": "Farm Owner",
            },
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 400)
        data = res.get_json()
        self.assertIn("Feed production cannot continue", data["error"])
        self.assertIn("shortages", data)

    def test_reports_api_json_and_csv(self):
        """Admin can generate full reports and export CSV."""
        self.assertEqual(self.client.get("/api/reports/complete", headers=self.headers).status_code, 200)
        res_csv = self.client.get("/api/reports/complete?format=csv", headers=self.headers)
        self.assertEqual(res_csv.status_code, 200)
        self.assertEqual(res_csv.mimetype, "text/csv")
        self.assertIn(b"RVKS WEB", res_csv.data)

    def test_worker_payroll_calculations_and_advance_extra_tracking(self):
        """Test Worker Payroll automated balance, advance, extra bonus, and status lifecycle."""
        new_worker_res = self.client.post(
            "/api/workers",
            json={
                "name": "Ramesh Testing",
                "job_role": "Poultry Attendant",
                "phone": "9000000002",
                "salary_type": "Monthly",
                "salary_amount": 15000.0,
                "payment_status": "Pending",
                "payment_method": "Cash",
            },
            headers=self.headers,
        )
        self.assertEqual(new_worker_res.status_code, 201)
        w_id = new_worker_res.get_json()["worker_id"]

        adv_res = self.client.post(
            "/api/workers/payments",
            json={
                "worker_id": w_id,
                "payment_date": "2026-10-15",
                "salary_period": "Oct 2026",
                "payment_type": "Advance",
                "amount": 5000.0,
                "payment_method": "UPI",
                "notes": "Pre-due date advance",
            },
            headers=self.headers,
        )
        self.assertEqual(adv_res.status_code, 201)

        res_chk2 = self.client.get("/api/workers/payroll?month=2026-10", headers=self.headers)
        w_record = next(w for w in res_chk2.get_json()["payroll"] if w["worker_id"] == w_id)
        self.assertEqual(w_record["advance_paid"], 5000.0)
        self.assertEqual(w_record["remaining_amount"], 10000.0)
        self.assertEqual(w_record["payment_status"], "Partially Paid")

        extra_res = self.client.post(
            "/api/workers/payments",
            json={
                "worker_id": w_id,
                "payment_date": "2026-10-30",
                "salary_period": "Oct 2026",
                "payment_type": "Salary",
                "amount": 10000.0,
                "extra_amount": 2000.0,
                "extra_reason": "Bonus",
                "payment_method": "Bank Transfer",
                "notes": "Salary settlement + bonus",
            },
            headers=self.headers,
        )
        self.assertEqual(extra_res.status_code, 201)

        res_chk3 = self.client.get("/api/workers/payroll?month=2026-10", headers=self.headers)
        w_record = next(w for w in res_chk3.get_json()["payroll"] if w["worker_id"] == w_id)
        self.assertEqual(w_record["amount_already_paid"], 10000.0)
        self.assertEqual(w_record["advance_paid"], 5000.0)
        self.assertEqual(w_record["extra_amount_paid"], 2000.0)
        self.assertEqual(w_record["total_amount_paid"], 17000.0)
        self.assertEqual(w_record["remaining_amount"], 0.0)
        self.assertEqual(w_record["payment_status"], "Paid")

    def test_feed_raw_material_deal_lifecycle(self):
        """Test Feed Raw Material Deal creation, advance, partial, and final settlement."""
        res = self.client.post(
            "/api/raw-materials/deals",
            json={
                "supplier_id": 1,
                "material_id": 1,
                "deal_date": "2026-10-01",
                "quantity": 1000.0,
                "rate_per_unit": 30.0,
                "transport_cost": 0.0,
                "advance_paid": 10000.0,
                "payment_method": "UPI",
                "notes": "Bulk yellow maize deal",
            },
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 201)
        deal_id = res.get_json()["deal_id"]
        self.assertEqual(res.get_json()["payment_status"], "Partially Paid")

        pay1 = self.client.post(
            f"/api/raw-materials/deals/{deal_id}/payments",
            json={"payment_date": "2026-10-10", "payment_type": "Payment", "amount": 15000.0, "payment_method": "Bank Transfer"},
            headers=self.headers,
        )
        self.assertEqual(pay1.status_code, 201)
        self.assertEqual(pay1.get_json()["new_amount_pending"], 5000.0)

        pay2 = self.client.post(
            f"/api/raw-materials/deals/{deal_id}/payments",
            json={"payment_date": "2026-10-15", "payment_type": "Final Payment", "amount": 5000.0, "payment_method": "Bank Transfer"},
            headers=self.headers,
        )
        self.assertEqual(pay2.status_code, 201)
        self.assertEqual(pay2.get_json()["new_status"], "Paid")

    def test_worker_payments_page_isolation(self):
        """Worker Payroll endpoint must strictly return worker payroll data without feed data."""
        res = self.client.get("/api/workers/payroll?month=2026-10", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        summary = res.get_json()["summary"]
        self.assertNotIn("feed_reserves", summary)
        self.assertNotIn("raw_materials", summary)
        self.assertNotIn("suppliers", summary)


if __name__ == "__main__":
    unittest.main()
