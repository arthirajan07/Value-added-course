"""
Smart Bus Crowd Detection and Alternative Route Recommendation System – Coimbatore.

Flask web server providing the public transit dashboard and REST API backed by
SQLite. All bus data, passenger counts, and schedules are SIMULATED sample data.
"""

from __future__ import annotations

import os
from typing import Any

from flask import Flask, jsonify, render_template, request

from database import (
    DEFAULT_CSV_PATH,
    DEFAULT_DB_PATH,
    fetch_all_buses_raw,
    fetch_all_stops,
    fetch_bus_raw_by_id,
    fetch_stop_by_identifier,
    init_db,
    reset_db,
    simulate_crowd_shift,
    update_bus_passenger_count,
)
from recommender import (
    compute_fleet_summary,
    enrich_bus,
    match_preliminary_routes,
    recommend_routes,
)

VALID_CROWD_LEVELS = {"low": "Low", "medium": "Medium", "high": "High", "full": "Full"}


def _get_enriched_buses(db_path: str) -> list[dict[str, Any]]:
    """Fetch all buses from SQLite and attach computed occupancy & crowd metadata."""
    return [enrich_bus(b) for b in fetch_all_buses_raw(db_path)]


def _filter_and_sort_buses(
    buses: list[dict[str, Any]],
    query: str = "",
    crowd_level: str = "",
    sort_by: str = "departure",
) -> list[dict[str, Any]]:
    """Filter bus list by text query / crowd level and apply requested sort order."""
    filtered = buses

    if query:
        q = query.strip().lower()
        filtered = [
            b
            for b in filtered
            if q in b["bus_number"].lower()
            or q in b["route_name"].lower()
            or q in b["corridor"].lower()
            or q in b["bus_type"].lower()
            or any(q in s["name"].lower() for s in b["stops"])
        ]

    if crowd_level and crowd_level.strip().lower() != "all":
        canonical = VALID_CROWD_LEVELS.get(crowd_level.strip().lower())
        if canonical:
            filtered = [b for b in filtered if b["crowd_level"] == canonical]

    if sort_by == "occupancy_asc":
        filtered = sorted(filtered, key=lambda b: (b["occupancy_pct"], b["next_departure_mins"]))
    elif sort_by == "occupancy_desc":
        filtered = sorted(filtered, key=lambda b: (-b["occupancy_pct"], b["next_departure_mins"]))
    elif sort_by == "bus_number":
        filtered = sorted(filtered, key=lambda b: b["bus_number"])
    else:  # default: departure
        filtered = sorted(filtered, key=lambda b: (b["next_departure_mins"], b["bus_number"]))

    return filtered


def create_app(db_path: str | None = None, csv_path: str | None = None) -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__)
    resolved_db_path = db_path or os.environ.get("BUS_DB_PATH", DEFAULT_DB_PATH)
    resolved_csv_path = csv_path or os.environ.get("BUS_STOPS_CSV_PATH", DEFAULT_CSV_PATH)
    app.config["DB_PATH"] = resolved_db_path
    app.config["CSV_PATH"] = resolved_csv_path

    # Automatically create/migrate SQLite DB and import all 50 starter CSV bus stops
    init_db(resolved_db_path, resolved_csv_path)

    @app.after_request
    def disable_stale_cache(response):
        if request.path == "/" or request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
        return response

    @app.route("/")
    def index():
        """Serve the main responsive Coimbatore Smart Bus dashboard."""
        stops = fetch_all_stops(app.config["DB_PATH"])
        return render_template("index.html", stops=stops)

    @app.route("/api/health", methods=["GET"])
    def health():
        return jsonify(
            {
                "status": "ok",
                "app": "Smart Bus Crowd Detection and Alternative Route Recommendation System – Coimbatore",
                "simulated_data": True,
            }
        )

    @app.route("/api/stops", methods=["GET"])
    def list_stops():
        stops = fetch_all_stops(app.config["DB_PATH"])
        needs_verify = sum(1 for s in stops if s["verification_tier"] == "needs_verification")
        with_routes = sum(1 for s in stops if s["known_route_numbers"])
        with_coords = sum(1 for s in stops if s["has_coordinates"])
        return jsonify(
            {
                "stops": stops,
                "count": len(stops),
                "total_stops": len(stops),
                "dataset_file": os.path.basename(app.config["CSV_PATH"]),
                "with_known_routes_count": with_routes,
                "with_coordinates_count": with_coords,
                "coordinates_available": with_coords > 0,
                "needs_verification_count": needs_verify,
                "all_records_require_live_verification": True,
                "is_simulated": False,
            }
        )

    @app.route("/api/buses", methods=["GET"])
    def list_buses():
        query = request.args.get("q", "").strip()
        crowd_level = request.args.get("crowd_level", "").strip()
        sort_by = request.args.get("sort", "departure").strip()

        all_buses = _get_enriched_buses(app.config["DB_PATH"])
        summary = compute_fleet_summary(all_buses)

        if crowd_level and crowd_level.lower() != "all":
            if crowd_level.lower() not in VALID_CROWD_LEVELS:
                return (
                    jsonify(
                        {
                            "error": "Invalid crowd_level filter. Use Low, Medium, High, Full, or All."
                        }
                    ),
                    400,
                )

        filtered = _filter_and_sort_buses(
            all_buses, query=query, crowd_level=crowd_level, sort_by=sort_by
        )
        return jsonify(
            {
                "buses": filtered,
                "count": len(filtered),
                "total_count": len(all_buses),
                "summary": summary,
                "is_simulated": True,
            }
        )

    @app.route("/api/buses/<int:bus_id>", methods=["GET"])
    def get_bus(bus_id: int):
        raw = fetch_bus_raw_by_id(bus_id, app.config["DB_PATH"])
        if raw is None:
            return jsonify({"error": f"Bus with ID {bus_id} not found."}), 404
        return jsonify({"bus": enrich_bus(raw), "is_simulated": True})

    @app.route("/api/buses/<int:bus_id>/occupancy", methods=["PUT"])
    def update_occupancy(bus_id: int):
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or "passenger_count" not in payload:
            return (
                jsonify({"error": "JSON body with integer field 'passenger_count' is required."}),
                400,
            )

        raw_value = payload["passenger_count"]
        if isinstance(raw_value, bool):
            return jsonify({"error": "'passenger_count' must be a whole number."}), 400
        try:
            passenger_count = int(raw_value)
            if float(raw_value) != passenger_count:
                raise ValueError("Not an integer")
        except (TypeError, ValueError):
            return jsonify({"error": "'passenger_count' must be a whole number."}), 400

        try:
            updated_raw = update_bus_passenger_count(
                bus_id, passenger_count, app.config["DB_PATH"]
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        if updated_raw is None:
            return jsonify({"error": f"Bus with ID {bus_id} not found."}), 404

        all_buses = _get_enriched_buses(app.config["DB_PATH"])
        return jsonify(
            {
                "message": f"Updated simulated passenger count for Bus {updated_raw['bus_number']}.",
                "bus": enrich_bus(updated_raw),
                "summary": compute_fleet_summary(all_buses),
                "is_simulated": True,
            }
        )

    @app.route("/api/search", methods=["GET", "POST"])
    def search_routes():
        if request.method == "POST":
            payload = request.get_json(silent=True) or {}
            source = " ".join(str(payload.get("source", "")).split())
            destination = " ".join(str(payload.get("destination", "")).split())
        else:
            source = " ".join(request.args.get("source", "").split())
            destination = " ".join(request.args.get("destination", "").split())

        # Input validation
        if not source and not destination:
            return (
                jsonify({"error": "Please enter both a starting point and a destination."}),
                400,
            )
        if not source:
            return jsonify({"error": "Please enter a starting point."}), 400
        if not destination:
            return jsonify({"error": "Please enter a destination."}), 400
        if source.lower() == destination.lower():
            return (
                jsonify(
                    {
                        "error": "Starting point and destination cannot be the same stop. Please choose two different Coimbatore stops."
                    }
                ),
                400,
            )

        stops = fetch_all_stops(app.config["DB_PATH"])
        src_stop = fetch_stop_by_identifier(source, app.config["DB_PATH"])
        dst_stop = fetch_stop_by_identifier(destination, app.config["DB_PATH"])

        invalid_stops: list[str] = []
        if src_stop is None:
            invalid_stops.append(f"'{source}'")
        if dst_stop is None:
            invalid_stops.append(f"'{destination}'")

        if invalid_stops:
            return (
                jsonify(
                    {
                        "error": (
                            f"Unknown stop(s): {', '.join(invalid_stops)}. "
                            f"Please select valid Coimbatore stops from the 50-stop dropdown list."
                        ),
                        "available_stops": [s["name"] for s in stops],
                    }
                ),
                400,
            )

        if src_stop["stop_id"] == dst_stop["stop_id"]:
            return (
                jsonify(
                    {
                        "error": "Starting point and destination cannot be the same stop. Please choose two different Coimbatore stops."
                    }
                ),
                400,
            )

        all_buses = _get_enriched_buses(app.config["DB_PATH"])
        result = recommend_routes(all_buses, src_stop["name"], dst_stop["name"])
        prelim = match_preliminary_routes(stops, src_stop, dst_stop)

        result["source_stop"] = src_stop
        result["destination_stop"] = dst_stop
        result["preliminary_route_match"] = prelim

        # Honest messaging when no simulated bus record exists for a CSV stop pair
        if (
            result["status"] == "no_suitable_alternative"
            and not result["direct_buses"]
            and not result["alternative_routes"]
        ):
            if prelim["match_type"] == "direct_reference":
                result["message"] = (
                    f"No simulated bus occupancy record exists between {src_stop['name']} and "
                    f"{dst_stop['name']} yet (we do not fabricate schedules or passenger counts). "
                    f"However, starter CSV preliminary route matching found shared route number(s): "
                    f"{', '.join(prelim['direct_route_numbers'])}."
                )
            elif prelim["match_type"] == "transfer_reference":
                result["message"] = (
                    f"No simulated bus occupancy record exists between {src_stop['name']} and "
                    f"{dst_stop['name']} yet (we do not fabricate schedules or passenger counts). "
                    f"See preliminary 1-transfer route references from the starter CSV below."
                )

        return jsonify(result)

    @app.route("/api/simulate", methods=["POST"])
    def simulate():
        raw_buses = simulate_crowd_shift(app.config["DB_PATH"])
        enriched = [enrich_bus(b) for b in raw_buses]
        return jsonify(
            {
                "message": "Simulated passenger counts updated across all Coimbatore buses.",
                "buses": enriched,
                "summary": compute_fleet_summary(enriched),
                "is_simulated": True,
            }
        )

    @app.route("/api/reset", methods=["POST"])
    def reset():
        reset_db(app.config["DB_PATH"], app.config["CSV_PATH"])
        enriched = _get_enriched_buses(app.config["DB_PATH"])
        return jsonify(
            {
                "message": "Simulated bus data reset while keeping all 50 starter CSV bus stops.",
                "buses": enriched,
                "summary": compute_fleet_summary(enriched),
                "stops_count": len(fetch_all_stops(app.config["DB_PATH"])),
                "is_simulated": True,
            }
        )

    @app.errorhandler(404)
    def not_found(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "API endpoint not found."}), 404
        return render_template("index.html", stops=fetch_all_stops(app.config["DB_PATH"])), 404

    @app.errorhandler(405)
    def method_not_allowed(_err):
        return jsonify({"error": "HTTP method not allowed for this endpoint."}), 405

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
