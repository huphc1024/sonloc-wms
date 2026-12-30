"""Calculate a road preview for an explicitly ordered list of coordinates."""
import json
import math
import os
from typing import Annotated
from urllib.parse import urlsplit

import requests
from flask import jsonify, request
from pydantic import BaseModel, ConfigDict, Field, ValidationError


Latitude = Annotated[float, Field(strict=True, ge=-85, le=85, allow_inf_nan=False)]
Longitude = Annotated[float, Field(strict=True, ge=-180, le=180, allow_inf_nan=False)]
MAX_RESPONSE_BYTES = 512 * 1024


class RouteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    points: list[tuple[Latitude, Longitude]] = Field(min_length=2, max_length=25)
    optimize: bool = Field(default=False, strict=True)


def routing_provider():
    return os.getenv("WMS_ROUTING_PROVIDER", "google").strip().lower()


def _routing_json(response):
    if response.status_code != 200:
        raise ValueError("Routing request failed")
    payload = bytearray()
    for chunk in response.iter_content(chunk_size=16384):
        if len(payload) + len(chunk) > MAX_RESPONSE_BYTES:
            raise ValueError("Routing response too large")
        payload.extend(chunk)
    return json.loads(payload)


def _google_routes(key, method, body, fields):
    with requests.post(
        f"https://routes.googleapis.com/{method}",
        json={"travelMode": "DRIVE", "routingPreference": "TRAFFIC_UNAWARE", **body},
        headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": fields},
        timeout=(3, 12), allow_redirects=False, stream=True,
    ) as response:
        return _routing_json(response)


def _osrm(base, service, points, params):
    parsed = urlsplit(base)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None or parsed.query or parsed.fragment:
        raise ValueError("Invalid OSRM endpoint")
    coords = ";".join(f"{lng:.6f},{lat:.6f}" for lat, lng in points)
    with requests.get(
        f"{base.rstrip('/')}/{service}/v1/driving/{coords}", params=params,
        headers={"User-Agent": "TP-Flow-WMS/1.0"},
        timeout=(3, 12), allow_redirects=False, stream=True,
    ) as response:
        data = _routing_json(response)
    if data["code"] != "Ok":
        raise ValueError("No road route")
    return data


def _waypoint(point):
    latitude, longitude = point
    return {"location": {"latLng": {"latitude": latitude, "longitude": longitude}}}


def _seconds(duration):
    if not isinstance(duration, str) or not duration.endswith("s"):
        raise ValueError("Invalid driving duration")
    return float(duration[:-1])


def _google_matrix(key, points):
    waypoints = [{"waypoint": _waypoint(point)} for point in points]
    elements = _google_routes(key, "distanceMatrix/v2:computeRouteMatrix",
                              {"origins": waypoints, "destinations": waypoints},
                              "originIndex,destinationIndex,status,condition,duration")
    count = len(points)
    if not isinstance(elements, list) or len(elements) != count * count:
        raise ValueError("Invalid routing matrix")
    matrix = [[None] * count for _ in points]
    seen = set()
    for element in elements:
        origin, destination = element.get("originIndex", 0), element.get("destinationIndex", 0)
        if not (0 <= origin < count and 0 <= destination < count) or (origin, destination) in seen:
            raise ValueError("Invalid routing matrix index")
        seen.add((origin, destination))
        if not element.get("status", {}).get("code") and element.get("condition") == "ROUTE_EXISTS":
            matrix[origin][destination] = _seconds(element["duration"])
    return matrix


def _suggest_order(matrix, count):
    if len(matrix) != count or any(len(row) != count for row in matrix):
        raise ValueError("Invalid routing matrix")
    if any(value is not None and (not math.isfinite(value) or value < 0)
           for row in matrix for value in row):
        raise ValueError("Invalid driving duration")

    def duration(order):
        return sum(matrix[a][b] if matrix[a][b] is not None else math.inf
                   for a, b in zip(order, order[1:]))

    original = list(range(count))
    remaining = set(original[1:])
    nearest = [0]
    while remaining:
        current = nearest[-1]
        stop = min(remaining, key=lambda index: (duration((current, index)), index))
        nearest.append(stop)
        remaining.remove(stop)
    best = min((original, nearest), key=duration)
    # Keep the depot fixed. Compare full directed costs because one-way streets
    # can change the cost of each leg within a reversed section.
    for _ in range(count):
        candidate = min(
            (best[:i] + best[i:j][::-1] + best[j:]
             for i in range(1, count - 1) for j in range(i + 2, count + 1)),
            key=duration, default=best,
        )
        if duration(candidate) >= duration(best):
            break
        best = candidate
    if not math.isfinite(duration(best)):
        raise ValueError("No connected route found")
    return best


def _road_preview(key, points):
    data = _google_routes(key, "directions/v2:computeRoutes", {
        "origin": _waypoint(points[0]), "destination": _waypoint(points[-1]),
        "intermediates": [_waypoint(point) for point in points[1:-1]],
        "polylineEncoding": "GEO_JSON_LINESTRING", "polylineQuality": "HIGH_QUALITY",
    }, "routes.distanceMeters,routes.duration,routes.polyline.geoJsonLinestring")
    route = data["routes"][0]
    return _serialize_road(route["polyline"]["geoJsonLinestring"], route.get("distanceMeters", 0), _seconds(route["duration"]))


def _serialize_road(geometry, distance, duration):
    if geometry["type"] != "LineString" or not 2 <= len(geometry["coordinates"]) <= 24000:
        raise ValueError("Invalid route geometry")
    coordinates = []
    for longitude, latitude in geometry["coordinates"]:
        if not (-85 <= latitude <= 85 and -180 <= longitude <= 180):
            raise ValueError("Invalid route point")
        coordinates.append([latitude, longitude])
    if not all(math.isfinite(value) and value >= 0 for value in (distance, duration)):
        raise ValueError("Invalid route metrics")
    return {"line": coordinates, "distance_m": distance, "duration_s": duration}


def route_preview_response():
    headers = {"Cache-Control": "no-store"}
    try:
        data = RouteInput.model_validate(request.get_json(silent=True))
    except ValidationError:
        return jsonify(error="validation_error"), 400, headers
    provider = routing_provider()
    if provider not in ("osrm", "google"):
        return jsonify(error="route_not_configured"), 503, headers
    setting = "WMS_ROUTE_OSRM_URL" if provider == "osrm" else "WMS_GOOGLE_ROUTES_KEY"
    credential = os.getenv(setting, "").strip()
    if not credential:
        return jsonify(error="route_not_configured"), 503, headers
    try:
        if data.optimize:
            matrix = (_osrm(credential, "table", data.points, {"annotations": "duration"})["durations"]
                      if provider == "osrm" else _google_matrix(credential, data.points))
            route = {"stop_order": _suggest_order(matrix, len(data.points))}
        elif provider == "osrm":
            result = _osrm(credential, "route", data.points, {
                "overview": "full", "geometries": "geojson", "steps": "false", "skip_waypoints": "true",
            })["routes"][0]
            route = _serialize_road(result["geometry"], result["distance"], result["duration"])
        else:
            route = _road_preview(credential, data.points)
    except (requests.RequestException, ValueError, TypeError, KeyError, IndexError, OverflowError, AttributeError):
        return jsonify(error="route_unavailable"), 502, headers
    return jsonify(route), 200, headers
