from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schedule import iso_date


def check_date(value: str | None) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    value = value.strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) or iso_date(value) is None:
        raise ValueError("Dates must be YYYY-MM-DD")
    return value


class TaskIn(BaseModel):
    kind: Literal["water", "fertilize", "mist", "repot", "rotate", "custom"] = "water"
    label: str = Field(default="", max_length=40)
    interval_days: int = Field(ge=1, le=730)
    winter_interval_days: int | None = Field(default=None, ge=1, le=730)
    last_done: str | None = None

    @field_validator("last_done")
    @classmethod
    def _date(cls, v):
        return check_date(v)


PLANT_NAME_LIMIT = 80


class PlantIn(BaseModel):
    name: str = Field(min_length=1, max_length=PLANT_NAME_LIMIT)
    species: str = Field(default="", max_length=120)
    room_id: int | None = None
    room: str | None = Field(default=None, max_length=60)
    acquired: str | None = None
    pot_size: str = Field(default="", max_length=40)
    pot_material: str = Field(default="", max_length=40)
    light: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=4000)
    info: str = Field(default="", max_length=4000)
    care_source: str = Field(default="", max_length=300)
    outdoor: bool = False
    tasks: list[TaskIn] | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        if not v.strip():
            raise ValueError("Name is required")
        return v.strip()

    @field_validator("acquired")
    @classmethod
    def _date(cls, v):
        return check_date(v)

    @field_validator("care_source")
    @classmethod
    def _url(cls, v):
        v = (v or "").strip()
        if v and not re.match(r"^https?://", v, re.I):
            raise ValueError("Care source must be a web link starting with http:// or https://")
        return v


class PlantPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=PLANT_NAME_LIMIT)
    species: str | None = Field(default=None, max_length=120)
    room_id: int | None = None
    room: str | None = Field(default=None, max_length=60)
    acquired: str | None = None
    pot_size: str | None = Field(default=None, max_length=40)
    pot_material: str | None = Field(default=None, max_length=40)
    light: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=4000)
    info: str | None = Field(default=None, max_length=4000)
    care_source: str | None = Field(default=None, max_length=300)
    outdoor: bool | None = None

    @field_validator("name", "species", "pot_size", "pot_material", "light", "notes", "info", "care_source")
    @classmethod
    def _not_null(cls, v):
        if v is None:
            raise ValueError("Expected text, not null")
        return v

    @field_validator("acquired")
    @classmethod
    def _date(cls, v):
        return check_date(v)

    @field_validator("care_source")
    @classmethod
    def _url(cls, v):
        if v is None:
            return v
        v = v.strip()
        if v and not re.match(r"^https?://", v, re.I):
            raise ValueError("Care source must be a web link starting with http:// or https://")
        return v


class CareIn(BaseModel):
    date: str | None = None
    days: int | None = None
    note: str = Field(default="", max_length=1000)

    @field_validator("date")
    @classmethod
    def _date(cls, v):
        return check_date(v)


class BatchIn(BaseModel):
    task_ids: list[int] = Field(min_length=1, max_length=500)
    action: Literal["done", "skip", "snooze"]
    date: str | None = None
    days: int | None = None
    note: str = Field(default="", max_length=1000)

    @field_validator("date")
    @classmethod
    def _date(cls, v):
        return check_date(v)


class RoomIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class SnoozeIn(BaseModel):
    days: int = Field(ge=1, le=365)
    note: str = Field(default="", max_length=1000)
