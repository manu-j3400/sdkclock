"""Rebuild sdkclock/data/platformio-espressif32.json from git clones of the platform repos.

Usage: python tools/build_platformio_map.py PLATFORMIO_CLONE PIOARDUINO_CLONE ARDUINO_ESP32_CLONE
Each argument is a (bare) clone of github.com/platformio/platform-espressif32,
github.com/pioarduino/platform-espressif32 and github.com/espressif/arduino-esp32.
"""
import json
import re
import subprocess
import sys


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, timeout=120, check=False).stdout


def decode(spec):
    """A URL to an esp-idf archive gives the version directly.
    Otherwise PlatformIO package versions encode X.Y.Z as e.g. '~3.20017.0' -> 2.0.17, '~4.60101.0' -> 6.1.1."""
    u = re.search(r"esp-idf-v(\d+\.\d+\.\d+)", spec or "")
    if u:
        return u.group(1)
    return _decode_pio(spec)


def _decode_pio(spec):
    """PlatformIO package versions encode X.Y.Z as e.g. '~3.20017.0' -> 2.0.17, '~4.60101.0' -> 6.1.1."""
    m = re.search(r"\d+\.(\d)(\d\d)(\d\d)", spec or "")
    return f"{int(m.group(1))}.{int(m.group(2))}.{int(m.group(3))}" if m else None


def core_from_url(spec):
    m = re.search(r"arduino-esp32/releases/download/(\d+\.\d+\.\d+)/", spec or "")
    return m.group(1) if m else None


def platform_map(repo, tag_re):
    out = {}
    for tag in git(repo, "tag", "-l").split():
        if not re.fullmatch(tag_re, tag):
            continue
        try:
            pk = json.loads(git(repo, "show", f"{tag}:platform.json"))["packages"]
        except (json.JSONDecodeError, KeyError):
            continue
        a = pk.get("framework-arduinoespressif32", {}).get("version")
        i = pk.get("framework-espidf", {}).get("version")
        out[tag.lstrip("v")] = {"arduino_core": core_from_url(a) or decode(a), "espidf": decode(i)}
    return out


def core_map(repo):
    out = {}
    for tag in git(repo, "tag", "-l").split():
        if not re.fullmatch(r"[234]\.\d+\.\d+", tag):
            continue
        text = git(repo, "show", f"{tag}:package/package_esp32_index.template.json") + git(
            repo, "show", f"{tag}:platform.txt")
        m = re.search(r'idf-release_v(\d+\.\d+)|IDF_VER="v(\d+\.\d+)', text)
        if m:
            out[tag] = m.group(1) or m.group(2)
    return out


if __name__ == "__main__":
    pio, pioarduino, core = sys.argv[1:4]
    data = {
        "as_of": "2026-12-14",
        "sources": [
            "platform.json at each release tag of https://github.com/platformio/platform-espressif32",
            "platform.json at each release tag of https://github.com/pioarduino/platform-espressif32",
            "package_esp32_index.template.json / platform.txt at each tag of https://github.com/espressif/arduino-esp32",
        ],
        "platformio": platform_map(pio, r"v\d+\.\d+\.\d+"),
        "pioarduino": platform_map(pioarduino, r"5\d\.\d\d\.\d+(-\d+)?"),
        "arduino_core_idf": core_map(core),
    }
    json.dump(data, sys.stdout, indent=1, sort_keys=True)
