"""Compare each detected SDK's end of life with the support period a product promises."""

from __future__ import annotations

import calendar
import datetime as dt
from dataclasses import dataclass, field

from .detect import Detection
from .lifetimes import Product, _vkey, covering, load, lookup, oldest_listed


def add_years(d: dt.date, years: int) -> dt.date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 Feb
        return d.replace(year=d.year + years, day=28)


def month_end(year: int, month: int) -> dt.date:
    return dt.date(year, month, calendar.monthrange(year, month)[1])


def months_between(a: dt.date, b: dt.date) -> int:
    """Whole months from a to b, rounded up; 0 if b <= a."""
    if b <= a:
        return 0
    m = (b.year - a.year) * 12 + (b.month - a.month)
    if b.day > a.day:
        m += 1
    return m


@dataclass
class Row:
    detection: Detection
    product: str
    eol: dt.date | None
    status: str  # covered | gap | eol | unknown | allows_gap | allows_eol
    gap_months: int = 0
    note: str = ""
    covering_releases: list[str] = field(default_factory=list)
    basis: str = ""
    sources: list[str] = field(default_factory=list)


def assess(detections: list[Detection], support_end: dt.date, today: dt.date) -> list[Row]:
    rows: list[Row] = []
    cache: dict[str, Product] = {}
    for d in detections:
        p = cache.setdefault(d.component, load(d.component))
        rel = lookup(p, d.version)
        cov = [r.version for r in covering(p, support_end)]
        if rel is None:
            older = _vkey(d.version) < _vkey(oldest_listed(p).version)
            if p.unlisted_is_eol:
                why = ("older than every release still listed" if older
                       else "not in the vendor's list of supported releases")
                if not d.exact:
                    why += "; version is a minimum requirement, not a pin"
                rows.append(Row(d, p.name, None, "eol" if d.exact else "allows_eol", months_between(today, support_end),
                                f"{why}: treated as end of life", cov, "", p.sources))
            else:
                rows.append(Row(d, p.name, None, "unknown", 0,
                                "the vendor publishes no end-of-life date for this release", cov,
                                "", p.sources))
            continue
        note = "" if d.exact else "version is a minimum requirement, not a pin"
        if rel.eol < today:
            status = "eol"
        elif rel.eol >= support_end:
            status = "covered"
        else:
            status = "gap"
        gap = months_between(max(rel.eol, today), support_end) if status != "covered" else 0
        if not d.exact and status != "covered":
            # ">=5.1" says what the project still accepts, not what it ships.
            status = "allows_" + status
        rows.append(Row(d, p.name, rel.eol, status, gap, note, cov, rel.eol_basis, p.sources))
    return rows


def support_end_for(market: dt.date, years: int) -> dt.date:
    """CRA Art. 13(8): support runs at least `years` from placing on the market.
    The date shown to buyers needs month and year, so round to the end of that month."""
    end = add_years(market, years)
    return month_end(end.year, end.month)
