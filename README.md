# TripLoop (Django MVP)

A round-trip cycle-chain trip planner built with **Python, Django, Leaflet.js, and Google OR-Tools**.

Enter your hotel/stay and the places you want to visit (4 to 20 stops), and TripLoop computes the shortest loop (`Hotel → 1 → 2 → … → Hotel`), shows how many kilometers you save, lets you track your live location on the map, exports ready-to-navigate **Google Maps links** (auto-splitting if over 9 stops), and lets users **sign up, publish trips publicly, clone routes, search travelers, and follow/unfollow each other**.

---

## Features Included

- **Shortest Cycle-Chain Optimizer (`planner/optimizer.py`):**
  - Uses **Google OR-Tools** (free Apache 2.0 TSP solver) with a 2-opt Python fallback.
  - Uses **OpenRouteService Matrix API** when `ORS_API_KEY` is set in `.env`; falls back cleanly to estimated road distances (`Haversine × 1.32`) so it runs immediately with **zero API keys**.
  - Auto-splits Google Maps navigation links into Part 1 / Part 2 whenever a loop has more than 9 stops.
  - Warns if a stop is more than 35 km from the stay (e.g., mixing North Goa and South Goa).
- **Pre-loaded Popular Spots (`seed_places`):** Curated quick-tap chips for **Goa, Gokarna, and Hampi** (stays + top spots). Users can also search any custom place or click directly on the map.
- **Interactive Leaflet Map + Live GPS Dot:** Numbered pins (`H` for stay, `1..N` for stops), loop polyline, and a free browser Geolocation `"My Location"` button.
- **Accounts & Social Community:**
  - Sign up, log in, log out.
  - Save private loops or **publish publicly** to the **Explore** feed.
  - **Use / Clone** any public trip into your own account or open it in the planner.
  - **Search travelers** (`/people/`) and **follow / unfollow** them.
  - Public profile pages (`/u/<username>/`) with follower/following counts and bio editing.
  - Share any route via **WhatsApp** or copy link.

---

## Run Locally in VS Code (5 Minutes)

1. Open the `triploop` folder in **VS Code** and open a terminal (`Ctrl + ~`).
2. Create and activate a virtual environment:
   - **Windows (PowerShell):**
     ```powershell
     python -m venv .venv
     .venv\Scripts\Activate.ps1
     ```
   - **macOS / Linux:**
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. *(Optional)* Copy `.env.example` to `.env` if you want to add an `ORS_API_KEY` or connect Supabase/MySQL.
5. Run migrations, seed sample data, and start the server:
   ```bash
   python manage.py makemigrations planner
   python manage.py migrate
   python manage.py seed_places
   python manage.py runserver
   ```
6. Open `http://127.0.0.1:8000` in your browser!

**Demo accounts (created by `seed_places`):**
- `arjun_rides` / `demo1234`
- `meera_roams` / `demo1234`

---

## Connecting Supabase (PostgreSQL) — Optional

1. Create a free project on [Supabase](https://supabase.com/).
2. Copy the **Transaction Pooler** PostgreSQL connection string from Project Settings → Database.
3. Install the Postgres driver:
   ```bash
   pip install "psycopg[binary]"
   ```
4. Add `DATABASE_URL=...` to your `.env` file and re-run `python manage.py migrate` and `python manage.py seed_places`.

## Connecting MySQL — Optional

1. Install `mysqlclient`: `pip install mysqlclient`
2. Set `USE_MYSQL=True` and your `MYSQL_*` credentials inside `.env`.
3. Run `python manage.py migrate` and `python manage.py seed_places`.

---

## Live Road Distances (Free OpenRouteService Key)

1. Sign up for a free Standard account at [openrouteservice.org](https://openrouteservice.org/plans/) (no credit card required).
2. Add your key to `.env`:
   ```env
   ORS_API_KEY=your_key_here
   ```
3. Restart `runserver`. TripLoop will automatically switch from Haversine estimates to real road times and distances!

---

## Push to Your GitHub Repository

```bash
git init
git add .
git commit -m "Initial TripLoop Django MVP"
git branch -M main
git remote add origin https://github.com/<your-username>/triploop.git
git push -u origin main
```

---

## Run Automated Tests

```bash
python manage.py test
```
