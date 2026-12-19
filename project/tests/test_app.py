"""Automated unit, migration, and API integration tests for Coimbatore Smart Bus system."""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from database import REQUIRED_CSV_COLUMNS, init_db, load_stops_csv
from recommender import (
    calculate_occupancy,
    classify_crowd,
    match_preliminary_routes,
    parse_known_route_numbers,
)


class TestCrowdAndCSVHelpers(unittest.TestCase):
    def test_calculate_occupancy(self):
        self.assertEqual(calculate_occupancy(0, 60), 0.0)
        self.assertEqual(calculate_occupancy(18, 60), 30.0)
        self.assertEqual(calculate_occupancy(30, 60), 50.0)
        self.assertEqual(calculate_occupancy(60, 60), 100.0)
        self.assertEqual(calculate_occupancy(10, 0), 0.0)

    def test_classify_thresholds(self):
        self.assertEqual(classify_crowd(0.0)["level"], "Low")
        self.assertEqual(classify_crowd(30.0)["level"], "Low")
        self.assertEqual(classify_crowd(30.1)["level"], "Medium")
        self.assertEqual(classify_crowd(60.0)["level"], "Medium")
        self.assertEqual(classify_crowd(60.1)["level"], "High")
        self.assertEqual(classify_crowd(85.0)["level"], "High")
        self.assertEqual(classify_crowd(85.1)["level"], "Full")
        self.assertEqual(classify_crowd(100.0)["level"], "Full")

    def test_csv_loads_all_50_stops_with_no_invented_coords(self):
        records = load_stops_csv()
        self.assertEqual(len(records), 50)
        self.assertEqual(len({r["stop_id"] for r in records}), 50)
        self.assertEqual(len({r["stop_name"] for r in records}), 50)
        for col in REQUIRED_CSV_COLUMNS:
            self.assertIn(col, records[0])
        # Missing lat/lon MUST remain None (never invented)
        self.assertTrue(all(r["latitude"] is None for r in records))
        self.assertTrue(all(r["longitude"] is None for r in records))

    def test_parse_known_route_numbers(self):
        p1 = parse_known_route_numbers("1A; 3E; 70; 95")
        self.assertEqual(p1["route_numbers"], ["1A", "3E", "70", "95"])
        self.assertIsNone(p1["descriptive_note"])

        p2 = parse_known_route_numbers("Multiple city routes")
        self.assertEqual(p2["route_numbers"], [])
        self.assertEqual(p2["descriptive_note"], "Multiple city routes")

        p3 = parse_known_route_numbers("")
        self.assertEqual(p3["route_numbers"], [])
        self.assertIsNone(p3["descriptive_note"])


class TestLegacyMigration(unittest.TestCase):
    def test_non_destructive_migration_preserves_routes_and_buses(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "legacy.db")
            conn = sqlite3.connect(db_path)
            conn.executescript(
                """
                CREATE TABLE stops (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, zone TEXT NOT NULL, is_hub INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE routes (id INTEGER PRIMARY KEY AUTOINCREMENT, route_code TEXT NOT NULL UNIQUE, route_name TEXT NOT NULL, corridor TEXT NOT NULL, origin TEXT NOT NULL, destination TEXT NOT NULL, estimated_duration_mins INTEGER NOT NULL, distance_km REAL NOT NULL, fare_inr INTEGER NOT NULL);
                CREATE TABLE route_stops (id INTEGER PRIMARY KEY AUTOINCREMENT, route_id INTEGER NOT NULL, stop_id INTEGER NOT NULL, stop_order INTEGER NOT NULL, minutes_from_origin INTEGER NOT NULL, FOREIGN KEY(route_id) REFERENCES routes(id) ON DELETE CASCADE, FOREIGN KEY(stop_id) REFERENCES stops(id) ON DELETE CASCADE);
                CREATE TABLE buses (id INTEGER PRIMARY KEY AUTOINCREMENT, bus_number TEXT NOT NULL UNIQUE, route_id INTEGER NOT NULL, bus_type TEXT NOT NULL, capacity INTEGER NOT NULL, passenger_count INTEGER NOT NULL, next_departure_mins INTEGER NOT NULL, is_simulated INTEGER NOT NULL DEFAULT 1, last_updated TEXT NOT NULL, FOREIGN KEY(route_id) REFERENCES routes(id) ON DELETE CASCADE);
                INSERT INTO stops (id, name, zone, is_hub) VALUES (1, 'Gandhipuram', 'Central', 1), (2, 'RS Puram', 'West', 1), (3, 'Marudhamalai', 'West', 0), (4, 'Pollachi', 'South', 0);
                INSERT INTO routes (id, route_code, route_name, corridor, origin, destination, estimated_duration_mins, distance_km, fare_inr) VALUES (1, 'R70-W', 'Gandhipuram - Marudhamalai', 'West', 'Gandhipuram', 'Marudhamalai', 36, 14.8, 18), (2, 'RV1-H', 'Pollachi route', 'Hill', 'Pollachi', 'Pollachi', 60, 40.0, 50);
                INSERT INTO route_stops (route_id, stop_id, stop_order, minutes_from_origin) VALUES (1, 1, 0, 0), (1, 2, 1, 10), (1, 3, 2, 36), (2, 4, 0, 0);
                INSERT INTO buses (bus_number, route_id, bus_type, capacity, passenger_count, next_departure_mins, is_simulated, last_updated) VALUES ('70A', 1, 'Ordinary', 60, 40, 5, 1, '2026-01-01T00:00:00Z'), ('V1', 2, 'Ghat', 45, 42, 10, 1, '2026-01-01T00:00:00Z');
                """
            )
            conn.commit()
            conn.close()

            init_db(db_path)
            # Re-run to ensure idempotency
            init_db(db_path)

            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM stops").fetchone()[0], 50)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM routes").fetchone()[0], 2)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM route_stops").fetchone()[0], 4)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM buses").fetchone()[0], 2)

            # Check remapped stops & preserved non-CSV snapshot stop
            rs = conn.execute(
                """
                SELECT rs.stop_order, rs.stop_name_snapshot, s.stop_id AS csv_id, s.name AS csv_name
                FROM route_stops rs LEFT JOIN stops s ON s.id = rs.stop_id
                WHERE rs.route_id = 1 ORDER BY rs.stop_order
                """
            ).fetchall()
            self.assertEqual(rs[0]["csv_id"], "CBE001")
            self.assertIsNone(rs[1]["csv_id"])
            self.assertEqual(rs[1]["stop_name_snapshot"], "RS Puram")
            self.assertEqual(rs[2]["csv_id"], "CBE016")
            conn.close()


class TestSmartBusAPI(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_bus.db")
        self.app = create_app(db_path=self.db_path)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_home_page_has_all_50_dropdown_stops(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Coimbatore Smart Bus", html)
        self.assertIn("coimbatore_bus_stops_starter.csv", html)
        # Every CSV stop name appears in both source and destination <select> dropdowns
        stops = self.client.get("/api/stops").get_json()["stops"]
        self.assertEqual(len(stops), 50)
        for s in stops:
            needle = f'value="{s["name"]}"'
            self.assertGreaterEqual(html.count(needle), 2, f"Missing dropdown option for {s['name']}")

    def test_api_stops_preserves_all_csv_columns_and_null_coords(self):
        data = self.client.get("/api/stops").get_json()
        self.assertEqual(data["count"], 50)
        self.assertEqual(data["total_stops"], 50)
        self.assertFalse(data["coordinates_available"])
        self.assertEqual(data["with_coordinates_count"], 0)
        self.assertTrue(data["all_records_require_live_verification"])
        self.assertGreaterEqual(data["needs_verification_count"], 2)

        first = data["stops"][0]
        for col in REQUIRED_CSV_COLUMNS:
            self.assertIn(col, first)
        self.assertTrue(all(s["latitude"] is None and s["longitude"] is None for s in data["stops"]))

    def test_list_buses_filter_and_sort(self):
        data = self.client.get("/api/buses").get_json()
        self.assertGreaterEqual(data["total_count"], 20)
        self.assertEqual(data["summary"]["total_buses"], data["total_count"])
        self.assertTrue(data["is_simulated"])

        full_only = self.client.get("/api/buses?crowd_level=Full").get_json()
        self.assertGreater(full_only["count"], 0)
        for bus in full_only["buses"]:
            self.assertEqual(bus["crowd_level"], "Full")

        invalid_filter = self.client.get("/api/buses?crowd_level=Extreme")
        self.assertEqual(invalid_filter.status_code, 400)

        sorted_asc = self.client.get("/api/buses?sort=occupancy_asc").get_json()["buses"]
        occs = [b["occupancy_pct"] for b in sorted_asc]
        self.assertEqual(occs, sorted(occs))

    def test_search_validation(self):
        self.assertEqual(self.client.post("/api/search", json={}).status_code, 400)
        self.assertEqual(
            self.client.post("/api/search", json={"source": "Gandhipuram Central Bus Stand", "destination": ""}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/search",
                json={"source": "Gandhipuram Central Bus Stand", "destination": "Gandhipuram Central Bus Stand"},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/search", json={"source": "CBE001", "destination": "CBE001"}).status_code,
            400,
        )
        resp = self.client.post(
            "/api/search", json={"source": "Gandhipuram Central Bus Stand", "destination": "Mars"}
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Unknown stop", resp.get_json()["error"])

    def test_normal_direct_recommendation_and_prelim_match(self):
        resp = self.client.post(
            "/api/search",
            json={"source": "Gandhipuram Central Bus Stand", "destination": "Maruthamalai"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["status"], "direct_recommended")
        self.assertFalse(data["alternative_triggered"])
        self.assertEqual(data["recommended"]["bus_number"], "70B")
        self.assertEqual(data["recommended"]["crowd_level"], "Low")
        self.assertEqual(data["preliminary_route_match"]["direct_route_numbers"], ["70"])

    def test_next_two_full_triggers_later_direct_and_transfer(self):
        resp = self.client.post(
            "/api/search",
            json={"source": "CBE001", "destination": "CBE035"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["source"], "Gandhipuram Central Bus Stand")
        self.assertEqual(data["destination"], "SITRA")
        self.assertTrue(data["next_two_direct_full"])
        self.assertTrue(data["alternative_triggered"])
        self.assertEqual(data["status"], "alternative_recommended")
        self.assertEqual(data["recommended"]["bus_number"], "96A")
        self.assertEqual(data["recommended"]["option_type"], "later_direct")
        alt_types = {a["option_type"] for a in data["alternative_routes"]}
        self.assertIn("transfer", alt_types)

    def test_next_two_full_triggers_transfer_when_no_later_direct(self):
        resp = self.client.post(
            "/api/search",
            json={"source": "Gandhipuram Central Bus Stand", "destination": "Thudiyalur"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["next_two_direct_full"])
        self.assertEqual(data["status"], "alternative_recommended")
        self.assertEqual(data["recommended"]["option_type"], "transfer")
        self.assertEqual(len(data["recommended"]["legs"]), 2)

    def test_preliminary_route_match_without_fabricated_schedule(self):
        resp = self.client.post(
            "/api/search",
            json={"source": "Gandhipuram Central Bus Stand", "destination": "Ondipudur"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertIsNone(data["recommended"])
        self.assertEqual(data["direct_buses"], [])
        self.assertEqual(data["preliminary_route_match"]["match_type"], "direct_reference")
        self.assertEqual(data["preliminary_route_match"]["direct_route_numbers"], ["1A"])
        self.assertIn("No simulated bus occupancy record", data["message"])

    def test_multiple_city_routes_note_handled_cleanly(self):
        resp = self.client.post(
            "/api/search",
            json={"source": "Gandhipuram Town Bus Stand", "destination": "Annur"},
        )
        self.assertEqual(resp.status_code, 200)
        prelim = resp.get_json()["preliminary_route_match"]
        self.assertEqual(prelim["source_route_numbers"], [])
        self.assertEqual(prelim["source_descriptive_note"], "Multiple city routes")
        self.assertTrue(any("Multiple city routes" in n for n in prelim["notes"]))

    def test_update_occupancy_changes_recommendation_and_validates(self):
        buses = self.client.get("/api/buses").get_json()["buses"]
        bus_14a = next(b for b in buses if b["bus_number"] == "14A")

        self.assertEqual(
            self.client.put(f"/api/buses/{bus_14a['id']}/occupancy", json={"passenger_count": -1}).status_code,
            400,
        )
        self.assertEqual(
            self.client.put(
                f"/api/buses/{bus_14a['id']}/occupancy",
                json={"passenger_count": bus_14a["capacity"] + 5},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.put(f"/api/buses/{bus_14a['id']}/occupancy", json={"passenger_count": "abc"}).status_code,
            400,
        )

        upd = self.client.put(
            f"/api/buses/{bus_14a['id']}/occupancy",
            json={"passenger_count": 10},
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.get_json()["bus"]["crowd_level"], "Low")

        search = self.client.post(
            "/api/search",
            json={"source": "Gandhipuram Central Bus Stand", "destination": "SITRA"},
        ).get_json()
        self.assertEqual(search["status"], "direct_recommended")
        self.assertFalse(search["alternative_triggered"])
        self.assertEqual(search["recommended"]["bus_number"], "14A")

    def test_simulate_and_reset_keep_all_50_stops(self):
        sim = self.client.post("/api/simulate")
        self.assertEqual(sim.status_code, 200)
        self.assertTrue(sim.get_json()["is_simulated"])

        reset = self.client.post("/api/reset")
        self.assertEqual(reset.status_code, 200)
        self.assertEqual(reset.get_json()["stops_count"], 50)
        buses = reset.get_json()["buses"]
        bus_14a = next(b for b in buses if b["bus_number"] == "14A")
        self.assertEqual(bus_14a["passenger_count"], 56)

    def test_all_50_stops_accepted_as_source_and_destination_with_normalization(self):
        stops = self.client.get("/api/stops").get_json()["stops"]
        self.assertEqual(len(stops), 50)
        self.assertTrue(any(s["stop_id"] == "CBE039" and s["name"] == "Ganapathy" for s in stops))

        for idx, stop in enumerate(stops):
            partner = stops[(idx + 1) % len(stops)]
            # Test each stop as source (with leading/trailing spaces & lowercase)
            resp_src = self.client.post(
                "/api/search",
                json={"source": f"  {stop['name'].lower()}  ", "destination": partner["name"]},
            )
            self.assertEqual(
                resp_src.status_code,
                200,
                f"Failed as source: {stop['stop_id']} {stop['name']} -> {resp_src.get_json()}",
            )
            self.assertEqual(resp_src.get_json()["source"], stop["name"])

            # Test each stop as destination (by stop_id with uppercase & spaces)
            resp_dst = self.client.post(
                "/api/search",
                json={"source": partner["name"], "destination": f"  {stop['stop_id'].lower()}  "},
            )
            self.assertEqual(
                resp_dst.status_code,
                200,
                f"Failed as destination: {stop['stop_id']} {stop['name']} -> {resp_dst.get_json()}",
            )
            self.assertEqual(resp_dst.get_json()["destination"], stop["name"])

        # Specifically verify internal extra whitespace normalization (general rule, not special-cased)
        ws = self.client.post(
            "/api/search",
            json={"source": "  gandhipuram   central   bus  stand  ", "destination": "  ganapathy  "},
        )
        self.assertEqual(ws.status_code, 200)
        self.assertEqual(ws.get_json()["source"], "Gandhipuram Central Bus Stand")
        self.assertEqual(ws.get_json()["destination"], "Ganapathy")

    def test_recovers_from_stale_null_stop_id_legacy_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "stale.db")
            # Initialize valid 50-stop DB first
            init_db(db_path)
            # Simulate an old server calling Reset and overwriting stops with 21 NULL stop_id rows
            conn = sqlite3.connect(db_path)
            conn.execute("DELETE FROM stops")
            conn.execute(
                "INSERT INTO stops (name, zone, is_hub) VALUES ('Gandhipuram', 'Central', 1), ('RS Puram', 'West', 1)"
            )
            conn.commit()
            conn.close()

            # Re-initializing MUST detect NULL stop_id rows, remove them, and restore all 50 CSV stops
            init_db(db_path)
            conn = sqlite3.connect(db_path)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM stops").fetchone()[0], 50)
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM stops WHERE stop_id IS NULL").fetchone()[0], 0
            )
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM stops WHERE stop_id = 'CBE039'").fetchone()[0], 1
            )
            conn.close()


if __name__ == "__main__":
    unittest.main()
