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


def _road_preview(base, points):
    parsed = urlsplit(base)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None or parsed.query or parsed.fragment:
        raise ValueError("Invalid routing endpoint configuration")
    positions = ";".join(f"{longitude:.6f},{latitude:.6f}" for latitude, longitude in points)
    with requests.get(
        f"{base.rstrip('/')}/route/v1/driving/{positions}",
        params={"overview": "full", "geometries": "geojson", "steps": "false", "skip_waypoints": "true"},
        headers={"User-Agent": "TP-Flow-WMS/1.0"},
        timeout=(2, 4), allow_redirects=False, stream=True,
    ) as response:
        if response.status_code != 200:
            raise ValueError("Routing request failed")
        payload = bytearray()
        for chunk in response.iter_content(chunk_size=16384):
            if len(payload) + len(chunk) > MAX_RESPONSE_BYTES:
                raise ValueError("Routing response too large")
            payload.extend(chunk)
    data = json.loads(payload)
    if data["code"] != "Ok":
        raise ValueError("No road route")
    route = data["routes"][0]
    geometry = route["geometry"]
    if geometry["type"] != "LineString" or not 2 <= len(geometry["coordinates"]) <= 24000:
        raise ValueError("Invalid route geometry")
    coordinates = []
    for longitude, latitude in geometry["coordinates"]:
        if not (-85 <= latitude <= 85 and -180 <= longitude <= 180):
            raise ValueError("Invalid route point")
        coordinates.append([latitude, longitude])
    distance, duration = route["distance"], route["duration"]
    if not all(math.isfinite(value) and value >= 0 for value in (distance, duration)):
        raise ValueError("Invalid route metrics")
    return {"line": coordinates, "distance_m": distance, "duration_s": duration}


def route_preview_response():
    headers = {"Cache-Control": "no-store"}
    try:
        data = RouteInput.model_validate(request.get_json(silent=True))
    except ValidationError:
        return jsonify(error="validation_error"), 400, headers
    base = os.getenv("WMS_ROUTE_OSRM_URL", "").strip()
    if not base:
        return jsonify(error="route_not_configured"), 503, headers
    try:
        route = _road_preview(base, data.points)
    except (requests.RequestException, ValueError, TypeError, KeyError, IndexError, OverflowError):
        return jsonify(error="route_unavailable"), 502, headers
    return jsonify(route), 200, headers
