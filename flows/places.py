"""Saved places, stored separately from automations.

A place is a name + coordinates + radius. It lives in
``~/.local/share/flows/places.json`` — never inside an automation file —
so sharing an automation never shares where you live (design doc p.8).
On import, a place reference becomes a setup question: "Which place is
Home?" — same as a Gallery starter.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_RADIUS_M = 150


@dataclass
class Place:
    name: str
    latitude: float
    longitude: float
    radius_m: int = DEFAULT_RADIUS_M

    def to_dict(self) -> dict:
        return {"name": self.name, "latitude": self.latitude,
                "longitude": self.longitude, "radius_m": self.radius_m}

    @classmethod
    def from_dict(cls, data: dict) -> "Place":
        return cls(name=data["name"], latitude=float(data["latitude"]),
                   longitude=float(data["longitude"]),
                   radius_m=int(data.get("radius_m", DEFAULT_RADIUS_M)))


@dataclass
class PlaceStore:
    path: Path
    places: dict[str, Place] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "PlaceStore":
        path = Path(path) if path else (
            Path.home() / ".local" / "share" / "flows" / "places.json")
        store = cls(path=path)
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            for item in data.get("places", []):
                place = Place.from_dict(item)
                store.places[place.name.lower()] = place
        return store

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps({"places": [p.to_dict() for p in self.places.values()]},
                       indent=2) + "\n", encoding="utf-8")

    def get(self, name: str) -> Place | None:
        return self.places.get(name.lower())

    def add(self, place: Place) -> None:
        self.places[place.name.lower()] = place
        self.save()
