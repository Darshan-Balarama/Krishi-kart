# KrishiKart – Agricultural Marketplace

KrishiKart is an upgraded Flask + SQLite farmer-to-buyer marketplace. The upgrade retains the existing Flask app, templates, static assets and original SQLite tables, and applies additive schema migrations automatically at startup.

## Features

- Farmer and buyer registration/login with Werkzeug password hashing; administrator role and protected admin dashboard.
- Farmer dashboard with listings, stock, orders, pending/delivered counts and delivered-order sales totals.
- Product create/edit/archive, image upload (JPG/PNG/WEBP, max 5 MB), crop variety, grade, harvest date, location and unit.
- Marketplace search and filters for crop, category, location, quality and maximum asking price.
- Atomic stock deduction for purchases and accepted negotiations; insufficient stock is rejected. Cancelled orders restore stock.
- Order status history and tracking: Pending → Accepted → Packed → Shipped → Delivered; cancellation is available before shipment.
- Buyer-to-farmer offers, farmer counter-offers, buyer acceptance/rejection and checkout at agreed price.
- Admin-managed market reference price records, clearly labelled as admin-entered (no false live data claims).
- Delivery or pickup selection and stored delivery details.
- Verified delivered-order product/farmer ratings; one review per order; admin moderation hides reviews.
- CSRF tokens on POST forms, parameterized SQL, role/ownership checks, secure session cookie flags and upload size/type restrictions.

## Dashboard system

Role dashboards (farmer, buyer, admin) share `templates/dashboard_base.html`, `templates/_dx.html` (macros), `static/css/dashboard.css` and `static/js/dashboard.js`. Features: sidebar with scroll-spy, animated KPI counters, SVG area/donut charts, searchable/sortable tables with CSV export, status filter chips, one-click order actions, confirmation modals, Ctrl+K quick-find, dark/light theme and reduced-motion support.

## Installation – Windows / VS Code

1. Extract the ZIP and open the `KrishiKart` folder in VS Code.
2. Open Terminal (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

3. Edit `.env`. Set a long random `SECRET_KEY` and a strong `ADMIN_PASSWORD` before the first run. The optional dotenv package is installed; to load `.env`, add `from dotenv import load_dotenv; load_dotenv()` at the top of `app.py` if desired, or set environment variables in the terminal. The app reads environment variables directly.
4. Run:

```powershell
python app.py
```

5. Open http://127.0.0.1:5000

For PowerShell environment variables without dotenv:

```powershell
$env:SECRET_KEY = "your-long-random-secret"
$env:ADMIN_PASSWORD = "your-strong-admin-password"
python app.py
```

## Database migration and existing data

The app uses `krishikart.db` in the project folder. On startup it creates missing tables and adds missing product/order columns using `ALTER TABLE`; it does not drop or recreate existing users, products or orders. Existing orders receive a one-time initial status-history entry. Back up `krishikart.db` before upgrading. New tables include `order_status_history`, `negotiations`, `negotiation_messages`, `market_prices`, `deliveries` and `reviews`.

If you want to start fresh for a local demo, stop the app and move/delete `krishikart.db` (this destroys local data); it will be recreated at next startup.

## Initial administrator

On a database without an admin, the app creates `admin@farmaconnect.local`. The password is `ADMIN_PASSWORD` if set before first initialization; otherwise the local-development fallback is `Admin@123`. Change it before deployment. Existing admin credentials are not overwritten by later environment changes.

## Limitations / production checklist

- Market price records are manually entered by an administrator; no live mandi API integration is configured and the UI explicitly says so.
- Delivery status is manually updated through order status. There is no courier, payment gateway, GPS or real-time tracking integration.
- The app has no email/SMS verification, password reset, rate limiting, account administration UI, or hosted payment integration.
- SQLite is suitable for local/small deployments. For high-concurrency production, migrate to a server database and deploy behind a production WSGI server with HTTPS, secure cookie settings and backups.
- Upload extension and size checks are implemented; production deployments should additionally inspect actual image file signatures and serve uploads from isolated storage.

## Project structure

```text
KrishiKart/
├── app.py
├── requirements.txt
├── .env.example
├── README.md
├── krishikart.db              # created at runtime; preserve your existing file
├── static/
│   ├── css/style.css
│   ├── js/main.js
│   └── uploads/
└── templates/
    ├── base.html
    ├── index.html
    ├── marketplace.html
    ├── product_detail.html
    ├── market_prices.html
    ├── negotiations.html
    ├── order_tracking.html
    ├── auth/{login,register}.html
    ├── farmer/{dashboard,product_form}.html
    ├── buyer/dashboard.html
    ├── admin/dashboard.html
    └── errors/404.html
```
=======
# Krishi-kart
KrishiKart is an online agricultural marketplace connecting farmers directly with buyers, promoting digital farming, fair prices, and easy product selling.
>>>>>>> b9996652e80bf3c826f511df849963d720d9b27b
