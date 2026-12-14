"""Find which SDK versions a firmware repo is built on, from files it already has."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from .platformio import detect_ini, load_project

SKIP_DIRS = {".git", "node_modules", "build", ".pio", "managed_components", "__pycache__", ".venv"}


@dataclass(frozen=True)
class Detection:
    component: str  # key in lifetimes.FILES
    version: str
    path: str
    line: int
    evidence: str
    exact: bool  # False when the file gives only a lower bound, e.g. idf: ">=5.1"


# (component, file-name test, regex with a "v" group, exact?)
_V = r"v?(?P<v>\d+\.\d+(?:\.\d+)?)"
RULES: list[tuple[str, re.Pattern[str], re.Pattern[str], bool]] = [
    # sdkconfig records the IDF version that created it.
    ("esp-idf", re.compile(r"^sdkconfig(\..*)?$"),
     re.compile(r'^CONFIG_IDF_INIT_VERSION="' + _V + '"', re.MULTILINE), True),
    # dependencies.lock pins the resolved IDF version.
    ("esp-idf", re.compile(r"^dependencies\.lock$"),
     re.compile(r"^\s*idf:\s*\n(?:\s+\w+:.*\n)*?\s+version:\s*" + _V, re.MULTILINE), True),
    # idf_component.yml gives a requirement such as ">=5.1".
    ("esp-idf", re.compile(r"^idf_component\.yml$"),
     re.compile(r"^\s*idf:\s*(?:\n\s*version:\s*)?[\"']?[>=~^]*\s*" + _V, re.MULTILINE), False),
    # Zephyr and nRF Connect SDK manifests.
    # (west.yml manifests are parsed by _west() below.)
    # A vendored Zephyr tree carries a VERSION file.
    ("zephyr", re.compile(r"^VERSION$"),
     re.compile(r"VERSION_MAJOR\s*=\s*(?P<a>\d+)\s*\n\s*VERSION_MINOR\s*=\s*(?P<b>\d+)"), True),
    # A vendored Mbed TLS tree.
    ("mbedtls", re.compile(r"^(build_info|version)\.h$"),
     re.compile(r'#define\s+MBEDTLS_VERSION_STRING\s+"(?P<v>\d+\.\d+\.\d+)"'), True),
]


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


# One west project entry: "- name: X" up to the next "- name:" at any indent.
_WEST_ITEM = re.compile(r"^\s*-\s*name:\s*[\"']?(?P<name>[\w.-]+)[\"']?\s*$(?P<body>(?:\n(?!\s*-\s*name:).*)*)", re.MULTILINE)
# Forks often tag "v4.1.0+zmk-fixes"; the part before "+" is the upstream release.
_WEST_REV = re.compile(r"^\s*revision:\s*[\"']?" + _V + r"(?:\+[\w.-]+)?[\"']?\s*$", re.MULTILINE)
_WEST_NAMES = {"zephyr": "zephyr", "nrf": "nrf-connect-sdk", "sdk-nrf": "nrf-connect-sdk"}


def _west(text: str) -> list[tuple[str, str, int, str]]:
    out = []
    for m in _WEST_ITEM.finditer(text):
        comp = _WEST_NAMES.get(m.group("name"))
        if not comp:
            continue
        r = _WEST_REV.search(m.group("body"))
        if r:
            ev = f"name: {m.group('name')} revision: {r.group('v')}"
            out.append((comp, r.group("v"), _line_of(text, m.start()), ev))
    return out


def detect(root: str | Path) -> list[Detection]:
    root = Path(root)
    out: list[Detection] = []
    seen: set[tuple[str, str, str]] = set()
    pio_used: set[Path] = set()  # files already read as another platformio.ini's extra_configs
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name == "platformio.ini":
                path = Path(dirpath) / name
                if path.resolve() in pio_used:
                    continue
                try:
                    secs, used = load_project(path, root)
                except OSError:
                    continue
                pio_used |= used
                for version, line, origin, ev, exact in detect_ini(secs):
                    if ("esp-idf", version, origin) not in seen:
                        seen.add(("esp-idf", version, origin))
                        out.append(Detection("esp-idf", version, origin, line, ev, exact))
            if re.match(r"^west\.ya?ml$", name):
                path = Path(dirpath) / name
                try:
                    text = path.read_text(errors="ignore")
                except OSError:
                    continue
                rel = str(path.relative_to(root))
                for comp, version, line, ev in _west(text):
                    if (comp, version, rel) not in seen:
                        seen.add((comp, version, rel))
                        out.append(Detection(comp, version, rel, line, ev, True))
            for comp, name_re, body_re, exact in RULES:
                if not name_re.match(name):
                    continue
                path = Path(dirpath) / name
                try:
                    if path.stat().st_size > 2_000_000:
                        continue
                    text = path.read_text(errors="ignore")
                except OSError:
                    continue
                # A VERSION file must be Zephyr's own, next to its west.yml or CMake package.
                if name == "VERSION" and "PATCHLEVEL" not in text:
                    continue
                for m in body_re.finditer(text):
                    gd = m.groupdict()
                    version = gd.get("v") or f"{gd['a']}.{gd['b']}"
                    rel = str(path.relative_to(root))
                    key = (comp, version, rel)
                    if key in seen:
                        continue
                    seen.add(key)
                    snippet = text[m.start():m.end()].strip().splitlines()
                    out.append(Detection(comp, version, rel, _line_of(text, m.start()),
                                         " ".join(s.strip() for s in snippet)[:160], exact))
    return out
