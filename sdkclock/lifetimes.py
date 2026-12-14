"""The lifetime table: when each SDK release stops getting security fixes."""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from importlib import resources

# Component keys used by the detectors, mapped to data files.
FILES = {
    "esp-idf": "esp-idf.json",
    "zephyr": "zephyr.json",
    "nrf-connect-sdk": "nrf-connect-sdk.json",
    "mbedtls": "mbedtls.json",
}


@dataclass(frozen=True)
class Release:
    version: str
    released: dt.date
    eol: dt.date
    lts: bool
    eol_basis: str


@dataclass(frozen=True)
class Product:
    key: str
    name: str
    policy: str
    sources: list[str]
    as_of: dt.date
    releases: list[Release]
    unlisted_is_eol: bool


def _vkey(v: str) -> tuple[int, ...]:
    out = []
    for part in v.lstrip("v").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple(out)


def series(version: str) -> str:
    """'5.1.2' -> '5.1'; 'v3.7.0' -> '3.7'."""
    parts = version.lstrip("v").split(".")
    return ".".join(parts[:2])


def load(key: str) -> Product:
    raw = json.loads(resources.files("sdkclock.data").joinpath(FILES[key]).read_text())
    rels = [
        Release(
            r["version"],
            dt.date.fromisoformat(r["released"]),
            dt.date.fromisoformat(r["eol"]),
            r["lts"],
            r["eol_basis"],
        )
        for r in raw["releases"]
    ]
    rels.sort(key=lambda r: _vkey(r.version))
    return Product(
        key,
        raw["name"],
        raw["policy"],
        raw["sources"],
        dt.date.fromisoformat(raw["as_of"]),
        rels,
        raw.get("supported_only_listed", True),
    )


def lookup(product: Product, version: str) -> Release | None:
    s = series(version)
    for r in product.releases:
        if r.version == s:
            return r
    return None


def oldest_listed(product: Product) -> Release:
    return product.releases[0]


def covering(product: Product, until: dt.date) -> list[Release]:
    """Published releases whose end of life is on or after `until`."""
    return [r for r in product.releases if r.eol >= until]
