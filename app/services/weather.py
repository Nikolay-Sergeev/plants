from __future__ import annotations

import json
import threading
import urllib.parse
import urllib.request
from typing import Any

from app.schedule import iso_date

_weather_cache: dict[str, Any] = {}
_weather_lock = threading.Lock()
WMO = {
    0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Rain showers",
    81: "Rain showers", 82: "Heavy showers", 85: "Snow showers", 86: "Snow showers",
    95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm",
}


def http_json(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "plants-self-hosted/0.1"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        return json.loads(resp.read().decode())


def weather_hint(daily: list[dict[str, Any]], current: dict[str, Any], imperial: bool) -> str:
    """Plain facts that matter when checking plants. Never changes a schedule."""
    if not daily:
        return ""
    rain_days = [d for d in daily[:3] if (d["precip_probability"] or 0) >= 60]
    hot = 90 if imperial else 32
    cold = 40 if imperial else 4
    hints = []
    if rain_days:
        hints.append(f"Rain likely {rain_days[0]['label']}; outdoor pots may not need water.")
    if any((d["high"] or -999) >= hot for d in daily[:3]):
        hints.append("Hot days ahead; outdoor pots dry out faster.")
    if any((d["low"] if d["low"] is not None else 999) <= cold for d in daily[:3]):
        hints.append("Cold nights ahead; bring tender plants in.")
    if current.get("humidity") is not None and current["humidity"] < 30:
        hints.append("Dry air; ferns and tropicals may want misting.")
    return " ".join(hints)


def fetch_weather(lat: float, lon: float, imperial: bool) -> dict[str, Any]:
    params = {
        "latitude": f"{lat:.4f}",
        "longitude": f"{lon:.4f}",
        "current": "temperature_2m,relative_humidity_2m,precipitation,weather_code,wind_speed_10m,is_day",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max",
        "timezone": "auto",
        "forecast_days": "5",
    }
    if imperial:
        params.update(temperature_unit="fahrenheit", precipitation_unit="inch", wind_speed_unit="mph")
    data = http_json("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params))
    cur = data.get("current", {})
    d = data.get("daily", {})
    daily = []
    for i, day in enumerate(d.get("time", [])):
        dt = iso_date(day)
        daily.append(
            {
                "date": day,
                "label": "today" if i == 0 else ("tomorrow" if i == 1 else dt.strftime("%A")),
                "short": "Today" if i == 0 else dt.strftime("%a"),
                "summary": WMO.get(d["weather_code"][i], ""),
                "code": d["weather_code"][i],
                "high": d["temperature_2m_max"][i],
                "low": d["temperature_2m_min"][i],
                "precip": d["precipitation_sum"][i],
                "precip_probability": d["precipitation_probability_max"][i],
            }
        )
    current = {
        "temperature": cur.get("temperature_2m"),
        "humidity": cur.get("relative_humidity_2m"),
        "precipitation": cur.get("precipitation"),
        "wind": cur.get("wind_speed_10m"),
        "summary": WMO.get(cur.get("weather_code"), ""),
        "code": cur.get("weather_code"),
        "is_day": cur.get("is_day"),
    }
    week_rain = round(sum(x["precip"] or 0 for x in daily), 2)
    return {
        "current": current,
        "daily": daily,
        "rain_total": week_rain,
        "hint": weather_hint(daily, current, imperial),
        "units": {
            "temperature": "°F" if imperial else "°C",
            "precipitation": "in" if imperial else "mm",
            "wind": "mph" if imperial else "km/h",
        },
    }
