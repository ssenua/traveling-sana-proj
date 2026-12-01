<<<<<<< HEAD
# Sana

A Django project I use to practice building a real site. It started as a plain website built from an HTML template (home, about, contact and blog pages) and grew a tourism booking API on top.

There are three apps:

- `website` – the home, about and contact pages. The contact form saves messages to the database, and you can read them in the admin.
- `blog` – the two blog pages. They're still static templates for now.
- `tourism` – the REST API: tours, departures, bookings, reviews and a small manager dashboard.

## Running it locally

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

The site is at `http://127.0.0.1:8000/index/`, the admin is at `/admin/`, and the API lives under `/api/`.

## The tourism API

There are three kinds of users:

| Role | What they can do |
|---|---|
| Traveler | Browse tours, book and cancel, leave reviews, keep a wishlist, plan itineraries |
| Agency | Everything a traveler can, plus create tours, departures and seasonal prices for their own tours |
| Manager | Approve tours, create discount codes, see all bookings, view reports |

People sign up as a traveler or an agency. Managers are set up in the admin by adding the user to the `Manager` group. Superusers count as managers too.

To get started:

```bash
# sign up (role is "Traveler" or "Agency")
curl -X POST http://127.0.0.1:8000/api/auth/register/ \
  -H "Content-Type: application/json" \
  -d '{"username": "sana", "password": "a-good-password-123", "role": "Traveler"}'

# or log in to get a token
curl -X POST http://127.0.0.1:8000/api/auth/token/ \
  -d "username=sana&password=a-good-password-123"

# then send the token with every request
curl http://127.0.0.1:8000/api/bookings/ -H "Authorization: Token <your token>"
```

Main endpoints:

- `/api/tours/` – list with filters (`search`, `city`, `category`, `min_price`, `max_price`, `season`, `min_rating`, `ordering`). A new tour stays hidden until a manager approves it with `POST /api/tours/<id>/approve/`. Deleting a tour just deactivates it.
- `/api/tours/<id>/reviews/` – anyone can read; only people with a confirmed booking can post one review per tour.
- `/api/departures/` and `/api/seasonal-prices/` – dates, seats, and price changes for a tour.
- `/api/bookings/` – book a departure (optionally with a discount `code`). `POST /api/bookings/<id>/cancel/` gives the seats back. Agencies see bookings for their own tours at `/api/bookings/received/`.
- `/api/discount-codes/` – managers only. A code is either a percentage or a fixed amount.
- `/api/places/`, `/api/categories/`, `/api/wishlist/`, `/api/itineraries/`, `/api/itinerary-stops/`
- `/api/reports/summary/` – managers only. Bookings, cancellation rate, revenue and top destinations for a date range.

Managers can also open `/dashboard/` for the same report as a web page.

Seats are locked while a booking is created, so two people can't take the last seat at the same time.

## Docker

```bash
cp .env.example .env
```

Edit `.env` and set at least `SECRET_KEY`, `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`. If you fill in the `DJANGO_SUPERUSER_*` values, an admin account is created on the first start.

```bash
docker compose up --build
```

The app runs on port 8000 with gunicorn. Migrations and `collectstatic` run on startup, and the database and uploaded media are kept in Docker volumes. Static files are served by whitenoise.

## Tests

```bash
python manage.py test
```

Most of the tests are for the tourism app (booking limits, discounts, permissions, filters and reports). The full run takes about a minute.

## Things I still want to fix

- `/test/`, `/sana/` and `/test_do/` are leftover practice pages and can go.
- The `discription` field on the contact model is misspelled. Fixing it needs a migration and a template change.
- The blog pages aren't connected to a database yet.
=======
# traveling-sana-proj
>>>>>>> 456d8f192f62ead1e4253b52e68276759d1d3762
