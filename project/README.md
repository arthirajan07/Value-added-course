# Smart Bus Crowd Detection and Alternative Route Recommendation System – Coimbatore

A responsive, full-stack public transportation dashboard built with **Python Flask**, **SQLite**, **HTML**, **CSS**, and **vanilla JavaScript**.

> **Data Provenance Notice:**
> - **Bus Stops (`stops` table):** Imported from [`data/coimbatore_bus_stops_starter.csv`](data/coimbatore_bus_stops_starter.csv) — **50 starter records** preserving all 11 CSV columns (`stop_id`, `stop_name`, `area`, `region`, `stop_role`, `evidence_status`, `known_route_numbers`, `latitude`, `longitude`, `data_source`, `verification_note`). Missing `latitude`/`longitude` values are stored as `NULL` (never invented). All records require field verification before live use.
> - **Bus Crowd & Schedule Data (`routes`, `route_stops`, `buses` tables):** **Simulated sample data** preserved for crowd detection and alternative route testing. Not connected to live GPS trackers, automated passenger counters, or real-time TNSTC telemetry feeds.

---

## Features

- **Home Dashboard & Fleet Overview:** Real-time-style summary KPIs (Total Buses, Low, Medium, High, Full, Average Occupancy), stacked crowd distribution bar, and interactive fleet filtering/sorting.
- **SQLite Auto-Initialization & Non-Destructive Migration:** Automatically creates or migrates `bus_system.db`, imports all **50 bus stops** from `data/coimbatore_bus_stops_starter.csv` with zero duplicates, and preserves all existing `routes`, `route_stops`, and `buses` records intact.
- **Preliminary Route Matching (`known_route_numbers`):** Matches any pair of the 50 Coimbatore stops using semicolon-separated `known_route_numbers` from the starter CSV (and keeps descriptive notes like `"Multiple city routes"` separate rather than treating them as route numbers). Never fabricates schedules or passenger counts for stop pairs without simulated bus records.
- **Crowd Occupancy Calculation & Classification:**
  - `0–30%` → **Low** (Plenty of seats available)
  - `31–60%` → **Medium** (Moderate seating available)
  - `61–85%` → **High** (Mostly standing room)
  - `86–100%` → **Full** (Bus is full / overcrowded)
- **Source & Destination Journey Planner:** Autocomplete stop search, swap button, input validation (empty, identical, or unknown stops), and one-click scenario presets.
- **Alternative Route Recommendation Engine:**
  - Finds all direct buses connecting the starting stop to the destination in the correct travel direction.
  - Sorts direct buses by upcoming departure time.
  - If the **next two direct buses are both Full (86–100%)** (or only 1 direct bus exists and is Full, or no direct bus exists), automatically searches for:
    1. Less-crowded **later direct buses**, and
    2. **1-transfer connecting routes** through Coimbatore interchange hubs (such as Gandhipuram, Town Hall, Ukkadam, Singanallur, Railway Station, Peelamedu, Hope College, and RS Puram).
  - Ranks candidates by lowest occupancy (worst leg for transfers), shortest estimated journey duration, and earliest departure to recommend the **least crowded suitable option**.
  - Displays a clear warning message when **no suitable alternative route exists**.
- **Interactive Occupancy Details Modal:** Displays full ordered route stop timeline, segment travel times, available seats, fare, distance, and an interactive **simulated passenger count editor** so you can test how recommendation logic responds immediately.
- **Simulate Update & Reset Controls:** Shift simulated passenger counts across all buses or reset back to the curated default dataset at any time.
- **Zero Heavy Dependencies:** Only `Flask` is required on the backend; the frontend uses pure HTML, CSS, vanilla JS, and inline SVG icons (no external CDN dependencies required).

---

## Project Structure

```text
smart-bus-coimbatore/
├── app.py                  # Flask server, REST API routes & input validation
├── database.py             # SQLite schema, auto-creation & Coimbatore seed data
├── recommender.py          # Occupancy calculation, crowd classification & route engine
├── requirements.txt        # Minimal dependency list (Flask)
├── bus_system.db           # Auto-generated SQLite database (created on first run)
├── templates/
│   └── index.html          # Responsive public transport dashboard
├── static/
│   ├── css/
│   │   └── style.css       # Modern transit dashboard stylesheet
│   └── js/
│       └── app.js          # Search, filters, modal editor & live UI updates
├── tests/
│   └── test_app.py         # Automated unit & API integration tests
└── README.md               # Setup instructions & documentation
```

---

## Setup & Running Locally

### Prerequisites
- Python 3.10+ (tested on Python 3.13)

### 1. Navigate to the project folder
```bash
cd smart-bus-coimbatore
```

### 2. (Optional) Create and activate a virtual environment
**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies
```bash
pip install -r requirements.txt
```

### 4. Start the Flask server
```bash
python app.py
```

### 5. Open the dashboard in your browser
Visit: **http://127.0.0.1:5000**

The SQLite database (`bus_system.db`) is created and populated automatically on startup.

---

## Built-In Test Scenarios (Default Simulated Dataset)

Use the quick-try chips on the dashboard or enter these pairs manually:

| Starting Point | Destination | Default Expected Behavior |
|---|---|---|
| `Gandhipuram Central Bus Stand` | `SITRA` | Next 2 simulated direct buses (`14A`, `14B`) are **Full** → Alternative search triggered; recommends later direct Bus `96A` (**Low**) + 1-transfer options; shows CSV preliminary match info. |
| `Gandhipuram Central Bus Stand` | `Thudiyalur` | Next 2 simulated direct buses (`4A`, `4B`) are **Full** → Recommends a 1-transfer connecting route (via RS Puram / Town Hall). |
| `Gandhipuram Central Bus Stand` | `Maruthamalai` | Simulated direct buses available (`70A` High, `70B` Low) → Recommends least crowded direct Bus `70B` (**Low**) + preliminary CSV match **`Route 70`**. |
| `Gandhipuram Central Bus Stand` | `Ondipudur` | No simulated bus schedule exists → Shows honest notice (no fabricated schedule/pax) + preliminary CSV match **`Route 1A`**. |

---

## REST API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Service health check (includes `simulated_data: true`) |
| `GET` | `/api/stops` | List all Coimbatore stops with zones and hub flags |
| `GET` | `/api/buses` | List buses & fleet summary (query params: `q`, `crowd_level`, `sort`) |
| `GET` | `/api/buses/<id>` | Full details and ordered stop timeline for one bus |
| `PUT` | `/api/buses/<id>/occupancy` | Update simulated `passenger_count` (`0` to `capacity`) |
| `POST` / `GET` | `/api/search` | Search direct & alternative routes (`source`, `destination`) |
| `POST` | `/api/simulate` | Randomly adjust simulated passenger counts across all buses |
| `POST` | `/api/reset` | Reset SQLite database to default sample Coimbatore data |

---

## Running Automated Tests

```bash
python -m unittest discover -s tests -v
```

Tests run against an isolated temporary SQLite database and verify occupancy calculations, crowd classification thresholds, database initialization, API validation, direct recommendations, Full→Alternative switching, 1-transfer routing, and no-alternative handling.
