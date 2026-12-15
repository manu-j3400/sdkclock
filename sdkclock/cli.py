"""sdkclock: does the SDK under your firmware outlive the support period you promise?"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys

from . import __version__
from .detect import detect
from .report import Row, assess, support_end_for

STATUS = {"covered": "covered", "gap": "GAP", "eol": "END OF LIFE", "unknown": "no EOL published",
          "allows_gap": "minimum allowed has a gap", "allows_eol": "minimum allowed is end of life"}


def _month(s: str) -> dt.date:
    try:
        y, m = s.split("-")[:2]
        return dt.date(int(y), int(m), 1)
    except ValueError as e:
        raise argparse.ArgumentTypeError("use YYYY-MM, e.g. 2027-12") from e


def _md(rows: list[Row], market: dt.date, years: int, end: dt.date) -> str:
    out = ["# sdkclock report",
           "",
           (f"Placed on the market {market:%B %Y}, {years}-year support period: "
            f"security updates are owed until **{end:%B %Y}**."),
           ""]
    if not rows:
        out.append("No SDK versions were found. sdkclock reads sdkconfig, dependencies.lock, "
                   "idf_component.yml, platformio.ini, west.yml, a Zephyr VERSION file and "
                   "Mbed TLS version headers.")
        return "\n".join(out) + "\n"
    out += ["| SDK | Version | Found in | End of life | Status | Months uncovered |",
            "| --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        eol = f"{r.eol:%Y-%m}" if r.eol else "-"
        out.append(f"| {r.product} | {r.detection.version} | `{r.detection.path}:{r.detection.line}` "
                   f"| {eol} | {STATUS[r.status]} | {r.gap_months or ''} |")
    notes = [r for r in rows if r.note or r.status in ("gap", "eol")]
    if notes:
        out += ["", "## What it means", ""]
        for r in notes:
            line = f"- **{r.product} {r.detection.version}**: "
            if r.status in ("gap", "eol"):
                if r.covering_releases:
                    line += (f"{r.gap_months} months of the support period are not covered. "
                             f"Published releases that do cover it: {', '.join(r.covering_releases)}.")
                else:
                    line += (f"{r.gap_months} months are not covered, and no published release "
                             f"covers {end:%B %Y} yet: plan at least one more migration, "
                             f"backport fixes yourself, or buy extended support.")
            if r.note:
                line += f" ({r.note})"
            out.append(line)
    out += ["", "## Sources", ""]
    seen = set()
    for r in rows:
        for s in r.sources:
            if s not in seen:
                seen.add(s)
                out.append(f"- {s}")
    out += ["", "Dates are the vendors' published policies, not legal advice."]
    return "\n".join(out) + "\n"


def sbom_main(argv: list[str]) -> int:
    from pathlib import Path

    from .sbom import build, environments

    ap = argparse.ArgumentParser(
        prog="sdkclock sbom",
        description="Write a CycloneDX 1.6 SBOM for each PlatformIO environment (EU CRA Annex I, Part II (1)).")
    ap.add_argument("path", help="firmware repository")
    ap.add_argument("--env", help="only this environment (name without 'env:')")
    ap.add_argument("-o", "--output", help="file for one environment, or a directory for several (default: stdout "
                                           "for one environment, ./sbom/ for several)")
    ap.add_argument("--list", action="store_true", help="list the environments and exit")
    a = ap.parse_args(argv)
    envs = environments(a.path)
    if a.env:
        envs = [e for e in envs if e[1] == f"env:{a.env}"]
    if a.list:
        for ini, env, _ in envs:
            print(f"{env[4:]}\t{ini.relative_to(a.path)}")
        return 0
    if not envs:
        print("No PlatformIO environments found" + (f" named {a.env}" if a.env else "") + ".", file=sys.stderr)
        return 2
    if len(envs) == 1 and not (a.output and Path(a.output).is_dir()):
        ini, env, secs = envs[0]
        text = json.dumps(build(a.path, ini, env, secs), indent=2) + "\n"
        if a.output:
            Path(a.output).write_text(text)
        else:
            sys.stdout.write(text)
        return 0
    outdir = Path(a.output or "sbom")
    outdir.mkdir(parents=True, exist_ok=True)
    written: set[str] = set()
    counts: dict[str, int] = {}
    for _, env, _ in envs:
        counts[env] = counts.get(env, 0) + 1
    for ini, env, secs in envs:
        name = env[4:]
        if counts[env] > 1:  # same env name in several platformio.ini projects: prefix the project folder
            rel = ini.parent.relative_to(a.path)
            name = f"{'root' if str(rel) == '.' else rel.as_posix().replace('/', '__')}__{name}"
        name = re.sub(r"[^\w.-]", "_", name)
        bom = build(a.path, ini, env, secs)
        target, i = outdir / f"{name}.cdx.json", 2
        while target.name in written:  # names that differ only in characters the cleanup replaced
            target, i = outdir / f"{name}-{i}.cdx.json", i + 1
        written.add(target.name)
        target.write_text(json.dumps(bom, indent=2) + "\n")
        print(f"{target}: {len(bom['components'])} components", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["sbom"]:
        return sbom_main(argv[1:])
    ap = argparse.ArgumentParser(prog="sdkclock", description=__doc__,
                                 epilog="Also: 'sdkclock sbom PATH' writes CycloneDX SBOMs for PlatformIO projects.")
    ap.add_argument("path", help="firmware repository to scan")
    ap.add_argument("--market", type=_month, required=True,
                    help="month the product is first placed on the market, YYYY-MM")
    ap.add_argument("--years", type=int, default=5, help="promised support period in years (CRA minimum: 5)")
    ap.add_argument("--format", choices=["md", "json"], default="md")
    ap.add_argument("--today", type=_month, help=argparse.SUPPRESS)
    ap.add_argument("--version", action="version", version=f"sdkclock {__version__}")
    a = ap.parse_args(argv)
    today = a.today or dt.datetime.now(dt.timezone.utc).date()
    end = support_end_for(a.market, a.years)
    rows = assess(detect(a.path), end, today)
    if a.format == "json":
        json.dump({"support_end": end.isoformat(), "rows": [
            {"sdk": r.product, "version": r.detection.version, "path": r.detection.path,
             "line": r.detection.line, "evidence": r.detection.evidence,
             "eol": r.eol.isoformat() if r.eol else None, "status": r.status,
             "months_uncovered": r.gap_months, "covering_releases": r.covering_releases,
             "note": r.note, "eol_basis": r.basis, "sources": r.sources} for r in rows]},
            sys.stdout, indent=2)
        print()
    else:
        sys.stdout.write(_md(rows, a.market, a.years, end))
    return 1 if any(r.status in ("gap", "eol") for r in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
