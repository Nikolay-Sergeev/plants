from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from app.auth import current_user
from app.database import FEATURES, db, get_setting, set_setting
from app.services.care import winter_months

router = APIRouter()
SETTINGS_DEFAULTS = {
    "app_name": "Your Plants",
    "weather_name": "",
    "weather_lat": "",
    "weather_lon": "",
    "units": "imperial",
    "winter_months": "11,12,1,2",
    "winter_multiplier": "1",
    "feature_growth_timeline": "1",
    "feature_quick_links": "1",
    "feature_care_suggestions": "1",
    "feature_token_login": "1",
    "feature_plant_info": "1",
}


def read_settings(c) -> dict[str, Any]:
    out = {k: get_setting(c, k, v) for k, v in SETTINGS_DEFAULTS.items()}
    out["winter_multiplier"] = float(out["winter_multiplier"] or 1)
    out["winter_months"] = sorted(winter_months(c))
    for name in FEATURES:
        out[f"feature_{name}"] = out[f"feature_{name}"] == "1"
    return out


class SettingsIn(BaseModel):
    app_name: str | None = Field(default=None, max_length=60)
    weather_name: str | None = Field(default=None, max_length=120)
    weather_lat: float | None = Field(default=None, ge=-90, le=90)
    weather_lon: float | None = Field(default=None, ge=-180, le=180)
    clear_weather: bool = False
    units: Literal["imperial", "metric"] | None = None
    winter_months: list[int] | None = None
    winter_multiplier: float | None = Field(default=None, ge=0.25, le=4)
    feature_growth_timeline: bool | None = None
    feature_quick_links: bool | None = None
    feature_care_suggestions: bool | None = None
    feature_token_login: bool | None = None
    feature_plant_info: bool | None = None

    @field_validator("winter_months")
    @classmethod
    def _months(cls, v):
        if v is None:
            return v
        if any(m < 1 or m > 12 for m in v):
            raise ValueError("Months are 1-12")
        return sorted(set(v))


@router.get("/api/settings")
def get_settings(request: Request):
    current_user(request)
    with db() as c:
        return read_settings(c)


def update_weather(c, body: SettingsIn):
    if body.clear_weather:
        for k in ("weather_name", "weather_lat", "weather_lon"):
            set_setting(c, k, "")
    elif body.weather_lat is not None and body.weather_lon is not None:
        set_setting(c, "weather_lat", f"{body.weather_lat:.4f}")
        set_setting(c, "weather_lon", f"{body.weather_lon:.4f}")
        set_setting(c, "weather_name", (body.weather_name or "").strip())


@router.put("/api/settings")
def update_settings(body: SettingsIn, request: Request):
    current_user(request, True)
    with db() as c:
        if body.app_name is not None:
            if not body.app_name.strip():
                raise HTTPException(400, "Name is required")
            set_setting(c, "app_name", body.app_name.strip())
        update_weather(c, body)
        if body.units:
            set_setting(c, "units", body.units)
        if body.winter_months is not None:
            set_setting(c, "winter_months", ",".join(str(m) for m in body.winter_months))
        if body.winter_multiplier is not None:
            set_setting(c, "winter_multiplier", f"{body.winter_multiplier:g}")
        for name in FEATURES:
            value = getattr(body, f"feature_{name}")
            if value is not None:
                set_setting(c, f"feature_{name}", "1" if value else "0")
        return read_settings(c)
