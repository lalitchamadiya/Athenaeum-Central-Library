# Athenaeum — Professional Library Management System (Django)

A complete, production-ready Library Management System built with **Django 5.2**, **Bootstrap 5**, **Chart.js**, **Pillow**, **QRCode**, **ReportLab (PDF)**, and **OpenPyXL (Excel)**.

---

## Key Features

### 1. Authentication & Role-Based Access Control (`apps.accounts`)
- Custom `User` model with three roles: **Administrator**, **Librarian**, and **Member**.
- Auto-generated unique **Library ID** (`LIB-2026-0001`).
- Configurable membership tiers (**Standard**, **Student**, **Faculty**, **Premium**) with distinct borrowing limits, loan durations, and renewal quotas.
- Self-registration, sign in/out, profile editing with avatar upload, and password change.
- **Printable Digital Library Card** with server-generated **QR code**.
- Staff member management console: create, edit, suspend/activate, and renew memberships (+1 year).

### 2. Catalog Management (`apps.catalog`)
- Full bibliographic metadata: title, subtitle, ISBN-13, multiple authors, category/subject, publisher, edition, language, year, pages, call number, tags, description, and cover image.
- Individual physical **Book Copies** (`BookCopy`) with auto-generated accession/barcode numbers, shelf locations, condition tracking, pricing, and live availability status.
- Multi-facet search and filtering (keyword, subject, availability, sorting) with pagination.
- **Book Reviews & Ratings** (1–5 stars, one review per member per title).
- **Personal Reading List / Wishlist**.
- Dedicated taxonomy console to manage Categories, Authors, Publishers, and Shelf Locations.
- Auto-generated **QR code** on every book detail page.

### 3. Atomic Circulation Engine (`apps.circulation`)
- All checkout, check-in, renewal, hold, and payment actions run inside `transaction.atomic()` with row-level `select_for_update()` locking.
- **Issue / Checkout**: validates membership status, tier borrowing cap, unpaid fine block limit, and reservation exclusivity.
- **Return / Check-In**: records return condition, calculates overdue days & fines (respecting grace period), supports marking copies as lost (replacement fee), and **automatically assigns returned copies to the next member in the FIFO reservation queue**.
- **Renewals**: respects max renewals and blocks renewal when another member has a hold.
- **Fines & Payments**: automated overdue charges, manual damage/lost fines, partial or full payment recording (Cash, Card, Online/UPI), waive workflow, and **printable PDF receipts** (`ReportLab`).
- **In-App Notifications**: real-time badge counter and notification center.
- **Scheduled Maintenance Command**: `python manage.py send_reminders` syncs overdue statuses, dispatches due-soon reminders, and expires stale pickup holds.

### 4. Dashboards, Analytics, Reports & Audit Log (`apps.dashboard`)
- **Public Landing Page**: editorial hero with live search, library stats, featured picks, subject cards, and recent arrivals.
- **Staff / Admin Dashboard**: live KPI cards, **Chart.js** 14-day circulation trend, category doughnut chart, inventory status bar chart, overdue watchlist, and activity feed.
- **Member Dashboard**: active loans with due-date countdowns, hold queue status, unpaid fines, notifications, and personalized recommendations.
- **Reports & Exports**: date-range filterable reports exported to **CSV**, **Excel (`.xlsx`)**, and **PDF**:
  - Circulation & Loans
  - Fines & Payments
  - Catalog Inventory
  - Members Directory
- **Immutable Audit Log** & DB-backed **Library Settings** (name, contact info, hours, currency symbol, fine/day, grace days, fine block threshold, hold expiry).
- Customized **Django Admin** console at `/admin/`.

---

## Project Structure

```
f:\Django\LMS\
├── manage.py
├── requirements.txt
├── .env.example
├── config/                  # Settings, URLs, WSGI/ASGI
├── apps/
│   ├── accounts/            # Custom User, RBAC decorators, QR ID card
│   ├── catalog/             # Books, copies, authors, categories, shelves, reviews, wishlist
│   ├── circulation/         # Loans, holds, fines, PDF receipts, notifications, send_reminders
│   └── dashboard/           # Home, dashboards, charts, CSV/XLSX/PDF exports, audit log, seed_data
├── static/
│   ├── css/app.css          # Editorial forest-emerald design system
│   └── js/app.js            # Sidebar toggle, alert auto-dismiss, confirmations
├── templates/               # Responsive Bootstrap 5 templates
└── media/                   # Uploaded & procedurally generated book covers
```

---

## Quick Start

```bash
# 1. Install dependencies (if using a fresh virtual environment)
pip install -r requirements.txt

# 2. Configure environment (optional — safe dev defaults are included)
copy .env.example .env

# 3. Apply database migrations
python manage.py migrate

# 4. Seed realistic sample data & generated hardcover PNG book covers
python manage.py seed_data

# 5. Start the development server
python manage.py runserver
```

Visit **http://127.0.0.1:8000/** in your browser.

---

## Demo Accounts (created by `seed_data`)

| Role      | Username    | Password      |
|-----------|-------------|---------------|
| Admin     | `admin`     | `admin12345`  |
| Librarian | `librarian` | `lib12345`    |
| Member    | `alice`     | `member12345` |

---

## Useful Commands

```bash
# Run automated test suite
python manage.py test

# Sync overdue loans, send due-soon reminders, expire stale reservations
python manage.py send_reminders

# System health check
python manage.py check
```
