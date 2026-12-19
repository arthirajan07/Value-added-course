"""
Crowd detection, occupancy calculation, and alternative route recommendation engine.

Classification thresholds:
  0–30%   : Low
  31–60%  : Medium
  61–85%  : High
  86–100% : Full
"""

from __future__ import annotations

from typing import Any

TRANSFER_BUFFER_MINS = 6


def parse_known_route_numbers(raw_value: str | None) -> dict[str, Any]:
    """
    Parse semicolon-separated `known_route_numbers` from the starter CSV.

    Descriptive text such as "Multiple city routes" is preserved separately in
    `descriptive_note` so it is never treated as a literal bus route number.
    """
    cleaned = (raw_value or "").strip()
    if not cleaned:
        return {"route_numbers": [], "raw": "", "descriptive_note": None}

    if "multiple" in cleaned.lower():
        return {"route_numbers": [], "raw": cleaned, "descriptive_note": cleaned}

    tokens: list[str] = []
    seen: set[str] = set()
    for part in cleaned.split(";"):
        tok = part.strip()
        if not tok:
            continue
        key = tok.upper()
        if key not in seen:
            seen.add(key)
            tokens.append(tok)

    return {"route_numbers": tokens, "raw": cleaned, "descriptive_note": None}


def match_preliminary_routes(
    stops: list[dict[str, Any]],
    source_stop: dict[str, Any],
    dest_stop: dict[str, Any],
    max_transfer_suggestions: int = 4,
) -> dict[str, Any]:
    """
    Preliminary route matching between two CSV stops using `known_route_numbers`.

    IMPORTANT: Matching is strictly reference-based from the unverified starter CSV
    and does NOT invent travel times, schedules, fares, or passenger counts.
    """
    src_parsed = parse_known_route_numbers(source_stop.get("known_route_numbers"))
    dst_parsed = parse_known_route_numbers(dest_stop.get("known_route_numbers"))

    src_map = {r.upper(): r for r in src_parsed["route_numbers"]}
    dst_map = {r.upper(): r for r in dst_parsed["route_numbers"]}

    shared_keys = sorted(set(src_map.keys()) & set(dst_map.keys()))
    direct_shared = [src_map[k] for k in shared_keys]

    transfer_refs: list[dict[str, Any]] = []
    if not direct_shared and src_map and dst_map:
        src_code = (source_stop.get("stop_id") or "").upper()
        dst_code = (dest_stop.get("stop_id") or "").upper()

        for via in stops:
            via_code = (via.get("stop_id") or "").upper()
            if via_code in {src_code, dst_code}:
                continue
            via_parsed = parse_known_route_numbers(via.get("known_route_numbers"))
            if not via_parsed["route_numbers"]:
                continue
            via_map = {r.upper(): r for r in via_parsed["route_numbers"]}
            leg1_keys = sorted(set(src_map.keys()) & set(via_map.keys()))
            leg2_keys = sorted(set(via_map.keys()) & set(dst_map.keys()))
            if leg1_keys and leg2_keys:
                transfer_refs.append(
                    {
                        "via_stop_id": via.get("stop_id"),
                        "via_stop_name": via.get("stop_name") or via.get("name"),
                        "via_region": via.get("region"),
                        "via_evidence_status": via.get("evidence_status"),
                        "first_leg_routes": [src_map[k] for k in leg1_keys],
                        "second_leg_routes": [dst_map[k] for k in leg2_keys],
                    }
                )

        # Prefer major terminals / interchanges first for transfer hints
        transfer_refs.sort(
            key=lambda t: (
                0 if "terminal" in (t.get("via_evidence_status") or "").lower() else 1,
                -(len(t["first_leg_routes"]) + len(t["second_leg_routes"])),
                t["via_stop_name"] or "",
            )
        )
        transfer_refs = transfer_refs[:max_transfer_suggestions]

    # Build honest status & explanation message
    notes: list[str] = []
    if src_parsed["descriptive_note"]:
        notes.append(
            f"{source_stop['name']} lists '{src_parsed['descriptive_note']}' (exact route numbers not itemized)."
        )
    elif not src_parsed["route_numbers"]:
        notes.append(
            f"{source_stop['name']} has no route numbers listed in the starter CSV."
        )

    if dst_parsed["descriptive_note"]:
        notes.append(
            f"{dest_stop['name']} lists '{dst_parsed['descriptive_note']}' (exact route numbers not itemized)."
        )
    elif not dst_parsed["route_numbers"]:
        notes.append(
            f"{dest_stop['name']} has no route numbers listed in the starter CSV."
        )

    if direct_shared:
        match_type = "direct_reference"
        summary_message = (
            f"Preliminary CSV match: Route(s) {', '.join(direct_shared)} appear in "
            f"known_route_numbers for both {source_stop['name']} and {dest_stop['name']}. "
            f"Verify actual direction, intermediate stops, and live service before travel."
        )
    elif transfer_refs:
        match_type = "transfer_reference"
        first_via = transfer_refs[0]["via_stop_name"]
        summary_message = (
            f"No direct shared route number found in starter CSV. Found {len(transfer_refs)} "
            f"preliminary 1-transfer reference(s), e.g., via {first_via}. "
            f"Verify exact route paths and timings before live use."
        )
    else:
        match_type = "no_reference_match"
        summary_message = (
            f"No overlapping route numbers found between {source_stop['name']} and "
            f"{dest_stop['name']} in the starter CSV dataset. "
            f"Missing route numbers are not fabricated — verify locally."
        )

    return {
        "match_type": match_type,
        "direct_route_numbers": direct_shared,
        "transfer_references": transfer_refs,
        "source_route_numbers": src_parsed["route_numbers"],
        "destination_route_numbers": dst_parsed["route_numbers"],
        "source_descriptive_note": src_parsed["descriptive_note"],
        "destination_descriptive_note": dst_parsed["descriptive_note"],
        "notes": notes,
        "summary_message": summary_message,
        "data_verified_live": False,
        "disclaimer": (
            "Preliminary match derived strictly from unverified starter CSV "
            "`known_route_numbers`. Coordinates (lat/lon) are missing and not invented."
        ),
    }


def calculate_occupancy(passenger_count: int, capacity: int) -> float:
    """Return occupancy percentage rounded to 1 decimal place (0.0 to 100.0)."""
    if capacity <= 0:
        return 0.0
    pct = (passenger_count / capacity) * 100.0
    pct = max(0.0, min(100.0, pct))
    return round(pct, 1)


def classify_crowd(occupancy_pct: float) -> dict[str, str]:
    """Classify occupancy percentage into Low, Medium, High, or Full."""
    if occupancy_pct <= 30.0:
        return {
            "level": "Low",
            "css": "low",
            "range": "0–30%",
            "description": "Plenty of seats available",
        }
    if occupancy_pct <= 60.0:
        return {
            "level": "Medium",
            "css": "medium",
            "range": "31–60%",
            "description": "Moderate seating available",
        }
    if occupancy_pct <= 85.0:
        return {
            "level": "High",
            "css": "high",
            "range": "61–85%",
            "description": "Crowded — mostly standing room",
        }
    return {
        "level": "Full",
        "css": "full",
        "range": "86–100%",
        "description": "Bus is full — consider alternatives",
    }


def enrich_bus(bus: dict[str, Any]) -> dict[str, Any]:
    """Attach occupancy percentage, crowd classification, and seat metrics to a bus dict."""
    occ = calculate_occupancy(int(bus["passenger_count"]), int(bus["capacity"]))
    crowd = classify_crowd(occ)
    available_seats = max(0, int(bus["capacity"]) - int(bus["passenger_count"]))

    enriched = dict(bus)
    enriched.update(
        {
            "occupancy_pct": occ,
            "crowd_level": crowd["level"],
            "crowd_css": crowd["css"],
            "crowd_range": crowd["range"],
            "crowd_description": crowd["description"],
            "available_seats": available_seats,
            "is_full": crowd["level"] == "Full",
        }
    )
    return enriched


def compute_fleet_summary(buses: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate KPI counts and overall occupancy stats across all buses."""
    total_buses = len(buses)
    counts = {"Low": 0, "Medium": 0, "High": 0, "Full": 0}
    total_passengers = 0
    total_capacity = 0

    for bus in buses:
        level = bus["crowd_level"]
        counts[level] = counts.get(level, 0) + 1
        total_passengers += int(bus["passenger_count"])
        total_capacity += int(bus["capacity"])

    avg_occupancy = (
        round((total_passengers / total_capacity) * 100.0, 1)
        if total_capacity > 0
        else 0.0
    )

    return {
        "total_buses": total_buses,
        "low_count": counts["Low"],
        "medium_count": counts["Medium"],
        "high_count": counts["High"],
        "full_count": counts["Full"],
        "total_passengers": total_passengers,
        "total_capacity": total_capacity,
        "average_occupancy_pct": avg_occupancy,
        "average_crowd_level": classify_crowd(avg_occupancy)["level"],
        "is_simulated": True,
    }


def _normalize_stop_key(value: str | None) -> str:
    """Normalize stop name for case-insensitive, whitespace-tolerant matching."""
    if value is None:
        return ""
    return " ".join(str(value).split()).lower()


def _find_stop_entry(stops: list[dict[str, Any]], stop_name_lower: str) -> dict[str, Any] | None:
    """Return stop entry matching normalized stop name, or None."""
    target = _normalize_stop_key(stop_name_lower)
    for s in stops:
        if _normalize_stop_key(s["name"]) == target:
            return s
    return None


def _segment_stops(
    stops: list[dict[str, Any]], start_order: int, end_order: int
) -> list[dict[str, Any]]:
    """Return ordered stops slice between start_order and end_order inclusive."""
    return [s for s in stops if start_order <= s["stop_order"] <= end_order]


def _make_direct_option(
    bus: dict[str, Any],
    src_entry: dict[str, Any],
    dst_entry: dict[str, Any],
    rank_label: str = "Direct Bus",
) -> dict[str, Any]:
    """Build a structured direct journey option with segment duration and stops."""
    seg_duration = max(
        1, int(dst_entry["minutes_from_origin"]) - int(src_entry["minutes_from_origin"])
    )
    seg_stops = _segment_stops(bus["stops"], src_entry["stop_order"], dst_entry["stop_order"])
    return {
        "option_type": "direct",
        "label": rank_label,
        "bus_id": bus["id"],
        "bus_number": bus["bus_number"],
        "bus_type": bus["bus_type"],
        "route_code": bus["route_code"],
        "route_name": bus["route_name"],
        "corridor": bus["corridor"],
        "origin": bus["origin"],
        "destination": bus["destination"],
        "board_at": src_entry["name"],
        "alight_at": dst_entry["name"],
        "passenger_count": bus["passenger_count"],
        "capacity": bus["capacity"],
        "available_seats": bus["available_seats"],
        "occupancy_pct": bus["occupancy_pct"],
        "crowd_level": bus["crowd_level"],
        "crowd_css": bus["crowd_css"],
        "crowd_range": bus["crowd_range"],
        "crowd_description": bus["crowd_description"],
        "is_full": bus["is_full"],
        "next_departure_mins": bus["next_departure_mins"],
        "estimated_duration_mins": seg_duration,
        "fare_inr": bus["fare_inr"],
        "stops_count": len(seg_stops),
        "segment_stops": [s["name"] for s in seg_stops],
        "legs": [
            {
                "bus_id": bus["id"],
                "bus_number": bus["bus_number"],
                "bus_type": bus["bus_type"],
                "route_name": bus["route_name"],
                "from_stop": src_entry["name"],
                "to_stop": dst_entry["name"],
                "passenger_count": bus["passenger_count"],
                "capacity": bus["capacity"],
                "occupancy_pct": bus["occupancy_pct"],
                "crowd_level": bus["crowd_level"],
                "crowd_css": bus["crowd_css"],
                "next_departure_mins": bus["next_departure_mins"],
                "duration_mins": seg_duration,
                "stops": [s["name"] for s in seg_stops],
            }
        ],
        "transfer_stop": None,
        "transfer_wait_mins": 0,
        "total_duration_mins": seg_duration,
        "worst_occupancy_pct": bus["occupancy_pct"],
        "is_simulated": True,
    }


def _find_transfer_alternatives(
    buses: list[dict[str, Any]],
    source_lower: str,
    dest_lower: str,
) -> tuple[list[dict[str, Any]], bool]:
    """
    Find 1-transfer connecting routes (Source -> Hub -> Destination).

    Returns (suitable_non_full_transfers, saw_any_full_transfer).
    """
    first_legs: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = []
    second_legs: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = []

    for bus in buses:
        stops = bus["stops"]
        src_entry = _find_stop_entry(stops, source_lower)
        if src_entry is not None:
            for hub_entry in stops:
                if hub_entry["stop_order"] > src_entry["stop_order"]:
                    hub_lower = hub_entry["name"].strip().lower()
                    if hub_lower != dest_lower:
                        first_legs.append((bus, src_entry, hub_entry))

        dst_entry = _find_stop_entry(stops, dest_lower)
        if dst_entry is not None:
            for hub_entry in stops:
                if hub_entry["stop_order"] < dst_entry["stop_order"]:
                    hub_lower = hub_entry["name"].strip().lower()
                    if hub_lower != source_lower:
                        second_legs.append((bus, hub_entry, dst_entry))

    best_by_pair: dict[tuple[str, str], dict[str, Any]] = {}
    saw_full_transfer = False

    for b1, s1, h1 in first_legs:
        hub_name_lower = h1["name"].strip().lower()
        for b2, h2, d2 in second_legs:
            if b1["bus_number"] == b2["bus_number"]:
                continue
            if h2["name"].strip().lower() != hub_name_lower:
                continue

            if b1["is_full"] or b2["is_full"]:
                saw_full_transfer = True
                continue

            leg1_dur = max(1, int(h1["minutes_from_origin"]) - int(s1["minutes_from_origin"]))
            leg2_dur = max(1, int(d2["minutes_from_origin"]) - int(h2["minutes_from_origin"]))
            leg1_arr = int(b1["next_departure_mins"]) + leg1_dur
            gap = int(b2["next_departure_mins"]) - leg1_arr

            if 4 <= gap <= 25:
                wait_mins = gap
                wait_note = f"{gap} min scheduled transfer"
            else:
                wait_mins = TRANSFER_BUFFER_MINS
                wait_note = f"~{TRANSFER_BUFFER_MINS} min est. transfer wait"

            total_dur = leg1_dur + wait_mins + leg2_dur
            worst_occ = max(b1["occupancy_pct"], b2["occupancy_pct"])
            avg_occ = round((b1["occupancy_pct"] + b2["occupancy_pct"]) / 2.0, 1)
            worst_crowd = classify_crowd(worst_occ)

            seg1_stops = [s["name"] for s in _segment_stops(b1["stops"], s1["stop_order"], h1["stop_order"])]
            seg2_stops = [s["name"] for s in _segment_stops(b2["stops"], h2["stop_order"], d2["stop_order"])]

            option = {
                "option_type": "transfer",
                "label": f"1-Transfer via {h1['name']}",
                "bus_number": f"{b1['bus_number']} → {b2['bus_number']}",
                "route_name": f"{s1['name']} → {h1['name']} → {d2['name']}",
                "board_at": s1["name"],
                "alight_at": d2["name"],
                "transfer_stop": h1["name"],
                "transfer_wait_mins": wait_mins,
                "transfer_note": wait_note,
                "next_departure_mins": b1["next_departure_mins"],
                "estimated_duration_mins": total_dur,
                "total_duration_mins": total_dur,
                "occupancy_pct": worst_occ,
                "average_leg_occupancy_pct": avg_occ,
                "worst_occupancy_pct": worst_occ,
                "crowd_level": worst_crowd["level"],
                "crowd_css": worst_crowd["css"],
                "crowd_range": worst_crowd["range"],
                "crowd_description": worst_crowd["description"],
                "passenger_count": b1["passenger_count"] + b2["passenger_count"],
                "capacity": b1["capacity"] + b2["capacity"],
                "is_full": False,
                "fare_inr": int(b1["fare_inr"]) + int(b2["fare_inr"]),
                "stops_count": len(seg1_stops) + len(seg2_stops) - 1,
                "legs": [
                    {
                        "bus_id": b1["id"],
                        "bus_number": b1["bus_number"],
                        "bus_type": b1["bus_type"],
                        "route_name": b1["route_name"],
                        "from_stop": s1["name"],
                        "to_stop": h1["name"],
                        "passenger_count": b1["passenger_count"],
                        "capacity": b1["capacity"],
                        "occupancy_pct": b1["occupancy_pct"],
                        "crowd_level": b1["crowd_level"],
                        "crowd_css": b1["crowd_css"],
                        "next_departure_mins": b1["next_departure_mins"],
                        "duration_mins": leg1_dur,
                        "stops": seg1_stops,
                    },
                    {
                        "bus_id": b2["id"],
                        "bus_number": b2["bus_number"],
                        "bus_type": b2["bus_type"],
                        "route_name": b2["route_name"],
                        "from_stop": h2["name"],
                        "to_stop": d2["name"],
                        "passenger_count": b2["passenger_count"],
                        "capacity": b2["capacity"],
                        "occupancy_pct": b2["occupancy_pct"],
                        "crowd_level": b2["crowd_level"],
                        "crowd_css": b2["crowd_css"],
                        "next_departure_mins": b2["next_departure_mins"],
                        "duration_mins": leg2_dur,
                        "stops": seg2_stops,
                    },
                ],
                "is_simulated": True,
            }

            pair_key = (b1["bus_number"], b2["bus_number"])
            existing = best_by_pair.get(pair_key)
            if existing is None or total_dur < existing["total_duration_mins"]:
                best_by_pair[pair_key] = option

    sorted_transfers = sorted(
        best_by_pair.values(),
        key=lambda o: (
            o["worst_occupancy_pct"],
            o["average_leg_occupancy_pct"],
            o["total_duration_mins"],
            o["next_departure_mins"],
        ),
    )
    return sorted_transfers[:5], saw_full_transfer


def recommend_routes(
    enriched_buses: list[dict[str, Any]], source: str, destination: str
) -> dict[str, Any]:
    """
    Find direct buses between source and destination and apply the crowd-aware
    alternative route recommendation algorithm.

    Rule:
      - Direct buses are sorted by next departure time.
      - If the next two direct buses are both Full (86–100%) — or if there is only
        one direct bus and it is Full, or if no direct bus exists — search for
        non-Full later direct buses and 1-transfer connecting routes.
      - Recommend the least crowded suitable bus / alternative route.
      - Show a clear message if no suitable alternative exists.
    """
    src_clean = " ".join((source or "").split())
    dst_clean = " ".join((destination or "").split())
    src_lower = src_clean.lower()
    dst_lower = dst_clean.lower()

    # Collect matching direct buses
    direct_matches: list[dict[str, Any]] = []
    for bus in enriched_buses:
        stops = bus["stops"]
        s_entry = _find_stop_entry(stops, src_lower)
        d_entry = _find_stop_entry(stops, dst_lower)
        if s_entry is not None and d_entry is not None and s_entry["stop_order"] < d_entry["stop_order"]:
            direct_matches.append(_make_direct_option(bus, s_entry, d_entry))

    # Sort direct buses by upcoming departure order (next arriving first)
    direct_matches.sort(
        key=lambda b: (b["next_departure_mins"], b["occupancy_pct"], b["estimated_duration_mins"])
    )

    # Canonical display names from matched stops if available
    if direct_matches:
        src_display = direct_matches[0]["board_at"]
        dst_display = direct_matches[0]["alight_at"]
    else:
        src_display = src_clean
        dst_display = dst_clean
        for bus in enriched_buses:
            se = _find_stop_entry(bus["stops"], src_lower)
            de = _find_stop_entry(bus["stops"], dst_lower)
            if se:
                src_display = se["name"]
            if de:
                dst_display = de["name"]

    next_two = direct_matches[:2]
    next_two_full = len(next_two) >= 2 and all(b["is_full"] for b in next_two)
    only_direct_full = len(direct_matches) == 1 and direct_matches[0]["is_full"]
    no_direct = len(direct_matches) == 0

    alternative_triggered = next_two_full or only_direct_full or no_direct

    # Always label the next two direct buses clearly
    for idx, b in enumerate(direct_matches):
        if idx < 2:
            b["is_next_two"] = True
            b["label"] = f"Next Direct #{idx + 1}"
        else:
            b["is_next_two"] = False
            b["label"] = f"Later Direct #{idx + 1}"

    later_direct_alternatives: list[dict[str, Any]] = []
    transfer_alternatives: list[dict[str, Any]] = []
    saw_full_transfer = False

    if alternative_triggered:
        for b in direct_matches[2:]:
            if not b["is_full"]:
                alt = dict(b)
                alt["option_type"] = "later_direct"
                alt["label"] = "Less Crowded Later Direct Bus"
                later_direct_alternatives.append(alt)

        later_direct_alternatives.sort(
            key=lambda b: (b["occupancy_pct"], b["estimated_duration_mins"], b["next_departure_mins"])
        )

        transfer_alternatives, saw_full_transfer = _find_transfer_alternatives(
            enriched_buses, src_lower, dst_lower
        )

    # Decide recommendation status & message
    recommended: dict[str, Any] | None = None
    alternative_routes: list[dict[str, Any]] = []
    trigger_reason: str | None = None

    if not alternative_triggered:
        # At least one of the next two direct buses is NOT full.
        # Recommend the least crowded suitable (non-Full) direct bus.
        suitable_direct = [b for b in direct_matches if not b["is_full"]]
        recommended = min(
            suitable_direct,
            key=lambda b: (b["occupancy_pct"], b["estimated_duration_mins"], b["next_departure_mins"]),
        )
        status = "direct_recommended"
        full_in_next_two = [b["bus_number"] for b in next_two if b["is_full"]]
        if full_in_next_two:
            message = (
                f"Bus {', '.join(full_in_next_two)} is currently Full, so Bus "
                f"{recommended['bus_number']} ({recommended['occupancy_pct']}% – "
                f"{recommended['crowd_level']}) is recommended as the least crowded direct bus."
            )
        else:
            message = (
                f"Direct buses are available. Bus {recommended['bus_number']} "
                f"({recommended['occupancy_pct']}% – {recommended['crowd_level']}) is the "
                f"least crowded suitable option."
            )
    else:
        if next_two_full:
            full_names = f"{next_two[0]['bus_number']}, {next_two[1]['bus_number']}"
            trigger_reason = (
                f"The next two direct buses ({full_names}) are Full (86–100% occupancy). "
                f"Alternative route search was triggered automatically."
            )
        elif only_direct_full:
            trigger_reason = (
                f"The only direct bus ({direct_matches[0]['bus_number']}) is Full "
                f"(86–100% occupancy). Alternative route search was triggered automatically."
            )
        else:
            trigger_reason = (
                f"No direct bus connects {src_display} to {dst_display}. "
                f"Searching connecting (1-transfer) routes."
            )

        alternative_routes = later_direct_alternatives + transfer_alternatives
        alternative_routes.sort(
            key=lambda o: (
                o["worst_occupancy_pct"],
                0 if o["option_type"] == "later_direct" else 1,
                o["total_duration_mins"],
                o["next_departure_mins"],
            )
        )

        if alternative_routes:
            recommended = alternative_routes[0]
            status = "alternative_recommended"
            if recommended["option_type"] == "later_direct":
                message = (
                    f"Recommended alternative: later direct Bus {recommended['bus_number']} "
                    f"({recommended['occupancy_pct']}% – {recommended['crowd_level']}, "
                    f"est. {recommended['estimated_duration_mins']} mins, departs in "
                    f"{recommended['next_departure_mins']} mins)."
                )
            else:
                message = (
                    f"Recommended alternative: 1-transfer route {recommended['bus_number']} "
                    f"via {recommended['transfer_stop']} (worst leg "
                    f"{recommended['occupancy_pct']}% – {recommended['crowd_level']}, "
                    f"est. {recommended['total_duration_mins']} mins total)."
                )
        else:
            status = "no_suitable_alternative"
            if next_two_full or only_direct_full:
                if saw_full_transfer:
                    message = (
                        f"No suitable alternative bus is currently available between "
                        f"{src_display} and {dst_display}. All direct and connecting buses "
                        f"are currently Full (86–100%)."
                    )
                else:
                    message = (
                        f"No suitable alternative route exists between {src_display} and "
                        f"{dst_display}. The upcoming direct buses are Full and no non-Full "
                        f"connecting route is available."
                    )
            else:
                if saw_full_transfer:
                    message = (
                        f"No suitable alternative exists between {src_display} and "
                        f"{dst_display}. Connecting buses exist, but all are currently Full."
                    )
                else:
                    message = (
                        f"No direct or connecting bus route found from {src_display} to "
                        f"{dst_display} in the sample Coimbatore network."
                    )

    return {
        "source": src_display,
        "destination": dst_display,
        "status": status,
        "alternative_triggered": alternative_triggered,
        "trigger_reason": trigger_reason,
        "message": message,
        "recommended": recommended,
        "direct_buses": direct_matches,
        "alternative_routes": alternative_routes,
        "next_two_direct_full": next_two_full,
        "is_simulated": True,
    }
