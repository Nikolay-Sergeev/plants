from __future__ import annotations

import os
import time
import urllib.parse
import urllib.request

from fastapi import APIRouter, HTTPException, Request

from app.auth import current_user
from app.config import WEATHER_TTL_SECONDS
from app.database import db, get_setting, now_iso
from app.services.weather import _weather_cache, _weather_lock, fetch_weather, http_json

router = APIRouter()


@router.get("/api/weather")
def weather(request: Request, refresh: bool = False):
    current_user(request)
    with db() as c:
        name = get_setting(c, "weather_name")
        lat = get_setting(c, "weather_lat")
        lon = get_setting(c, "weather_lon")
        imperial = get_setting(c, "units", "imperial") != "metric"
    if not lat or not lon:
        return {"configured": False}
    key = f"{lat},{lon},{imperial}"
    with _weather_lock:
        cached = _weather_cache.get(key)
        if cached and not refresh and time.time() - cached["at"] < WEATHER_TTL_SECONDS:
            return {**cached["data"], "cached": True}
    if os.getenv("PLANTS_WEATHER_OFFLINE", "false").lower() == "true":
        return {"configured": True, "location": name, "error": "Weather is turned off (offline mode)."}
    try:
        data = fetch_weather(float(lat), float(lon), imperial)
    except Exception as exc:  # network, parse, or upstream error
        if cached:
            return {**cached["data"], "cached": True, "stale": True}
        return {"configured": True, "location": name, "error": f"Weather unavailable right now ({type(exc).__name__})."}
    data = {"configured": True, "location": name, "fetched_at": now_iso(), **data}
    with _weather_lock:
        _weather_cache.clear()
        _weather_cache[key] = {"at": time.time(), "data": data}
    return data


@router.get("/api/weather/search")
def weather_search(q: str, request: Request):
    current_user(request, True)
    q = q.strip()[:80]
    if len(q) < 2:
        return []
    try:
        data = http_json(
            "https://geocoding-api.open-meteo.com/v1/search?"
            + urllib.parse.urlencode({"name": q, "count": 6, "language": "en", "format": "json"})
        )
    except Exception:
        raise HTTPException(502, "Location search is unavailable right now")
    out = []
    for r in data.get("results", []) or []:
        label = ", ".join(x for x in (r.get("name"), r.get("admin1"), r.get("country_code")) if x)
        out.append({"label": label, "latitude": r.get("latitude"), "longitude": r.get("longitude")})
    return out
