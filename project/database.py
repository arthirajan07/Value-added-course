"""
SQLite database setup, CSV bus stop importer, and simulated Coimbatore bus dataset.

Data provenance:
- Bus Stops (`stops` table): Imported from `data/coimbatore_bus_stops_starter.csv`
  (50 starter records preserving all 11 CSV columns and verification notes).
  Latitude and longitude are kept as NULL when missing — never invented.
- Bus Occupancy / Schedules (`routes`, `route_stops`, `buses` tables): Preserved
  SIMULATED sample records for crowd detection and alternative route testing.
  They are NOT live GPS or real-time TNSTC telemetry feeds.
"""

from __future__ import annotations

import csv
import os
import random
import sqlite3
from datetime import datetime, timezone
from typing import Any

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "bus_system.db")
DEFAULT_CSV_PATH = os.path.join(BASE_DIR, "data", "coimbatore_bus_stops_starter.csv")

REQUIRED_CSV_COLUMNS = [
    "stop_id",
    "stop_name",
    "area",
    "region",
    "stop_role",
    "evidence_status",
    "known_route_numbers",
    "latitude",
    "longitude",
    "data_source",
    "verification_note",
]

# Explicit mapping from legacy demo stop names to exact starter CSV stop_id values.
# Legacy stops with no matching CSV row (e.g., RS Puram, Pollachi, Valparai) are
# retained ONLY as `route_stops.stop_name_snapshot` with `stop_id = NULL` so that
# existing routes/buses are NOT deleted and the `stops` table holds ONLY the 50 CSV rows.
LEGACY_STOP_TO_CSV_ID: dict[str, str] = {
    "Gandhipuram": "CBE001",
    "Gandhipuram Central Bus Stand": "CBE001",
    "Town Hall": "CBE005",
    "Ukkadam": "CBE006",
    "Ukkadam Bus Stand": "CBE006",
    "Railway Station": "CBE004",
    "Railway Station Bus Stop": "CBE004",
    "Saibaba Colony": "CBE008",
    "Saibaba Colony Bus Stop": "CBE008",
    "Thudiyalur": "CBE010",
    "Peelamedu": "CBE033",
    "Hope College": "CBE032",
    "SITRA Airport": "CBE035",
    "SITRA": "CBE035",
    "Singanallur": "CBE007",
    "Singanallur Bus Stand": "CBE007",
    "Ramanathapuram": "CBE027",
    "Saravanampatti": "CBE038",
    "Vadavalli": "CBE015",
    "Marudhamalai": "CBE016",
    "Maruthamalai": "CBE016",
    "Kuniyamuthur": "CBE021",
    "Kuniamuthur": "CBE021",
    "Podanur": "CBE024",
    "Kovai Pudur": "CBE020",
    "Kovaipudur": "CBE020",
    "Sulur": "CBE045",
}

HUB_ROLES = {"Major terminal", "Major interchange"}

# Existing simulated routes preserved unchanged (no new fabricated routes added).
SEED_ROUTES: list[dict[str, Any]] = [
    {
        "route_code": "R14-E",
        "route_name": "Gandhipuram – SITRA",
        "corridor": "Avinashi Road Corridor",
        "distance_km": 11.2,
        "fare_inr": 15,
        "stops": [
            ("Gandhipuram Central Bus Stand", 0),
            ("Peelamedu", 12),
            ("Hope College", 19),
            ("SITRA", 28),
        ],
    },
    {
        "route_code": "R14S-E",
        "route_name": "Gandhipuram – Sulur (via SITRA)",
        "corridor": "Avinashi Road Corridor",
        "distance_km": 21.5,
        "fare_inr": 25,
        "stops": [
            ("Gandhipuram Central Bus Stand", 0),
            ("Peelamedu", 12),
            ("Hope College", 19),
            ("SITRA", 28),
            ("Sulur", 48),
        ],
    },
    {
        "route_code": "R96-E",
        "route_name": "Gandhipuram – SITRA (Express)",
        "corridor": "Trichy–Singanallur Express",
        "distance_km": 13.4,
        "fare_inr": 20,
        "stops": [
            ("Gandhipuram Central Bus Stand", 0),
            ("Ramanathapuram", 10),
            ("Singanallur Bus Stand", 17),
            ("Hope College", 24),
            ("SITRA", 32),
        ],
    },
    {
        "route_code": "R70-W",
        "route_name": "Gandhipuram – Maruthamalai",
        "corridor": "Marudhamalai Road Corridor",
        "distance_km": 14.8,
        "fare_inr": 18,
        "stops": [
            ("Gandhipuram Central Bus Stand", 0),
            ("RS Puram", 10),
            ("Vadavalli", 24),
            ("Maruthamalai", 36),
        ],
    },
    {
        "route_code": "R1C-W",
        "route_name": "Railway Station – Maruthamalai",
        "corridor": "Marudhamalai Road Corridor",
        "distance_km": 15.6,
        "fare_inr": 20,
        "stops": [
            ("Railway Station Bus Stop", 0),
            ("Town Hall", 6),
            ("RS Puram", 15),
            ("Vadavalli", 28),
            ("Maruthamalai", 40),
        ],
    },
    {
        "route_code": "R45A-NE",
        "route_name": "Gandhipuram – Saravanampatti (via Peelamedu)",
        "corridor": "IT Tech Corridor",
        "distance_km": 11.5,
        "fare_inr": 15,
        "stops": [
            ("Gandhipuram Central Bus Stand", 0),
            ("Peelamedu", 11),
            ("Saravanampatti", 26),
        ],
    },
    {
        "route_code": "R45C-NE",
        "route_name": "Gandhipuram – Saravanampatti (via Saibaba Colony)",
        "corridor": "IT Tech Corridor",
        "distance_km": 12.1,
        "fare_inr": 16,
        "stops": [
            ("Gandhipuram Central Bus Stand", 0),
            ("Saibaba Colony Bus Stop", 11),
            ("Saravanampatti", 29),
        ],
    },
    {
        "route_code": "R111-NE",
        "route_name": "Ukkadam – Saravanampatti",
        "corridor": "Cross-City North-East",
        "distance_km": 16.4,
        "fare_inr": 22,
        "stops": [
            ("Ukkadam Bus Stand", 0),
            ("Town Hall", 6),
            ("Gandhipuram Central Bus Stand", 16),
            ("Saravanampatti", 42),
        ],
    },
    {
        "route_code": "RS12-E",
        "route_name": "Gandhipuram – Singanallur",
        "corridor": "Trichy Road Corridor",
        "distance_km": 9.2,
        "fare_inr": 14,
        "stops": [
            ("Gandhipuram Central Bus Stand", 0),
            ("Railway Station Bus Stop", 8),
            ("Ramanathapuram", 16),
            ("Singanallur Bus Stand", 24),
        ],
    },
    {
        "route_code": "R101-E",
        "route_name": "Singanallur – SITRA",
        "corridor": "Ring Connector East",
        "distance_km": 7.4,
        "fare_inr": 12,
        "stops": [
            ("Singanallur Bus Stand", 0),
            ("Hope College", 9),
            ("SITRA", 18),
        ],
    },
    {
        "route_code": "R3A-S",
        "route_name": "Gandhipuram – Ukkadam",
        "corridor": "Central–South Spine",
        "distance_km": 5.8,
        "fare_inr": 10,
        "stops": [
            ("Gandhipuram Central Bus Stand", 0),
            ("Railway Station Bus Stop", 7),
            ("Town Hall", 12),
            ("Ukkadam Bus Stand", 18),
        ],
    },
    {
        "route_code": "R3B-S",
        "route_name": "Gandhipuram – Podanur",
        "corridor": "Central–South Spine",
        "distance_km": 11.8,
        "fare_inr": 16,
        "stops": [
            ("Gandhipuram Central Bus Stand", 0),
            ("Town Hall", 10),
            ("Ukkadam Bus Stand", 17),
            ("Podanur", 32),
        ],
    },
    {
        "route_code": "R90A-SW",
        "route_name": "Gandhipuram – Kovaipudur",
        "corridor": "Palakkad Road Corridor",
        "distance_km": 15.2,
        "fare_inr": 20,
        "stops": [
            ("Gandhipuram Central Bus Stand", 0),
            ("Town Hall", 10),
            ("Ukkadam Bus Stand", 17),
            ("Kuniamuthur", 28),
            ("Kovaipudur", 38),
        ],
    },
    {
        "route_code": "R90B-SW",
        "route_name": "Ukkadam – Kovaipudur",
        "corridor": "Palakkad Road Corridor",
        "distance_km": 9.6,
        "fare_inr": 14,
        "stops": [
            ("Ukkadam Bus Stand", 0),
            ("Kuniamuthur", 11),
            ("Kovaipudur", 22),
        ],
    },
    {
        "route_code": "R4-N",
        "route_name": "Gandhipuram – Thudiyalur",
        "corridor": "Mettupalayam Road Corridor",
        "distance_km": 10.4,
        "fare_inr": 14,
        "stops": [
            ("Gandhipuram Central Bus Stand", 0),
            ("Saibaba Colony Bus Stop", 10),
            ("Thudiyalur", 25),
        ],
    },
    {
        "route_code": "R4D-N",
        "route_name": "Ukkadam – Thudiyalur",
        "corridor": "Mettupalayam Road Corridor",
        "distance_km": 14.2,
        "fare_inr": 18,
        "stops": [
            ("Ukkadam Bus Stand", 0),
            ("Town Hall", 6),
            ("RS Puram", 14),
            ("Saibaba Colony Bus Stop", 22),
            ("Thudiyalur", 36),
        ],
    },
    {
        "route_code": "R14-R",
        "route_name": "SITRA – Gandhipuram",
        "corridor": "Avinashi Road Corridor",
        "distance_km": 11.2,
        "fare_inr": 15,
        "stops": [
            ("SITRA", 0),
            ("Hope College", 9),
            ("Peelamedu", 16),
            ("Gandhipuram Central Bus Stand", 28),
        ],
    },
    {
        "route_code": "R70-R",
        "route_name": "Maruthamalai – Gandhipuram",
        "corridor": "Marudhamalai Road Corridor",
        "distance_km": 14.8,
        "fare_inr": 18,
        "stops": [
            ("Maruthamalai", 0),
            ("Vadavalli", 12),
            ("RS Puram", 26),
            ("Gandhipuram Central Bus Stand", 36),
        ],
    },
    {
        "route_code": "R3-R",
        "route_name": "Ukkadam – Gandhipuram",
        "corridor": "Central–South Spine",
        "distance_km": 5.8,
        "fare_inr": 10,
        "stops": [
            ("Ukkadam Bus Stand", 0),
            ("Town Hall", 6),
            ("Railway Station Bus Stop", 11),
            ("Gandhipuram Central Bus Stand", 18),
        ],
    },
    {
        "route_code": "RS12-R",
        "route_name": "Singanallur – Gandhipuram",
        "corridor": "Trichy Road Corridor",
        "distance_km": 9.2,
        "fare_inr": 14,
        "stops": [
            ("Singanallur Bus Stand", 0),
            ("Ramanathapuram", 8),
            ("Railway Station Bus Stop", 16),
            ("Gandhipuram Central Bus Stand", 24),
        ],
    },
    {
        "route_code": "RV1-H",
        "route_name": "Pollachi – Valparai (Ghat Route)",
        "corridor": "Anamalai Hill Corridor",
        "distance_km": 64.0,
        "fare_inr": 65,
        "stops": [
            ("Pollachi", 0),
            ("Valparai", 110),
        ],
    },
]

# Existing simulated buses preserved unchanged.
SEED_BUSES: list[tuple[str, str, str, int, int, int]] = [
    ("14A", "R14-E", "Ordinary", 60, 56, 3),        # 93.3% Full
    ("14B", "R14S-E", "Deluxe", 60, 54, 7),         # 90.0% Full
    ("96A", "R96-E", "Express", 55, 14, 14),        # 25.5% Low
    ("70A", "R70-W", "Ordinary", 60, 48, 4),        # 80.0% High
    ("70B", "R70-W", "Low-Floor", 60, 16, 10),      # 26.7% Low
    ("1C", "R1C-W", "Deluxe", 55, 28, 8),           # 50.9% Medium
    ("45A", "R45A-NE", "Ordinary", 60, 55, 5),      # 91.7% Full
    ("45C", "R45C-NE", "Low-Floor", 60, 31, 11),    # 51.7% Medium
    ("111", "R111-NE", "Deluxe", 60, 15, 16),       # 25.0% Low
    ("S12", "RS12-E", "Low-Floor", 55, 12, 5),      # 21.8% Low
    ("101", "R101-E", "Ordinary", 50, 18, 15),      # 36.0% Medium
    ("3A", "R3A-S", "Ordinary", 60, 44, 2),         # 73.3% High
    ("3B", "R3B-S", "Deluxe", 60, 20, 9),           # 33.3% Medium
    ("90A", "R90A-SW", "Ordinary", 60, 38, 6),      # 63.3% High
    ("90B", "R90B-SW", "Ordinary", 50, 10, 12),     # 20.0% Low
    ("4A", "R4-N", "Ordinary", 60, 57, 4),          # 95.0% Full
    ("4B", "R4-N", "Ordinary", 60, 53, 9),          # 88.3% Full
    ("4D", "R4D-N", "Deluxe", 55, 24, 15),          # 43.6% Medium
    ("14R", "R14-R", "Ordinary", 60, 22, 6),        # 36.7% Medium
    ("70R", "R70-R", "Low-Floor", 60, 34, 8),       # 56.7% Medium
    ("3R", "R3-R", "Ordinary", 60, 14, 4),          # 23.3% Low
    ("S12R", "RS12-R", "Deluxe", 55, 40, 7),        # 72.7% High
    ("V1", "RV1-H", "Ghat Express", 45, 43, 10),    # 95.6% Full
    ("V2", "RV1-H", "Ghat Ordinary", 45, 41, 25),   # 91.1% Full
]


def utc_now_iso() -> str:
    """Return current UTC timestamp as ISO-8601 string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalize_text(value: str | None) -> str:
    """Trim leading/trailing whitespace and collapse internal whitespace runs."""
    if value is None:
        return ""
    return " ".join(str(value).split())


def _parse_optional_float(value: str | None) -> float | None:
    """Parse coordinate string safely; return None when empty (never invent values)."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    return float(cleaned)


def _derive_verification_tier(evidence_status: str) -> str:
    """
    Classify CSV evidence_status honestly for UI display.
    All starter records require field verification before live use.
    """
    lower = (evidence_status or "").lower()
    if "verify" in lower or not lower:
        return "needs_verification"
    if "ccmc" in lower:
        return "ccmc_referenced"
    return "route_referenced"


def load_stops_csv(csv_path: str = DEFAULT_CSV_PATH) -> list[dict[str, Any]]:
    """
    Read and validate all records from `coimbatore_bus_stops_starter.csv`.
    Deduplicates by stop_id and stop_name (case-insensitive) and preserves all 11 columns.
    """
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"Bus stops CSV dataset not found: {csv_path}")

    with open(csv_path, mode="r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        fieldnames = reader.fieldnames or []
        missing_cols = [c for c in REQUIRED_CSV_COLUMNS if c not in fieldnames]
        if missing_cols:
            raise ValueError(
                f"CSV dataset missing required columns: {', '.join(missing_cols)}"
            )

        seen_ids: set[str] = set()
        seen_names: set[str] = set()
        records: list[dict[str, Any]] = []

        for row in reader:
            stop_id = _normalize_text(row.get("stop_id"))
            stop_name = _normalize_text(row.get("stop_name"))
            if not stop_id or not stop_name:
                continue

            if stop_id.upper() in seen_ids or stop_name.lower() in seen_names:
                continue
            seen_ids.add(stop_id.upper())
            seen_names.add(stop_name.lower())

            stop_role = _normalize_text(row.get("stop_role"))
            region = _normalize_text(row.get("region"))
            evidence_status = _normalize_text(row.get("evidence_status"))

            records.append(
                {
                    "stop_id": stop_id,
                    "stop_name": stop_name,
                    "area": _normalize_text(row.get("area")),
                    "region": region,
                    "zone": region,
                    "stop_role": stop_role,
                    "is_hub": 1 if stop_role in HUB_ROLES else 0,
                    "evidence_status": evidence_status,
                    "known_route_numbers": _normalize_text(row.get("known_route_numbers")),
                    "latitude": _parse_optional_float(row.get("latitude")),
                    "longitude": _parse_optional_float(row.get("longitude")),
                    "data_source": _normalize_text(row.get("data_source")),
                    "verification_note": _normalize_text(row.get("verification_note")),
                }
            )

    return records


def get_connection(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Open a SQLite connection with row dictionary access and FK enforcement."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _table_columns(conn: sqlite3.Connection, table_name: str) -> list[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return [r["name"] for r in rows]


def create_schema(conn: sqlite3.Connection) -> None:
    """Create database tables with all starter CSV columns if they do not already exist."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS stops (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            stop_id TEXT UNIQUE,
            name TEXT NOT NULL UNIQUE,
            area TEXT NOT NULL DEFAULT '',
            zone TEXT NOT NULL DEFAULT '',
            region TEXT NOT NULL DEFAULT '',
            stop_role TEXT NOT NULL DEFAULT '',
            is_hub INTEGER NOT NULL DEFAULT 0,
            evidence_status TEXT NOT NULL DEFAULT '',
            known_route_numbers TEXT NOT NULL DEFAULT '',
            latitude REAL,
            longitude REAL,
            data_source TEXT NOT NULL DEFAULT '',
            verification_note TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS routes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_code TEXT NOT NULL UNIQUE,
            route_name TEXT NOT NULL,
            corridor TEXT NOT NULL,
            origin TEXT NOT NULL,
            destination TEXT NOT NULL,
            estimated_duration_mins INTEGER NOT NULL,
            distance_km REAL NOT NULL,
            fare_inr INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS route_stops (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_id INTEGER NOT NULL,
            stop_id INTEGER,
            stop_name_snapshot TEXT,
            stop_order INTEGER NOT NULL,
            minutes_from_origin INTEGER NOT NULL,
            FOREIGN KEY (route_id) REFERENCES routes(id) ON DELETE CASCADE,
            FOREIGN KEY (stop_id) REFERENCES stops(id) ON DELETE SET NULL,
            UNIQUE (route_id, stop_order)
        );

        CREATE TABLE IF NOT EXISTS buses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bus_number TEXT NOT NULL UNIQUE,
            route_id INTEGER NOT NULL,
            bus_type TEXT NOT NULL,
            capacity INTEGER NOT NULL CHECK (capacity > 0),
            passenger_count INTEGER NOT NULL CHECK (passenger_count >= 0),
            next_departure_mins INTEGER NOT NULL CHECK (next_departure_mins >= 0),
            is_simulated INTEGER NOT NULL DEFAULT 1,
            last_updated TEXT NOT NULL,
            FOREIGN KEY (route_id) REFERENCES routes(id) ON DELETE CASCADE
        );
        """
    )


def _upsert_csv_stops(
    conn: sqlite3.Connection, csv_records: list[dict[str, Any]]
) -> dict[str, int]:
    """
    Insert or update all CSV stops idempotently without creating duplicates.
    Returns mapping of CSV stop_id (e.g. 'CBE001') -> SQLite stops.id.
    """
    code_to_pk: dict[str, int] = {}
    for rec in csv_records:
        conn.execute(
            """
            INSERT INTO stops (
                stop_id, name, area, zone, region, stop_role, is_hub,
                evidence_status, known_route_numbers, latitude, longitude,
                data_source, verification_note
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(stop_id) DO UPDATE SET
                name = excluded.name,
                area = excluded.area,
                zone = excluded.zone,
                region = excluded.region,
                stop_role = excluded.stop_role,
                is_hub = excluded.is_hub,
                evidence_status = excluded.evidence_status,
                known_route_numbers = excluded.known_route_numbers,
                latitude = excluded.latitude,
                longitude = excluded.longitude,
                data_source = excluded.data_source,
                verification_note = excluded.verification_note
            """,
            (
                rec["stop_id"],
                rec["stop_name"],
                rec["area"],
                rec["region"],
                rec["region"],
                rec["stop_role"],
                rec["is_hub"],
                rec["evidence_status"],
                rec["known_route_numbers"],
                rec["latitude"],
                rec["longitude"],
                rec["data_source"],
                rec["verification_note"],
            ),
        )
        pk = conn.execute(
            "SELECT id FROM stops WHERE stop_id = ?", (rec["stop_id"],)
        ).fetchone()[0]
        code_to_pk[rec["stop_id"]] = int(pk)
    return code_to_pk


def _needs_schema_migration(
    conn: sqlite3.Connection, csv_records: list[dict[str, Any]] | None = None
) -> bool:
    """
    Return True if the DB lacks required CSV stop columns, lacks `stop_name_snapshot`,
    or contains stale/legacy rows in `stops` (e.g. `stop_id IS NULL` or non-CSV IDs).
    """
    stop_cols = _table_columns(conn, "stops")
    rs_cols = _table_columns(conn, "route_stops")
    required_stop_cols = {
        "stop_id",
        "area",
        "region",
        "stop_role",
        "evidence_status",
        "known_route_numbers",
        "latitude",
        "longitude",
        "data_source",
        "verification_note",
    }
    if not stop_cols or not required_stop_cols.issubset(set(stop_cols)):
        return True
    if not rs_cols or "stop_name_snapshot" not in set(rs_cols):
        return True

    null_code_count = int(
        conn.execute("SELECT COUNT(*) FROM stops WHERE stop_id IS NULL OR TRIM(stop_id) = ''").fetchone()[0]
    )
    if null_code_count > 0:
        return True

    if csv_records:
        valid_ids = {r["stop_id"].upper() for r in csv_records}
        existing_ids = {
            (r[0] or "").strip().upper()
            for r in conn.execute("SELECT stop_id FROM stops").fetchall()
        }
        if not existing_ids.issubset(valid_ids):
            return True

    return False


def _migrate_existing_db_to_csv_stops(
    conn: sqlite3.Connection, csv_records: list[dict[str, Any]]
) -> None:
    """
    Non-destructively migrate an existing legacy SQLite database so that:
    - `stops` contains ALL 50 starter CSV records (and zero duplicate/legacy rows).
    - ALL existing `routes`, `route_stops`, and `buses` rows are preserved intact.
    - Matching stops in `route_stops` are remapped to the corresponding CSV `stops.id`.
    - Legacy stops absent from the starter CSV (e.g., RS Puram, Pollachi, Valparai)
      keep their `route_stops` entry using `stop_name_snapshot` with `stop_id = NULL`.
    """
    # Snapshot existing route_stops with their original stop names before touching `stops`.
    existing_rs_rows = conn.execute(
        """
        SELECT rs.id, rs.route_id, rs.stop_order, rs.minutes_from_origin, s.name AS old_name
        FROM route_stops rs
        LEFT JOIN stops s ON s.id = rs.stop_id
        ORDER BY rs.route_id, rs.stop_order
        """
    ).fetchall()
    has_snapshot_col = "stop_name_snapshot" in set(_table_columns(conn, "route_stops"))
    existing_snapshot_map: dict[int, str] = {}
    if has_snapshot_col:
        for sr in conn.execute("SELECT id, stop_name_snapshot FROM route_stops").fetchall():
            if sr["stop_name_snapshot"]:
                existing_snapshot_map[int(sr["id"])] = sr["stop_name_snapshot"]

    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        conn.execute("DROP TABLE IF EXISTS stops_new")
        conn.execute(
            """
            CREATE TABLE stops_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                stop_id TEXT UNIQUE,
                name TEXT NOT NULL UNIQUE,
                area TEXT NOT NULL DEFAULT '',
                zone TEXT NOT NULL DEFAULT '',
                region TEXT NOT NULL DEFAULT '',
                stop_role TEXT NOT NULL DEFAULT '',
                is_hub INTEGER NOT NULL DEFAULT 0,
                evidence_status TEXT NOT NULL DEFAULT '',
                known_route_numbers TEXT NOT NULL DEFAULT '',
                latitude REAL,
                longitude REAL,
                data_source TEXT NOT NULL DEFAULT '',
                verification_note TEXT NOT NULL DEFAULT ''
            )
            """
        )

        # Populate stops_new with strictly the 50 CSV records.
        code_to_pk: dict[str, int] = {}
        name_lower_to_pk: dict[str, int] = {}
        for rec in csv_records:
            cur = conn.execute(
                """
                INSERT INTO stops_new (
                    stop_id, name, area, zone, region, stop_role, is_hub,
                    evidence_status, known_route_numbers, latitude, longitude,
                    data_source, verification_note
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rec["stop_id"],
                    rec["stop_name"],
                    rec["area"],
                    rec["region"],
                    rec["region"],
                    rec["stop_role"],
                    rec["is_hub"],
                    rec["evidence_status"],
                    rec["known_route_numbers"],
                    rec["latitude"],
                    rec["longitude"],
                    rec["data_source"],
                    rec["verification_note"],
                ),
            )
            pk = int(cur.lastrowid)
            code_to_pk[rec["stop_id"]] = pk
            name_lower_to_pk[rec["stop_name"].lower()] = pk

        conn.execute("DROP TABLE IF EXISTS route_stops_new")
        conn.execute(
            """
            CREATE TABLE route_stops_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                route_id INTEGER NOT NULL,
                stop_id INTEGER,
                stop_name_snapshot TEXT,
                stop_order INTEGER NOT NULL,
                minutes_from_origin INTEGER NOT NULL,
                FOREIGN KEY (route_id) REFERENCES routes(id) ON DELETE CASCADE,
                FOREIGN KEY (stop_id) REFERENCES stops(id) ON DELETE SET NULL,
                UNIQUE (route_id, stop_order)
            )
            """
        )

        for row in existing_rs_rows:
            old_name = _normalize_text(row["old_name"] or existing_snapshot_map.get(int(row["id"])))
            mapped_csv_code = LEGACY_STOP_TO_CSV_ID.get(old_name)
            if mapped_csv_code and mapped_csv_code in code_to_pk:
                new_stop_id = code_to_pk[mapped_csv_code]
            elif old_name.lower() in name_lower_to_pk:
                new_stop_id = name_lower_to_pk[old_name.lower()]
            else:
                new_stop_id = None

            conn.execute(
                """
                INSERT INTO route_stops_new (
                    id, route_id, stop_id, stop_name_snapshot, stop_order, minutes_from_origin
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    row["id"],
                    row["route_id"],
                    new_stop_id,
                    old_name if old_name else None,
                    row["stop_order"],
                    row["minutes_from_origin"],
                ),
            )

        conn.execute("DROP TABLE route_stops")
        conn.execute("DROP TABLE stops")
        conn.execute("ALTER TABLE stops_new RENAME TO stops")
        conn.execute("ALTER TABLE route_stops_new RENAME TO route_stops")
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")


def _seed_routes_and_buses(
    conn: sqlite3.Connection,
    code_to_pk: dict[str, int],
    name_lower_to_pk: dict[str, int],
) -> None:
    """Seed the existing simulated routes and buses mapped cleanly onto CSV stop IDs."""
    now = utc_now_iso()
    route_ids: dict[str, int] = {}

    for route in SEED_ROUTES:
        stops = route["stops"]
        origin = stops[0][0]
        destination = stops[-1][0]
        est_duration = stops[-1][1]
        cur = conn.execute(
            """
            INSERT INTO routes (
                route_code, route_name, corridor, origin, destination,
                estimated_duration_mins, distance_km, fare_inr
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                route["route_code"],
                route["route_name"],
                route["corridor"],
                origin,
                destination,
                est_duration,
                route["distance_km"],
                route["fare_inr"],
            ),
        )
        rid = int(cur.lastrowid)
        route_ids[route["route_code"]] = rid

        for order_idx, (stop_name, mins) in enumerate(stops):
            mapped_code = LEGACY_STOP_TO_CSV_ID.get(stop_name)
            if mapped_code and mapped_code in code_to_pk:
                stop_pk: int | None = code_to_pk[mapped_code]
            elif stop_name.lower() in name_lower_to_pk:
                stop_pk = name_lower_to_pk[stop_name.lower()]
            else:
                stop_pk = None

            conn.execute(
                """
                INSERT INTO route_stops (
                    route_id, stop_id, stop_name_snapshot, stop_order, minutes_from_origin
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (rid, stop_pk, stop_name, order_idx, mins),
            )

    for bus_number, route_code, bus_type, capacity, pax, dep_mins in SEED_BUSES:
        conn.execute(
            """
            INSERT INTO buses (
                bus_number, route_id, bus_type, capacity, passenger_count,
                next_departure_mins, is_simulated, last_updated
            )
            VALUES (?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (bus_number, route_ids[route_code], bus_type, capacity, pax, dep_mins, now),
        )


def sync_stops_from_csv(
    db_path: str = DEFAULT_DB_PATH, csv_path: str = DEFAULT_CSV_PATH
) -> int:
    """Ensure all records from the starter CSV are present in `stops` without duplicates."""
    csv_records = load_stops_csv(csv_path)
    conn = get_connection(db_path)
    try:
        if _needs_schema_migration(conn, csv_records):
            _migrate_existing_db_to_csv_stops(conn, csv_records)
        else:
            _upsert_csv_stops(conn, csv_records)
        conn.commit()
        count = int(conn.execute("SELECT COUNT(*) FROM stops").fetchone()[0])
        return count
    finally:
        conn.close()


def init_db(db_path: str = DEFAULT_DB_PATH, csv_path: str = DEFAULT_CSV_PATH) -> None:
    """
    Ensure SQLite database schema exists, import all 50 starter CSV bus stops
    (migrating legacy/stale DBs non-destructively), and seed simulated buses if empty.
    """
    csv_records = load_stops_csv(csv_path)
    conn = get_connection(db_path)
    try:
        existing_tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

        if "stops" in existing_tables and _needs_schema_migration(conn, csv_records):
            _migrate_existing_db_to_csv_stops(conn, csv_records)
            create_schema(conn)
        else:
            create_schema(conn)
            _upsert_csv_stops(conn, csv_records)

        # Ensure mapping dicts are up to date for seeding routes/buses if empty.
        stop_rows = conn.execute("SELECT id, stop_id, name FROM stops").fetchall()
        code_to_pk = {r["stop_id"]: int(r["id"]) for r in stop_rows if r["stop_id"]}
        name_lower_to_pk = {r["name"].lower(): int(r["id"]) for r in stop_rows}

        bus_count = int(conn.execute("SELECT COUNT(*) FROM buses").fetchone()[0])
        if bus_count == 0:
            conn.execute("DELETE FROM route_stops")
            conn.execute("DELETE FROM routes")
            _seed_routes_and_buses(conn, code_to_pk, name_lower_to_pk)

        conn.commit()
    finally:
        conn.close()


def reset_db(db_path: str = DEFAULT_DB_PATH, csv_path: str = DEFAULT_CSV_PATH) -> None:
    """Reset simulated buses/routes while preserving/re-syncing all 50 CSV bus stops."""
    csv_records = load_stops_csv(csv_path)
    conn = get_connection(db_path)
    try:
        if _needs_schema_migration(conn, csv_records):
            _migrate_existing_db_to_csv_stops(conn, csv_records)
        create_schema(conn)
        conn.execute("DELETE FROM buses")
        conn.execute("DELETE FROM route_stops")
        conn.execute("DELETE FROM routes")
        # Remove any non-CSV rows if present, then upsert the 50 CSV records cleanly.
        valid_ids = {r["stop_id"] for r in csv_records}
        placeholders = ",".join("?" for _ in valid_ids)
        conn.execute(
            f"DELETE FROM stops WHERE stop_id IS NULL OR stop_id NOT IN ({placeholders})",
            tuple(valid_ids),
        )
        code_to_pk = _upsert_csv_stops(conn, csv_records)
        stop_rows = conn.execute("SELECT id, name FROM stops").fetchall()
        name_lower_to_pk = {r["name"].lower(): int(r["id"]) for r in stop_rows}
        _seed_routes_and_buses(conn, code_to_pk, name_lower_to_pk)
        conn.commit()
    finally:
        conn.close()


def _format_stop_row(r: sqlite3.Row) -> dict[str, Any]:
    """Convert a SQLite stops row into a complete JSON-ready dictionary."""
    evidence = r["evidence_status"] or ""
    tier = _derive_verification_tier(evidence)
    lat = r["latitude"]
    lon = r["longitude"]
    return {
        "id": r["id"],
        "stop_id": r["stop_id"],
        "stop_name": r["name"],
        "name": r["name"],  # backward-compatible alias
        "area": r["area"],
        "region": r["region"],
        "zone": r["zone"] or r["region"],  # backward-compatible alias
        "stop_role": r["stop_role"],
        "is_hub": bool(r["is_hub"]),
        "evidence_status": evidence,
        "verification_tier": tier,
        "has_coordinates": lat is not None and lon is not None,
        "known_route_numbers": r["known_route_numbers"],
        "latitude": lat,
        "longitude": lon,
        "data_source": r["data_source"],
        "verification_note": r["verification_note"],
    }


def fetch_all_stops(db_path: str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Return all bus stops from SQLite sorted alphabetically with all CSV columns."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT
                id, stop_id, name, area, zone, region, stop_role, is_hub,
                evidence_status, known_route_numbers, latitude, longitude,
                data_source, verification_note
            FROM stops
            ORDER BY name ASC
            """
        ).fetchall()
        return [_format_stop_row(r) for r in rows]
    finally:
        conn.close()


def fetch_stop_by_identifier(
    identifier: str, db_path: str = DEFAULT_DB_PATH
) -> dict[str, Any] | None:
    """
    Look up a stop by case-insensitive, whitespace-normalized `stop_name` or `stop_id`.
    """
    normalized = _normalize_text(identifier)
    if not normalized:
        return None
    target_lower = normalized.lower()

    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT
                id, stop_id, name, area, zone, region, stop_role, is_hub,
                evidence_status, known_route_numbers, latitude, longitude,
                data_source, verification_note
            FROM stops
            WHERE LOWER(TRIM(name)) = LOWER(?) OR LOWER(TRIM(COALESCE(stop_id, ''))) = LOWER(?)
            LIMIT 1
            """,
            (normalized, normalized),
        ).fetchone()
        if row:
            return _format_stop_row(row)

        # Fallback: handle internal extra spaces (e.g. "Gandhipuram  Central   Bus Stand")
        all_rows = conn.execute(
            """
            SELECT
                id, stop_id, name, area, zone, region, stop_role, is_hub,
                evidence_status, known_route_numbers, latitude, longitude,
                data_source, verification_note
            FROM stops
            """
        ).fetchall()
        for r in all_rows:
            if (
                _normalize_text(r["name"]).lower() == target_lower
                or _normalize_text(r["stop_id"]).lower() == target_lower
            ):
                return _format_stop_row(r)
        return None
    finally:
        conn.close()


def fetch_all_buses_raw(db_path: str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Return all buses joined with route metadata and ordered stop timelines."""
    conn = get_connection(db_path)
    try:
        bus_rows = conn.execute(
            """
            SELECT
                b.id,
                b.bus_number,
                b.bus_type,
                b.capacity,
                b.passenger_count,
                b.next_departure_mins,
                b.is_simulated,
                b.last_updated,
                r.id AS route_id,
                r.route_code,
                r.route_name,
                r.corridor,
                r.origin,
                r.destination,
                r.estimated_duration_mins,
                r.distance_km,
                r.fare_inr
            FROM buses b
            JOIN routes r ON r.id = b.route_id
            ORDER BY b.next_departure_mins ASC, b.bus_number ASC
            """
        ).fetchall()

        stop_rows = conn.execute(
            """
            SELECT
                rs.route_id,
                rs.stop_order,
                rs.minutes_from_origin,
                rs.stop_name_snapshot,
                s.stop_id AS csv_stop_id,
                s.name AS stop_name,
                s.zone,
                s.region,
                s.is_hub,
                s.evidence_status
            FROM route_stops rs
            LEFT JOIN stops s ON s.id = rs.stop_id
            ORDER BY rs.route_id ASC, rs.stop_order ASC
            """
        ).fetchall()

        stops_by_route: dict[int, list[dict[str, Any]]] = {}
        for sr in stop_rows:
            resolved_name = sr["stop_name"] or sr["stop_name_snapshot"] or "Unknown stop"
            stops_by_route.setdefault(sr["route_id"], []).append(
                {
                    "stop_id": sr["csv_stop_id"],
                    "name": resolved_name,
                    "zone": sr["region"] or sr["zone"] or "Legacy / External",
                    "is_hub": bool(sr["is_hub"]) if sr["is_hub"] is not None else False,
                    "in_starter_csv": sr["csv_stop_id"] is not None,
                    "evidence_status": sr["evidence_status"] or "Not in starter CSV dataset",
                    "stop_order": sr["stop_order"],
                    "minutes_from_origin": sr["minutes_from_origin"],
                }
            )

        buses: list[dict[str, Any]] = []
        for br in bus_rows:
            stops = stops_by_route.get(br["route_id"], [])
            buses.append(
                {
                    "id": br["id"],
                    "bus_number": br["bus_number"],
                    "bus_type": br["bus_type"],
                    "capacity": br["capacity"],
                    "passenger_count": br["passenger_count"],
                    "next_departure_mins": br["next_departure_mins"],
                    "is_simulated": bool(br["is_simulated"]),
                    "last_updated": br["last_updated"],
                    "route_id": br["route_id"],
                    "route_code": br["route_code"],
                    "route_name": br["route_name"],
                    "corridor": br["corridor"],
                    "origin": br["origin"],
                    "destination": br["destination"],
                    "estimated_duration_mins": br["estimated_duration_mins"],
                    "distance_km": br["distance_km"],
                    "fare_inr": br["fare_inr"],
                    "stops": stops,
                }
            )
        return buses
    finally:
        conn.close()


def fetch_bus_raw_by_id(bus_id: int, db_path: str = DEFAULT_DB_PATH) -> dict[str, Any] | None:
    """Return a single bus with route and stop details, or None if not found."""
    for bus in fetch_all_buses_raw(db_path):
        if bus["id"] == bus_id:
            return bus
    return None


def update_bus_passenger_count(
    bus_id: int, passenger_count: int, db_path: str = DEFAULT_DB_PATH
) -> dict[str, Any] | None:
    """Update passenger_count for a bus after validating capacity constraints."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT id, capacity FROM buses WHERE id = ?", (bus_id,)
        ).fetchone()
        if row is None:
            return None

        capacity = int(row["capacity"])
        if passenger_count < 0 or passenger_count > capacity:
            raise ValueError(
                f"Passenger count must be between 0 and capacity ({capacity})."
            )

        now = utc_now_iso()
        conn.execute(
            "UPDATE buses SET passenger_count = ?, last_updated = ? WHERE id = ?",
            (passenger_count, now, bus_id),
        )
        conn.commit()
    finally:
        conn.close()

    return fetch_bus_raw_by_id(bus_id, db_path)


def simulate_crowd_shift(db_path: str = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """
    Simulate realistic boarding/alighting changes across all buses.
    Strictly simulated data for testing crowd detection and route switching.
    """
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT id, capacity, passenger_count FROM buses"
        ).fetchall()
        now = utc_now_iso()
        for r in rows:
            cap = int(r["capacity"])
            current = int(r["passenger_count"])
            delta = random.randint(-18, 18)
            updated = max(0, min(cap, current + delta))
            conn.execute(
                "UPDATE buses SET passenger_count = ?, last_updated = ? WHERE id = ?",
                (updated, now, r["id"]),
            )
        conn.commit()
    finally:
        conn.close()

    return fetch_all_buses_raw(db_path)
