# ICT BMC Café & Food & Beverage POS (`CFMS-BMC` v1.0)

Enterprise bilingual (**English / ខ្មែរ**) multi-outlet Café, Quick-Service, and Full-Service Restaurant POS & Back-Office platform built to the **`ICTBMC-FBPOS-SRS-2026-001`** Software Requirements Specification (`docs/ICT_BMC_Cafe_and_Food_Beverage_POS_SRS_v1.0.md`).

---

## Key Capabilities

- **16 End-to-End SRS Modules (`M01`–`M16`) & 72 PostgreSQL Tables:** All 136 functional requirements (`FR-001`–`FR-136`) have an automated acceptance test. Security, performance and integration items that are partial or deferred are listed in [`docs/TRACEABILITY.md`](docs/TRACEABILITY.md).
- **Dual-Currency Cambodia Operations (`USD` & `KHR`):** Snapshot exchange rate (`$1 = 4,000 ៛`), separate `USD` and `KHR` register drawer shifts, exact minor-unit bill splitting (`$10.00 / 3 -> $3.33 + $3.33 + $3.34`), KHQR provider webhook ingestion, and `04:00` `Asia/Phnom_Penh` trading-day cutoff rollover.
- **Live KDS, Expediter & Sanitized Public Pickup Board:** Deduplicated station routing (`Bar`, `Hot Kitchen`, `Pastry`), mandatory dietary/allergy acknowledgment gate, atomic `FEFO` lot ingredient deduction on ticket start (with oat milk / extra shot recipe deltas), and PII-free public pickup screen.
- **12-Role × 16-Module RBAC, TOTP 2FA & Immutable Audit:** Half-open `[valid_from, valid_until)` temporary grants, paired terminal enforcement, idle POS lock screen, independent supervisor override approvals, secret-redacting `audit_events`, binary magic-byte file verification (`.jpg`, `.png`, `.webp`, `.pdf`), and 15-minute AWS SigV4 presigned MinIO URLs.
- **18 SRS Reports (`RPT-01`–`RPT-18`) & Balanced Double-Entry GL:** A4 PDF (`ReportLab`), 80mm thermal receipts, native `.xlsx` (`openpyxl`) exports, and live balanced General Ledger (`101`–`503`).
- **Full Bilingual `EN / KM` UI & Hardware Scanner Support:** Instant English/Khmer Unicode switching (some notices and server error messages are still English), custom portal-rendered dropdowns (zero native OS `<select>` popups), light/dark themes, and `<50ms` HID keyboard-wedge barcode scanning.

---

## Architecture & Repository Layout

```text
CFMS-BMC/
├── backend/                     # FastAPI + Async SQLAlchemy 2.0 + Alembic + ReportLab/OpenPyXL
│   ├── alembic/                 # Baseline migration (72 tables) and later changes
│   ├── app/
│   │   ├── api/v1/              # Modular REST routers across all 16 SRS modules
│   │   ├── core/                # Settings, AsyncEngine, JWT/TOTP 2FA, 12-role RBAC matrix
│   │   ├── models/              # 64 SRS domain tables + 8 enterprise support tables
│   │   ├── schemas/             # Standardized ok() / error envelope serializers
│   │   └── services/            # POS pricing/split/FEFO engine, PDF/XLSX reports, MinIO, seeder
│   └── tests/                   # One test per acceptance criterion (test_ac_*.py) + end-to-end flows
├── frontend/                    # Next.js 15 App Router (output: "standalone") + Tailwind CSS
│   └── src/
│       ├── app/                 # Executive dashboard, POS/KDS/Billing/Shift/Stock workspaces & 16 modules
│       ├── components/          # AppShell, AuthProvider, custom UI primitives, 3-view RBAC Matrix
│       └── lib/                 # API client, HID barcode hook, bilingual EN/KM dictionary (km.json)
├── frontoffice/                 # Next.js 16 app for tablets and phones: tables, orders, kitchen queue, payments
├── nginx/
│   ├── nginx.conf               # Local HTTP reverse proxy (:80 -> frontend, frontoffice and backend)
│   └── nginx.tls.conf           # Production TLS 1.2/1.3 + HSTS blueprint
├── docs/                        # SRS v1.0, TRACEABILITY.md and BUILD_PLAN.md
├── .env.example                 # Root Docker & application environment template
├── ops/                         # Set-up, backup job and restore script
└── docker-compose.yml           # postgres, pg_backup, minio, backend, frontend, frontoffice, nginx
```

---

## Quick Start (Docker Compose)

1. **Windows: run the set-up.** It makes `.env` with random secrets and the https certificate, then builds and starts all 7 services:
   ```powershell
   powershell -ExecutionPolicy Bypass -File ops\setup.ps1
   ```
   Elsewhere: copy `.env.example` to `.env`, fill in the empty secrets, run `docker compose build`, make the certificate with `docker compose run --rm --no-deps -v ./nginx/certs:/certs backend python -m app.make_certificate /certs <address of this computer>`, then `docker compose up -d`.

2. **Choose the administrator's password.** Nobody can sign in before that:
   ```bash
   docker compose exec backend python -m app.set_password admin
   ```
   Then give each person a temporary password in **Staff Accounts > New Password**. They choose their own at the first sign-in.

3. **Open the live services:**

   | Service | URL | Notes |
   |---|---|---|
   | **Web Application (nginx)** | http://localhost:8081 on this computer, `https://<its address>:8443` on others | The only entrance: UI, `/api/v1`, `/health/ready` and stored files |
   | **Front office** | http://localhost:8081/frontoffice | For tablets and phones on the floor; see `frontoffice/README.md` |
   | **API documentation** | http://localhost:8081/docs | Swagger, on this computer only |
   | **PostgreSQL 16** | `localhost:5433`, from this computer only | `cfms` and the password in `.env` (DB: `cfms_bmc`) |

---

### Quick sign-in while testing

`QUICK_LOGIN=true` in `.env`, then `docker compose up -d backend`, shows one button per account on both sign-in pages. They sign in **without a password**, but only at `http://localhost:8081` on the computer that runs the system; no other device can use them. Set it back to `false` before real use.

### Tablets and phones: trust the café's certificate once

The system makes its own certificate, so each device asks about it until it trusts it. On the device, open `https://<address of the computer>:8443/cafe-certificate.crt`, then:

- **Android:** Settings > Security > Encryption & credentials > Install a certificate > CA certificate.
- **iPad and iPhone:** install the downloaded profile in Settings, then switch it on in General > About > Certificate Trust Settings.
- **Windows:** open the file > Install Certificate > Current User > *Trusted Root Certification Authorities*.

The certificate is valid only for this computer and private network addresses. `nginx/certs/ca.key` signs it: never share that file. Run `ops/setup.ps1` again when the computer's address changed or before the certificate ends (about 27 months); the devices need nothing new. Give the computer a fixed address in the router. Windows Firewall may ask to allow the connection; allow private networks only.

---

## Demo Staff Accounts

When `AUTO_SEED=true`, the platform seeds two outlets (`PP01` BKK1 Flagship Café and `SR01` Siem Reap Riverside), paired terminals, menu items, modifiers, recipes, FEFO lots, worked orders, and **11 role-specific accounts** (all using password `Admin@2026!`). **That password is public, so it works only with `ALLOW_DEMO_LOGINS=true`**, for development and demos:

| Login Name | Role Code | Role Title | Default Outlet |
|---|---|---|---|
| `admin` | `ADM` | Merchant Administrator | `PP01` & `SR01` |
| `supervisor` | `LEAD` | Shift Supervisor | `PP01` & `SR01` |
| `cashier` | `CASH` | Cashier | `PP01` |
| `server` | `WAIT` | Server / Order Taker | `PP01` |
| `barista` | `COOK` | Barista / Line Cook | `PP01` |
| `chef` | `CHEF` | Kitchen / Recipe Manager | `PP01` |
| `stock` | `STOCK` | Inventory Controller | `PP01` |
| `buyer` | `BUY` | Purchasing Officer | `PP01` |
| `menu` | `MENU` | Menu & Pricing Manager | `PP01` |
| `finance` | `FIN` | Accountant / Finance Officer | `PP01` & `SR01` |
| `auditor` | `AUD` | Auditor (Read-Only) | `PP01` & `SR01` |

---

### Good to know when trying it out

- **QR payments** stay pending until the provider confirms them. No provider is connected, so set `PAYMENT_TEST_MODE=true` in `.env` to have the till confirm them for you. Never do this in production.
- **Approvals need a second person.** For example, a refund asked for by `cashier` is approved by `supervisor`, and a purchase order by `buyer` is also approved by `supervisor`.
- **Upgrading an existing database:** migration `20261225_0002` stops if a table or drawer is already open twice. Close one of the two and run it again.

### One year of sample history

To see the dashboard and reports with real volume, load about 25,000 sample orders with their payments, stock, shifts and journals. It adds records dated before the first existing order, runs once per database, and has no undo, so make a backup first:

```powershell
docker compose exec backend python -m app.services.demo_year
docker compose exec backend python -m app.services.demo_year --load
```

The first command only shows the period.

### Staff alerts by Telegram, webhook, SMS and email

An administrator sets them up in **Settings > Messaging**: enter the recipients and the key, switch the channel on, save, then send a test message. Alerts: low stock, unconfirmed payments, late kitchen tickets, drawer differences, and orders ready. Failed messages are tried again for about an hour and a half; the list on the same page shows every outcome.

- **Telegram:** create a bot with `@BotFather`, add it to the group, and use the group's chat ID.
- **SMS:** a Twilio account, or any gateway that accepts a JSON POST with a bearer key.
- **Email:** the SMTP server of your provider.
- **Webhook:** check `X-CFMS-Signature`. It is `sha256=` plus the HMAC-SHA256, made with your signing key, of the `X-CFMS-Timestamp` value, a dot, and the request body. `X-CFMS-Delivery` stays the same when a message is tried again.

Keys are stored encrypted and never shown again. Set `MESSAGING_ENABLED=false` on test copies and restore drills, so nobody gets real messages.

---

## 16 SRS Modules & Primary Routes

| Code | Module | Primary Workspaces & Routes |
|---|---|---|
| `M01 / IAM` | Outlet Administration & Access | `/settings`, `/account`, `/iam/outlets`, `/iam/terminals`, `/iam/users`, `/iam/grants` |
| `M02 / MNU` | Menu, Variants & Modifiers | `/mnu/menu-items`, `/mnu/variants`, `/mnu/modifier-groups`, `/mnu/options` |
| `M03 / PRC` | Price Books, Offers & Charges | `/prc/price-books`, `/prc/offers`, `/prc/charges`, `/prc/overrides` |
| `M04 / FLR` | Dining Areas & Table Service | `/flr/areas`, `/flr/dining-tables`, `/flr/table-sessions`, `/flr/seat-allocations` |
| `M05 / ORD` | Order Entry & Fulfillment | `/ord/workspace` (**Quick Sale POS**), `/ord/orders`, `/ord/order-lines`, `/ord/handoffs` |
| `M06 / KDS` | Kitchen & Barista Display | `/kds/workspace` (**Expediter & Live KDS**), `/kds/stations`, `/kds/tickets`, `/kds/remakes` |
| `M07 / BIL` | Checks, Splitting & Receipts | `/bil/workspace` (**Split & Settle**), `/bil/checks`, `/bil/splits`, `/bil/receipts` |
| `M08 / PAY` | Dual-Currency Tenders & Refunds | `/pay/tenders`, `/pay/payment-events`, `/pay/refunds`, `/pay/fx-rates` |
| `M09 / REC` | Recipes, Batch Prep & Usage | `/rec/recipes`, `/rec/components`, `/rec/prep-batches`, `/rec/usage-events` |
| `M10 / INV` | Ingredients & FEFO Lot Stock | `/inv/workspace` (**Replenishment**), `/inv/ingredients`, `/inv/lots`, `/inv/movements` |
| `M11 / PUR` | Purchasing, GRN & Transfers | `/pur/suppliers`, `/pur/purchase-orders`, `/pur/goods-receipts`, `/pur/transfers` |
| `M12 / CNT` | Waste & Blind Stock Counts | `/cnt/waste`, `/cnt/counts`, `/cnt/count-lines`, `/cnt/adjustments` |
| `M13 / CRM` | Customers, Loyalty & Consent | `/crm/customers`, `/crm/loyalty-rules`, `/crm/point-events`, `/crm/consents` |
| `M14 / DLV` | Pickup Queue & Delivery Partners | `/pickup-board` (**Public Display**), `/dlv/channel-orders`, `/dlv/partner-settlements` |
| `M15 / FIN` | Shift Close & Double-Entry GL | `/fin/workspace` (**Close Register**), `/fin/shifts`, `/fin/closings`, `/fin/journals` |
| `M16 / RPT` | 18 Reports, Audit & Device Jobs | `/reports` (**18 Reports + GL**), `/rpt/report-runs`, `/rpt/audit-events`, `/rpt/device-jobs` |

---

## Local Development & Verification

### Backend (Python 3.12+)

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Verify Alembic migration lineage
python -m alembic history

# Run end-to-end SRS acceptance test suite
python -m pytest -v

# Start local API server
uvicorn app.main:app --reload --port 8010
```

### Frontend (Node.js 22+ & pnpm)

```bash
cd frontend
pnpm install

# Run TypeScript type-check
pnpm exec tsc --noEmit

# Start Next.js development server
pnpm dev
```

### Backups and restore

The `pg_backup` container ([`ops/backup.sh`](ops/backup.sh)) does this by itself:

- **Every 10 minutes** it saves the whole database, if something was written since the last time, and the stored pictures and documents, if they changed. A file counts only after it was read back and holds the tables.
- **It keeps** the last 12 backups, then one per hour for 24 hours, then one per day for 14 days.
- **It copies** each new backup to a normal folder, `./backups` unless `BACKUP_FOLDER` in `.env` names another one. There it keeps fewer: the last 3, 6 hourly and 14 daily.
- **Once a day it practises a restore** of the newest backup in a throwaway database server without network or application, so nothing can reach guests, the kitchen or a payment provider.
- **It warns** once a day in the notifications, and by Telegram, SMS and so on if *Backup problems* is ticked there, when there was no good backup for an hour, the copy failed or the practice restore failed. *Settings > System & Backups* shows the state.
- **After a total loss** the backups of the earlier database server move to a folder `earlier_…` and are never deleted automatically.

**Point `BACKUP_FOLDER` at another disk** (a USB disk, or a folder that is copied elsewhere), then run `docker compose up -d pg_backup`. On the same disk, one broken disk takes the system and every backup. The files hold guest names and phone numbers and are not encrypted, so keep them private.

**Keep a copy of `.env` somewhere safe.** It is not in the backups. Passwords from the time of the backup come back with a restore, and everybody signs in again. Without the same `JWT_SECRET_KEY` and `MESSAGING_SECRET_KEY`, staff PINs and saved message tokens must be entered again.

Restore (Windows PowerShell). It asks for the backup and for the word RESTORE, saves the present data first and takes a minute or two:

```powershell
powershell -ExecutionPolicy Bypass -File ops\restore.ps1          # choose a backup from the list
powershell -ExecutionPolicy Bypass -File ops\restore.ps1 -Undo    # go back to the data from before the last restore
```

On a new computer: get the project, put back `.env`, put the backup files into the backup folder, run `docker compose up -d --build`, wait until you can open the sign-in page, then run the restore. On a copy made for practice, set `MESSAGING_ENABLED=false` first so nobody gets real messages.

```bash
docker compose exec pg_backup sh /ops/backup.sh now     # make a backup right away
docker compose exec pg_backup sh /ops/backup.sh test    # practise a restore right away
docker compose logs pg_backup                           # what it did
```

# List verified backup archives
docker compose exec backend ls -lh /backups
```
