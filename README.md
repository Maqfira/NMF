# NMF Waste Collection (Flask + MySQL + Traccar)

- Home with three role buttons (Admin / Collector / Vendor)
- Role-specific login (username + password). Registration disabled.
- Vendor after login can submit request with map; goes to Admin.
- Admin sidebar: Collectors, Vendors, Collector Live Location, Vendor Requests, Assigned Orders, Completed Orders.
- Nearest collector suggestions use Traccar positions (ACTIVE collectors) + Haversine distance.
- Collector dashboard lists assigned orders with map link.

## Setup (Windows)
```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env   # edit DB + Traccar creds
python manage.py create_db
python manage.py seed_users
flask --app app run --host 0.0.0.0 --port 8000
```

Seeded users:
- Admin:     username `admin`     / password `Admin@123`
- Collector: username `collector1`/ password `Collector@123`
- Vendor:    username `vendor1`   / password `Vendor@123`

## Traccar
- Set TRACCAR_* in `.env`.
- Put each collector's `traccar_device_id` in the database.
- Active collectors (logged in) appear on the Admin Live Map.
