"""
Cycle-chain route optimizer for TripLoop.

1. Uses OpenRouteService Matrix API when ORS_API_KEY is set in .env (real road times/distances).
2. Falls back cleanly to Haversine distance * road factor so the app works offline/with no API key.
3. Solves the exact shortest round-trip cycle chain (TSP) starting & ending at index 0 (the hotel)
   using Google OR-Tools, with a pure-Python Nearest Neighbor + 2-opt fallback.
4. Splits Google Maps navigation links cleanly to respect Google's 9-stop limit.
"""
import math
from urllib.parse import quote

import requests
from django.conf import settings

try:
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2

    HAS_ORTOOLS = True
except ImportError:  # pragma: no cover
    HAS_ORTOOLS = False


def haversine_km(lat1, lng1, lat2, lng2):
    """Straight-line distance between two GPS coordinates in kilometers."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def build_haversine_matrix(points, travel_mode="bike"):
    """
    Estimate road distance (km) and duration (minutes) between every pair of points.
    Road factor ~1.32 accounts for Indian coastal/highway curves vs straight line.
    Average speed ~30 km/h for scooter/bike, ~34 km/h for car in tourist traffic.
    """
    road_factor = 1.32
    speed_kmh = 30.0 if travel_mode == "bike" else 34.0
    n = len(points)
    dist_km = [[0.0] * n for _ in range(n)]
    dur_min = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            km = haversine_km(points[i]["lat"], points[i]["lng"], points[j]["lat"], points[j]["lng"]) * road_factor
            dist_km[i][j] = round(km, 2)
            dur_min[i][j] = round((km / speed_kmh) * 60.0, 1)
    return dist_km, dur_min, "estimated-road"


def build_ors_matrix(points, travel_mode="bike"):
    """Fetch real road distance & duration matrix from OpenRouteService (free Standard plan)."""
    api_key = getattr(settings, "ORS_API_KEY", "").strip()
    if not api_key:
        return None

    # Note: ORS uses [longitude, latitude] order
    profile = "driving-car"
    locations = [[p["lng"], p["lat"]] for p in points]
    try:
        resp = requests.post(
            f"https://api.openrouteservice.org/v2/matrix/{profile}",
            headers={"Authorization": api_key, "Content-Type": "application/json"},
            json={"locations": locations, "metrics": ["distance", "duration"]},
            timeout=10,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        raw_dist = data.get("distances")
        raw_dur = data.get("durations")
        if not raw_dist or not raw_dur:
            return None

        # Slight adjustment for two-wheeler traffic filtering vs car speed
        bike_factor = 0.92 if travel_mode == "bike" else 1.0
        n = len(points)
        dist_km = [[0.0] * n for _ in range(n)]
        dur_min = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(n):
                if i == j or raw_dist[i][j] is None or raw_dur[i][j] is None:
                    continue
                dist_km[i][j] = round(raw_dist[i][j] / 1000.0, 2)
                dur_min[i][j] = round((raw_dur[i][j] / 60.0) * bike_factor, 1)
        return dist_km, dur_min, "openrouteservice"
    except requests.RequestException:
        return None


def get_matrix(points, travel_mode="bike"):
    """Try live OpenRouteService first; fall back seamlessly to Haversine road estimate."""
    ors = build_ors_matrix(points, travel_mode=travel_mode)
    if ors is not None:
        return ors
    return build_haversine_matrix(points, travel_mode=travel_mode)


def _route_cost(order, matrix):
    """Total cycle cost for order starting and ending at index 0."""
    total = 0.0
    for i in range(len(order) - 1):
        total += matrix[order[i]][order[i + 1]]
    total += matrix[order[-1]][order[0]]
    return total


def _solve_tsp_2opt(cost_matrix):
    """Pure-Python fallback: Nearest Neighbor + 2-opt local improvement."""
    n = len(cost_matrix)
    if n <= 2:
        return list(range(n))

    unvisited = set(range(1, n))
    route = [0]
    while unvisited:
        last = route[-1]
        nxt = min(unvisited, key=lambda idx: cost_matrix[last][idx])
        route.append(nxt)
        unvisited.remove(nxt)

    # 2-opt swap pass
    improved = True
    while improved:
        improved = False
        for i in range(1, n - 1):
            for j in range(i + 1, n):
                candidate = route[:i] + route[i : j + 1][::-1] + route[j + 1 :]
                if _route_cost(candidate, cost_matrix) + 1e-6 < _route_cost(route, cost_matrix):
                    route = candidate
                    improved = True
    return route


def _solve_tsp_ortools(cost_matrix):
    """Exact/near-exact TSP cycle solver using Google OR-Tools (Apache 2.0)."""
    n = len(cost_matrix)
    if n <= 2:
        return list(range(n))

    # OR-Tools expects integer costs (tenths of a minute keeps great precision)
    int_matrix = [[int(round(val * 10)) for val in row] for row in cost_matrix]

    manager = pywrapcp.RoutingIndexManager(n, 1, 0)
    routing = pywrapcp.RoutingModel(manager)

    def distance_callback(from_index, to_index):
        from_node = manager.IndexToNode(from_index)
        to_node = manager.IndexToNode(to_index)
        return int_matrix[from_node][to_node]

    transit_cb = routing.RegisterTransitCallback(distance_callback)
    routing.SetArcCostEvaluatorOfAllVehicles(transit_cb)

    search_params = pywrapcp.DefaultRoutingSearchParameters()
    search_params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    search_params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    search_params.time_limit.FromMilliseconds(500)

    solution = routing.SolveWithParameters(search_params)
    if not solution:
        return _solve_tsp_2opt(cost_matrix)

    order = []
    index = routing.Start(0)
    while not routing.IsEnd(index):
        order.append(manager.IndexToNode(index))
        index = solution.Value(routing.NextVar(index))
    return order


def optimize_cycle(hotel, stops, travel_mode="bike"):
    """
    Compute the optimal round-trip cycle chain: Hotel -> Stop ... -> Hotel.

    hotel: {"name": str, "lat": float, "lng": float}
    stops: [{"name": str, "lat": float, "lng": float}, ...]
    """
    points = [hotel] + list(stops)
    dist_km, dur_min, matrix_source = get_matrix(points, travel_mode=travel_mode)

    original_order = list(range(len(points)))
    orig_km = round(_route_cost(original_order, dist_km), 1)
    orig_min = int(round(_route_cost(original_order, dur_min)))

    if HAS_ORTOOLS:
        best_order = _solve_tsp_ortools(dur_min)
        solver_name = f"{matrix_source} + ortools"
    else:
        best_order = _solve_tsp_2opt(dur_min)
        solver_name = f"{matrix_source} + 2opt"

    total_km = round(_route_cost(best_order, dist_km), 1)
    total_min = int(round(_route_cost(best_order, dur_min)))

    # Ensure we never return something worse than the original order
    if total_min > orig_min or (total_min == orig_min and total_km > orig_km):
        best_order = original_order
        total_km = orig_km
        total_min = orig_min

    ordered_stops = []
    prev_idx = 0
    for pos, node_idx in enumerate(best_order[1:], start=1):
        stop_data = points[node_idx]
        ordered_stops.append(
            {
                "name": stop_data["name"],
                "lat": stop_data["lat"],
                "lng": stop_data["lng"],
                "original_order": node_idx,
                "optimized_order": pos,
                "leg_km_from_prev": round(dist_km[prev_idx][node_idx], 1),
                "leg_minutes_from_prev": int(round(dur_min[prev_idx][node_idx])),
            }
        )
        prev_idx = node_idx

    return_leg_km = round(dist_km[prev_idx][0], 1) if best_order[1:] else 0.0
    return_leg_min = int(round(dur_min[prev_idx][0])) if best_order[1:] else 0

    # Check if any stop is very far (>35 km) from the hotel to warn about mixed regions (e.g. North + South Goa)
    far_stops = [
        s["name"]
        for s in stops
        if haversine_km(hotel["lat"], hotel["lng"], s["lat"], s["lng"]) * 1.32 > 35.0
    ]

    warnings = []
    if far_stops:
        warnings.append(
            f"{', '.join(far_stops[:2])}{'...' if len(far_stops) > 2 else ''} is over 35 km from your stay. "
            "Consider splitting far zones into a separate day trip."
        )

    mileage = 45.0 if travel_mode == "bike" else 15.0
    fuel_inr = round((total_km / mileage) * 102.0)

    gmaps_links = build_google_maps_links(hotel, ordered_stops, travel_mode=travel_mode)

    return {
        "hotel": hotel,
        "ordered_stops": ordered_stops,
        "return_leg_km": return_leg_km,
        "return_leg_minutes": return_leg_min,
        "total_km": total_km,
        "total_minutes": total_min,
        "original_km": orig_km,
        "original_minutes": orig_min,
        "km_saved": round(max(0.0, orig_km - total_km), 1),
        "minutes_saved": max(0, orig_min - total_min),
        "estimated_fuel_inr": fuel_inr,
        "solver_used": solver_name,
        "uses_live_matrix": matrix_source == "openrouteservice",
        "warnings": warnings,
        "google_maps_links": gmaps_links,
    }


def _coord_str(lat, lng):
    return f"{lat:.6f},{lng:.6f}"


def build_google_maps_links(hotel, ordered_stops, travel_mode="bike"):
    """
    Build one-tap Google Maps navigation links for the full round-trip chain.
    Google Maps supports up to 9 stops (including final destination), i.e., 8 intermediate waypoints.
    If there are more stops, we split cleanly into Part 1, Part 2, ...
    """
    if not ordered_stops:
        return []

    gmaps_mode = "two-wheeler" if travel_mode == "bike" else "driving"
    full_chain = [{"name": hotel["name"], "lat": hotel["lat"], "lng": hotel["lng"]}]
    full_chain.extend(
        [{"name": s["name"], "lat": s["lat"], "lng": s["lng"]} for s in ordered_stops]
    )
    full_chain.append({"name": hotel["name"], "lat": hotel["lat"], "lng": hotel["lng"]})

    # Each chunk has start + up to 8 waypoints + end (10 points total = 9 stops max)
    max_segment_edges = 9
    links = []
    start_i = 0
    part_num = 1
    total_edges = len(full_chain) - 1

    while start_i < total_edges:
        end_i = min(start_i + max_segment_edges, total_edges)
        segment = full_chain[start_i : end_i + 1]
        origin = _coord_str(segment[0]["lat"], segment[0]["lng"])
        dest = _coord_str(segment[-1]["lat"], segment[-1]["lng"])
        waypoints = segment[1:-1]
        url = (
            f"https://www.google.com/maps/dir/?api=1"
            f"&origin={quote(origin)}"
            f"&destination={quote(dest)}"
            f"&travelmode={gmaps_mode}"
        )
        if waypoints:
            wp_str = "|".join(_coord_str(w["lat"], w["lng"]) for w in waypoints)
            url += f"&waypoints={quote(wp_str)}"

        label = (
            "Open Full Loop in Google Maps"
            if total_edges <= max_segment_edges
            else f"Google Maps Part {part_num} ({segment[0]['name']} → {segment[-1]['name']})"
        )
        links.append({"label": label, "url": url, "part": part_num})
        start_i = end_i
        part_num += 1

    return links
