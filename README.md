# RVKS WEB
### Poultry Farm Management System

A practical livestock and on-farm feed mill operations platform for **RVKS WEB**, designed for family poultry farm management and feed production.

---

## Key Features

### 1. Farm Owner Dashboard & Localization
- Touch-optimized daily workflows for Mortality, Egg Production, Attendance, Feed Usage, and Feed Production.
- Localized standards: Currency (**₹ INR**), Dates (**DD-MM-YYYY**, Asia/Kolkata timezone).

### 2. Live Flock Population & Mortality Management
- Tracks Chicks, Layers, EDD, and custom bird batches.
- Audit-proof bird movement ledger (Initial Stock, Mortality, Sales, Transfers, Adjustments).
- Atomic mortality logging with database check constraints preventing negative counts and triggering high-mortality alerts.

### 3. Egg Production & Sales
- Daily collection logs tracking good, broken, damaged, sold, and remaining eggs.
- Automatic revenue calculation and 14-day production/sales trend charts.

### 4. Feed Mill & Self-Formulated Feed Production
- Custom feed recipes with configurable ingredient percentages.
- Stock shortage prevention engine that halts milling when raw materials are insufficient.
- Automated cost-per-kg accounting (raw materials, labour, electricity, other costs).

### 5. Raw Material Deals & Supplier Tracking
- Tracks raw material deals, deliveries, advances, partial/final payments, transport costs, and payment history.
- Complete supplier purchase history and pending balances.

### 6. Workers, Attendance & Payroll
- Worker profiles with daily, weekly, and monthly salary types.
- Daily and bulk attendance tracking with duplicate prevention (1 record per worker per day).
- Automated payroll calculations covering regular salary, advances, extra/bonus payments, due dates, and remaining balances.

### 7. Financial Summary & Reports
- Net balance tracking (`Net Balance = Total Income - Total Expenses`).
- Multi-dimensional reports with CSV export (protected against spreadsheet formula injection) and print view.

### 8. Progressive Web App (PWA) & Offline Sync
- Installable on Android devices via browser *Add to Home Screen*.
- Offline queue stored in IndexedDB with automatic synchronization to `/api/sync` when online.

---

## Security & Access Control

- **Single-Role Architecture**: Only the **Farm Owner / Admin** has login access. Workers are strictly internal data records managed by the owner.
- **No Default Credentials**: Hardcoded/default credentials are prohibited. The Farm Owner must configure a unique username and strong password (minimum 12 characters).
- **Secure Authentication & Sessions**:
  - Salted `scrypt` password hashing (`werkzeug.security`).
  - Signing secret loaded exclusively from `RVKS_SECRET_KEY` (application fails closed if missing or weak).
  - `HttpOnly`, `SameSite=Lax`, `Secure` (production) session cookies with CSRF token verification (`X-CSRF-Token`) and origin checking.
  - Immediate server-side session revocation on logout, password rotation, or "Sign Out All Sessions".
  - Login brute-force rate limiting and temporary lockout (`429 Too Many Requests`).
- **Hardened API & Frontend**: Restricted CORS allowlist, HTTP security headers (CSP, `X-Frame-Options: DENY`, `nosniff`, `Cache-Control: no-store` on `/api/`), HTML output escaping, parameterized SQL queries, input validation, and CSV formula sanitization.

---

## Getting Started

### Option A: Local Setup

1. **Prerequisites**: Python 3.12+ (or 3.10+).
2. **Install Dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```
3. **Configure Environment Variables**:
   Copy `.env.example` to `.env` and generate a cryptographically random signing secret:
   ```powershell
   Copy-Item .env.example .env
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```
   Set `RVKS_SECRET_KEY` in `.env` to the generated value. For local HTTP-only development, set `RVKS_ENV=development` and `RVKS_COOKIE_SECURE=false`. Never commit `.env`.
4. **Configure the Farm Owner / Admin Account**:
   ```powershell
   python backend/setup_admin.py setup
   ```
   Follow the interactive prompts to choose a unique username and strong password (at least 12 characters).
   - To replace/rotate an existing administrator's credentials without deleting operational data:
     ```powershell
     python backend/setup_admin.py rotate
     ```
   - To disable and invalidate accounts with legacy/weak password hashes:
     ```powershell
     python backend/setup_admin.py invalidate-legacy
     ```
5. **Start the Server**:
   ```powershell
   python backend/app.py
   ```
6. **Open in Browser**:
   Visit `http://127.0.0.1:5000`.

### Option B: Docker Deployment

1. Copy `.env.example` to `.env` and populate `RVKS_SECRET_KEY` (with `RVKS_ENV=production`).
2. Start the container (runs as a non-root user under Gunicorn with dropped capabilities and read-only root filesystem):
   ```bash
   docker compose up --build -d
   ```
3. Configure the administrator account inside the container:
   ```bash
   docker compose exec rvks_web python backend/setup_admin.py setup
   ```
4. Serve behind an HTTPS reverse proxy (e.g., Caddy or Nginx) when accessing outside localhost so `Secure` cookies remain enabled.

---

## Running Automated Tests

All tests use **isolated temporary SQLite databases** and never modify operational data:

```powershell
python -m unittest backend/tests/test_farm_logic.py
python -m unittest backend/tests/test_api.py
python -m unittest backend/tests/test_security.py
```

---

## Preventive Security Setup (Git Hooks & GitHub)

### Install Gitleaks Pre-Commit Hook (Windows PowerShell)
```powershell
winget install --id Gitleaks.Gitleaks -e
powershell -ExecutionPolicy Bypass -File scripts/install-hooks.ps1
```

### Recommended GitHub Repository Settings
Configure the following in GitHub **Settings -> Code security** (never expose secrets in commits):
- **Secret scanning**: Enabled
- **Push protection**: Enabled
- **Dependabot alerts**: Enabled
- **Dependabot security updates**: Enabled
- **Private vulnerability reporting**: Enabled

Automated workflows in `.github/workflows/` run Gitleaks (`secret-scan.yml`) and `pip-audit` + OSV-Scanner (`dependency-scan.yml`) with minimal `contents: read` permissions.

---

## Database Backup & Restore

Store backups in a secure, private location **outside** the Git repository:

```powershell
Copy-Item backend\database\farm.db C:\secure-backups\farm_backup.db
```

See [SECURITY.md](SECURITY.md) for vulnerability reporting guidelines.
