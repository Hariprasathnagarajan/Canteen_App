# VDart Cafe - Canteen Management System

A full-stack canteen management system built for VDart to handle cafeteria operations including menu management, order processing, token-based payments, and administrative controls.

## Tech Stack

### Backend (Django)
- **Framework**: Django 5.2.9 (Python)
- **API**: Django REST Framework 3.16.1
- **Authentication**: Session-based authentication with CSRF protection
- **Database**: SQLite (development) / PostgreSQL (production) with `dj-database-url`
- **Storage**: WhiteNoise for static files, local filesystem for media
- **CORS**: django-cors-headers for cross-origin requests
- **Configuration**: python-decouple for environment variables
- **WSGI/ASGI**: Gunicorn/Uvicorn compatible

### Frontend (React + Vite)
- **Framework**: React 18.3.1 with Vite 6.0.11
- **Routing**: React Router DOM 6.28.0
- **Styling**: Tailwind CSS 3.4.17
- **HTTP Client**: Axios 1.7.9
- **UI Components**: Framer Motion for animations, Lucide React for icons
- **Notifications**: React Toastify
- **Testing**: Vitest (unit), Playwright (E2E)

### Infrastructure & Deployment
- **Backend Hosting**: Render (with `render.yaml`)
- **Frontend Hosting**: Netlify (with `netlify.toml`)
- **Build**: Custom `build.sh` script for deployment

## Key Features & Techniques

### Frontend and Backend Data Operations

The application exposes the relevant create, read, update, and lifecycle actions in both the role-based React screens and Django REST API:

| Resource | Frontend and API operations |
|---|---|
| Users | List/view, create, update, deactivate (soft delete), restore, and bulk actions under `/api/admin/users/`. |
| Menu items | List/view, create, update availability/details, and soft-delete under `/api/staff/menu/`. |
| Offices and entities | List/view, create, update, and deactivate under `/api/admin/offices/` and `/api/admin/entities/`. Kitchens are office-owned: they are created with an office and exposed as read-only records. |
| Orders | Place and list orders, view receipts, cancel eligible orders, and transition kitchen status under the employee/guest/staff routes. Orders cannot be deleted because they are required for auditing and token integrity. |
| Token allocations and finance records | Read and manage through their admin/finance screens and API endpoints, subject to role permissions and audit rules. |

Deletes for historical or linked records are intentionally restricted or implemented as deactivation/soft deletion; the UI should use the resource's lifecycle action instead of assuming every record can be hard-deleted.

### User Management
- Role-based access control (Admin, Staff Admin, Staff, Employee, Guest)
- Custom user model with shift-based categorization (Day/Mid/Night)
- Office and Kitchen hierarchy management
- Password management with default password enforcement and reset workflows
- Soft-delete functionality for users

### Token-Based Ordering System
- Monthly token allocation per user based on shift
- Token balance tracking with cycle-based resets (configurable by day of month)
- Order placement deducts tokens from user balance
- Token refunds on order cancellation/decline
- Transaction ledger for financial tracking

### Menu & Order Management
- Multi-kitchen support with kitchen-specific menus
- Menu items with categories (Meal, Snack, Beverage) and veg/non-veg classification
- Order workflow: Pending → Approved → Completed/Declined/Cancelled
- Staff can approve/decline orders with real-time updates
- Receipt generation
- Bulk import functionality for menu items and users (CSV, JSON, Excel)

### Administrative Features
- Comprehensive dashboard with analytics
- User management with bulk operations
- Token allocation and reset approval workflow
- Office/Kitchen configuration
- Company billing and financial reporting
- Canteen settings for limits and policies
- Audit logs for token allocations

### Security & Best Practices
- CSRF protection with token-based validation
- Session authentication with configurable cookie settings
- Cross-site cookie handling for Netlify-Render deployment
- Role-based permissions at API and route levels
- Throttling on authentication endpoints
- Password validation rules
- Secure proxy headers for production

### Data Processing
- Excel import/export using openpyxl
- PDF generation using reportlab
- CSV processing
- Transactional operations for token refunds and balance updates

## Project Structure

```
Canteen_App/
├── canteen_backend/          # Django backend
│   ├── api/                  # Main API app (models, views, serializers)
│   ├── canteen_backend/      # Project settings and URLs
│   └── staticfiles/          # Collected static files
├── canteen-frontend/         # React frontend
│   ├── src/
│   │   ├── components/       # Reusable UI components
│   │   ├── pages/           # Page components by role
│   │   ├── context/         # React context providers
│   │   ├── utils/           # API client and utilities
│   │   └── test/            # Test setup
│   └── dist/                # Built frontend assets
└── requirements.txt         # Python dependencies
```

## Getting Started

### Backend Setup
```bash
cd canteen_backend
pip install -r ../requirements.txt
python manage.py migrate
python manage.py runserver
```

### PostgreSQL Database

The backend uses PostgreSQL exclusively. `DATABASE_URL` takes precedence when
set (as on Render); otherwise, `python-decouple` reads the PostgreSQL settings
from `canteen_backend/.env` (the repository-root `.env` is not loaded), with
defaults for the local LAN database `portrecs_2.0_test` at `192.168.6.37:5432`.

```env
# Optional: use a URL instead of the DB_* values below
# DATABASE_URL=postgres://postgres:root@192.168.6.37:5432/portrecs_2.0_test
DB_NAME=portrecs_2.0_test
DB_USER=postgres
DB_PASSWORD=root
DB_HOST=192.168.6.37
DB_PORT=5432
```

Optional tuning: `DB_CONNECT_TIMEOUT` (default `10`), `DB_SSLMODE`
(e.g. `require` for managed PostgreSQL, `prefer`/`disable` for a LAN server)
and `DB_CONN_MAX_AGE` (default `600`).

Provision the schema and verify it:

```bash
cd canteen_backend
python manage.py migrate
python manage.py bootstrap_superadmin    # reads DJANGO_SUPERUSER_* env vars
python manage.py verify_database         # connection, migrations, row counts
```

`bootstrap_superadmin` is idempotent: it creates the account on first run and
only re-applies the Super Admin role/flags afterwards (use `--update-password`
to also reset the password).

To carry the existing SQLite data into PostgreSQL, export with SQLite selected
and import with the PostgreSQL URL selected:

```bash
# 1) export (select the source database with DATABASE_URL or DB_* settings)
python manage.py dumpdata --natural-foreign --natural-primary \
  -e contenttypes -e auth.permission -e sessions -e admin.logentry > backup.json

# 2) import (DATABASE_URL points at PostgreSQL)
python manage.py migrate
python manage.py loaddata backup.json
```

### Render Deployment

`render.yaml` declares `DATABASE_URL` and `DJANGO_SUPERUSER_*` with
`sync: false`, so Render prompts for them in the dashboard and they are never
committed to git. `build.sh` runs migrations, the super admin bootstrap, a
database connectivity check, and `collectstatic`.

Important: `192.168.6.37` is a private RFC 1918 address. Render's network cannot
route to it, so the "LAN" URL works locally only. For Render, use one of:

1. Render's managed PostgreSQL service (recommended) and copy its
   `DATABASE_URL` into the web service.
2. A publicly reachable PostgreSQL host (public IP / DNS name with port
   forwarding and SSL enabled).
3. A tunnel/VPN that gives Render a public endpoint into the LAN.

### Frontend Setup
```bash
cd canteen-frontend
npm install
npm run dev
```

The Vite development server proxies `/api` to `http://127.0.0.1:8000`; when opened on
`localhost`, the frontend uses that proxy by default. Set `VITE_API_URL` only when
using a different backend. Netlify production resolves relative API URLs to the
configured production backend.
