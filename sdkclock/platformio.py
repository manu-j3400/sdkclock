"""Work out which ESP-IDF a PlatformIO project is built on.

Most Arduino-ESP32 projects never name ESP-IDF. They pick a PlatformIO platform release,
which pins an Arduino-ESP32 core, which is built on one ESP-IDF series. The mapping comes
from data/platformio-espressif32.json, generated from the vendors' repos by
tools/build_platformio_map.py.
"""

from __future__ import annotations

import json
import re
from functools import cache
from importlib import resources
from pathlib import Path


@cache
def _table() -> dict:
    return json.loads(resources.files("sdkclock.data").joinpath("platformio-espressif32.json").read_text())


def _sections(text: str, origin: str = "", out: dict | None = None) -> dict:
    """A forgiving INI reader: keeps line numbers and continuation lines; ';' and '#' start comments.
    Values are (text, line, file); later files override earlier ones, as in PlatformIO."""
    out = {} if out is None else out
    sec, key = None, None
    for n, raw in enumerate(text.splitlines(), 1):
        line = re.split(r"\s[;#]|^[;#]", raw, maxsplit=1)[0].rstrip()
        if not line.strip():
            continue
        m = re.match(r"^\[(.+)\]\s*$", line)
        if m:
            sec, key = m.group(1).strip(), None
            out.setdefault(sec, {})
            continue
        if sec is None:
            continue
        if raw[:1] in " \t" and key:  # continuation of a multi-line value
            v, ln, f = out[sec][key]
            out[sec][key] = (v + "\n" + line.strip(), ln, f)
            continue
        m = re.match(r"^([\w.-]+)\s*=\s*(.*)$", line)
        if m:
            key = m.group(1)
            out[sec][key] = (m.group(2).strip(), n, origin)
    return out


def _resolve(secs: dict, value: str, depth: int = 0) -> str:
    if depth > 8:
        return value

    def sub(m: re.Match) -> str:
        sec, _, key = m.group(1).rpartition(".")
        got = secs.get(sec, {}).get(key)
        return _resolve(secs, got[0], depth + 1) if got else m.group(0)

    return re.sub(r"\$\{([^}]+)\}", sub, value)


def _env_values(secs: dict, env: str, key: str) -> tuple[str, int, str] | None:
    """Value of `key` for an environment, following extends= and the shared [env] section."""
    seen = set()
    stack = [env]
    while stack:
        s = stack.pop(0)
        if s in seen or s not in secs:
            continue
        seen.add(s)
        if key in secs[s]:
            v, ln, f = secs[s][key]
            return _resolve(secs, v), ln, f
        ext = secs[s].get("extends")
        if ext:
            stack += [e.strip() for e in _resolve(secs, ext[0]).split(",")]
        if s != "env":
            stack.append("env")
    return None


def _platform(spec: str) -> tuple[str, str, bool] | None:
    """-> (table, platform version, exact) for an espressif32 platform spec, or None."""
    t = _table()
    m = re.search(r"pioarduino/platform-espressif32/releases/download/([\w.-]+)/", spec)
    if m:
        return ("pioarduino", m.group(1), True) if m.group(1) in t["pioarduino"] else None
    m = re.search(r"platformio/platform-espressif32(?:\.git)?#v?(\d+\.\d+\.\d+)", spec)
    if m:
        return "platformio", m.group(1), True
    m = re.match(r"^(?:platformio/)?espressif32\s*@\s*([~^=<>]*)\s*(\d+\.\d+\.\d+)\s*$", spec)
    if m:
        return "platformio", m.group(2), m.group(1) in ("", "=")
    return None


def _core_idf(core: str) -> str | None:
    t = _table()["arduino_core_idf"]
    return t.get(core)


def load_project(ini: Path, root: Path) -> tuple[dict, set[Path]]:
    """Read a platformio.ini and every file its extra_configs names. Returns the merged
    sections and the set of files read, so the caller does not read them again on their own."""
    secs = _sections(ini.read_text(errors="ignore"), str(ini.relative_to(root)))
    used = {ini.resolve()}
    extra = secs.get("platformio", {}).get("extra_configs")
    if extra:
        for pat in re.split(r"[\s,]+", extra[0]):
            if not pat:
                continue
            for f in sorted(ini.parent.glob(pat)):
                if f.is_file() and f.resolve() not in used:
                    used.add(f.resolve())
                    _sections(f.read_text(errors="ignore"), str(f.relative_to(root)), secs)
    return secs, used


def detect_ini(text_or_secs: str | dict) -> list[tuple[str, int, str, str, bool]]:
    """-> [(esp-idf version or series, line, file, evidence, exact)] for each espressif32 environment."""
    secs = _sections(text_or_secs) if isinstance(text_or_secs, str) else text_or_secs
    out = []
    t = _table()
    envs = [s for s in secs if s.startswith("env:")] or (["env"] if "env" in secs else [])
    for env in envs:
        plat = _env_values(secs, env, "platform")
        if not plat or "espressif32" not in plat[0]:
            continue
        fw = (_env_values(secs, env, "framework") or ("", 0, ""))[0]
        pk = (_env_values(secs, env, "platform_packages") or ("", 0, ""))[0]
        arduino = "arduino" in fw
        # 1. An explicit package pin wins.
        m = re.search(r"framework-arduinoespressif32\s*@\s*\S*?arduino-esp32/releases/download/(\d+\.\d+\.\d+)/", pk)
        if arduino and m:
            idf = _core_idf(m.group(1))
            if idf:
                out.append((idf, plat[1], plat[2], f"{env}: Arduino-ESP32 {m.group(1)} (IDF {idf})", True))
            continue
        m = re.search(r"framework-espidf\s*@\s*\S*?(?:esp-idf-v|/v)(\d+\.\d+\.\d+)", pk)
        if not arduino and m:
            out.append((m.group(1), plat[1], plat[2], f"{env}: framework-espidf {m.group(1)}", True))
            continue
        # 2. Otherwise the platform release decides.
        p = _platform(plat[0])
        if not p:
            continue
        table, ver, exact = p
        row = t[table].get(ver)
        if not row:
            continue
        if arduino:
            idf = _core_idf(row["arduino_core"] or "")
            if idf:
                out.append((idf, plat[1], plat[2],
                            f"{env}: platform {ver} -> Arduino-ESP32 {row['arduino_core']} (IDF {idf})", exact))
        elif row["espidf"]:
            out.append((row["espidf"], plat[1], plat[2],
                        f"{env}: platform {ver} -> framework-espidf {row['espidf']}", exact))
    return out
