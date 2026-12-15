"""CycloneDX SBOMs for PlatformIO projects.

EU CRA Annex I, Part II (1) asks for an SBOM "in a commonly used and machine-readable format
covering at the very least the top-level dependencies". ESP-IDF and Zephyr builds can make one;
PlatformIO builds cannot. This writes one CycloneDX 1.6 document per PlatformIO environment:
the platform release, the Arduino-ESP32 core and ESP-IDF it resolves to, every lib_deps entry,
and libraries vendored under lib/.

Package URLs: libraries from GitHub get pkg:github. PlatformIO registry libraries get
pkg:generic/platformio/<owner>/<name>, because "platformio" is only a candidate purl type.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import uuid
from pathlib import Path
from urllib.parse import quote

from . import __version__
from .platformio import _env_values, _platform, _resolve, _table, load_project

SKIP_DIRS = {".git", "node_modules", "build", ".pio", "managed_components", "__pycache__", ".venv"}


def _purl(kind: str, namespace: str, name: str, version: str | None) -> str:
    ns = "/".join(quote(p, safe="") for p in namespace.split("/") if p)
    v = f"@{quote(version, safe='')}" if version else ""
    return f"pkg:{kind}/{ns}/{quote(name, safe='')}{v}" if ns else f"pkg:{kind}/{quote(name, safe='')}{v}"


def _version_spec(spec: str) -> tuple[str | None, bool]:
    """'~1.4.0' -> ('1.4.0', False); '1.4.0' -> ('1.4.0', True); '' -> (None, False)."""
    spec = spec.strip()
    if not spec or spec == "*":
        return None, False
    m = re.match(r"^(=|==|~|\^|>=|<=|>|<)?\s*v?(\d[\w.+-]*)$", spec)
    if not m:
        return None, False
    return m.group(2), m.group(1) in (None, "=", "==")


def parse_lib_dep(raw: str) -> dict | None:
    """One lib_deps line -> component fields, or None for things that are not dependencies."""
    s = raw.strip()
    if not s or s.startswith(("-", ";", "#")):
        return None
    # git or archive URLs
    m = re.match(r"^(?:[\w.-]+\s*=\s*)?(https?://|git\+https?://|git@)(\S+?)(?:\.git)?(?:#(\S+))?$", s)
    if m:
        path = m.group(2).rstrip("/")
        url = m.group(1) + path
        ref = m.group(3)
        gh = re.match(r".*github\.com[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/archive/(?:refs/tags/)?([\w.+-]+?)\.(?:zip|tar\.gz))?$",
                      path)
        if gh:
            owner, repo, archive_ref = gh.group(1), gh.group(2), gh.group(3)
            ref = ref or archive_ref
            return {"group": owner, "name": repo, "version": ref, "pinned": bool(ref),
                    "purl": _purl("github", owner, repo, ref), "requirement": s, "vcs": f"https://github.com/{owner}/{repo}"}
        name = re.sub(r"\.(git|zip|tar\.gz)$", "", path.split("/")[-1])
        return {"group": None, "name": name, "version": ref, "pinned": bool(ref),
                "purl": _purl("generic", "", name, ref) + f"?download_url={quote(url, safe='')}",
                "requirement": s, "vcs": url}
    if s.startswith(("symlink://", "file://", ".", "/")):
        return {"group": None, "name": s.split("/")[-1] or s, "version": None, "pinned": False,
                "purl": None, "requirement": s, "local": True}
    # registry: [owner/]name [@ spec]
    m = re.match(r"^(?:([\w.-]+)/)?([^@=\s][^@=]*?)\s*(?:@\s*(.+))?$", s)
    if not m:
        return None
    owner, name, spec = m.group(1), m.group(2).strip(), (m.group(3) or "")
    version, pinned = _version_spec(spec)
    ns = "platformio/" + owner if owner else "platformio"
    return {"group": owner, "name": name, "version": version, "pinned": pinned,
            "purl": _purl("generic", ns, name, version), "requirement": s}


def _lib_deps(secs: dict, env: str) -> list[tuple[str, int, str]]:
    got = _env_values(secs, env, "lib_deps")
    if not got:
        return []
    value, line, origin = got
    out = []
    for part in re.split(r"[\n,]", _resolve(secs, value)):
        part = re.split(r"\s[;#]", part, maxsplit=1)[0].strip()
        if part:
            out.append((part, line, origin))
    return out


def _lib_meta(d: Path) -> tuple[str, str | None] | None:
    lj, lp = d / "library.json", d / "library.properties"
    try:
        if lj.is_file():
            meta = json.loads(lj.read_text(errors="ignore"))
            return meta.get("name", d.name), meta.get("version")
        if lp.is_file():
            kv = dict(re.findall(r"^(\w+)\s*=\s*(.*?)\s*$", lp.read_text(errors="ignore"), re.MULTILINE))
            return kv.get("name", d.name), kv.get("version")
    except (OSError, ValueError):
        return d.name, None
    return None


def _vendored(project_dir: Path, extra_dirs: list[str]) -> list[dict]:
    """Libraries copied into the project: lib/<name>/ and the folders lib_extra_dirs names.
    A folder counts if it has library.json or library.properties (searched two levels down, as
    projects like Tasmota group them as lib/lib_basic/<name>/), or sits directly in lib/.
    PlatformIO's dependency finder decides which of them a given build links."""
    out, seen = [], set()

    def add(d: Path, name: str, version: str | None) -> None:
        if d.resolve() in seen:
            return
        seen.add(d.resolve())
        out.append({"group": None, "name": name, "version": version, "pinned": bool(version),
                    "purl": _purl("generic", "", name, version) if version else None,
                    "requirement": f"vendored in {d.relative_to(project_dir)}", "local": True,
                    "vendored": True})

    roots = [project_dir / "lib"] + [project_dir / e for e in extra_dirs]
    for root in roots:
        if not root.is_dir():
            continue
        for d in sorted(p for p in root.iterdir() if p.is_dir()):
            meta = _lib_meta(d)
            if meta:
                add(d, *meta)
                continue
            nested = [(c, _lib_meta(c)) for c in sorted(d.iterdir()) if c.is_dir()] if d.is_dir() else []
            nested = [(c, m) for c, m in nested if m]
            if nested:
                for c, m in nested:
                    add(c, *m)
            elif root == project_dir / "lib":
                add(d, d.name, None)
    return out


def _other_platform(spec: str) -> dict | None:
    """Any PlatformIO platform by registry spec or GitHub URL: nordicnrf52@10.6.0, ststm32, ..."""
    m = re.search(r"github\.com/([\w.-]+)/(platform-[\w.-]+?)(?:\.git)?(?:#v?([\w.+-]+)|/releases/download/([\w.+-]+)/)",
                  spec)
    if m:
        tag = m.group(3) or m.group(4)
        return {"group": m.group(1), "name": m.group(2), "version": tag, "pinned": True,
                "purl": _purl("github", m.group(1), m.group(2), tag), "requirement": spec, "kind": "platform"}
    m = re.match(r"^(?:platformio/)?([a-z][\w-]*)\s*(?:@\s*(.+))?$", spec.strip())
    if not m or m.group(1) == "native":
        return None
    version, pinned = _version_spec(m.group(2) or "")
    name = f"platform-{m.group(1)}"
    tag = f"v{version}" if version else None
    return {"group": "platformio", "name": name, "version": version, "pinned": pinned,
            "purl": _purl("github", "platformio", name, tag), "requirement": spec, "kind": "platform"}


def _sdk_components(secs: dict, env: str) -> list[dict]:
    plat = _env_values(secs, env, "platform")
    if not plat:
        return []
    if "espressif32" not in plat[0]:
        other = _other_platform(plat[0])
        return [other] if other else []
    fw = (_env_values(secs, env, "framework") or ("", 0, ""))[0]
    p = _platform(plat[0])
    out = []
    if not p:
        # A fork or a release we have no mapping for: still name it by its GitHub release when we can.
        m = re.search(r"github\.com/([\w.-]+)/(platform-espressif32)(?:/releases/download/([\w.+-]+)/|\.git#v?([\w.+-]+))",
                      plat[0])
        if m:
            tag = m.group(3) or m.group(4)
            out.append({"group": m.group(1), "name": m.group(2), "version": tag, "pinned": True,
                        "purl": _purl("github", m.group(1), m.group(2), tag), "requirement": plat[0],
                        "kind": "platform", "vcs": f"https://github.com/{m.group(1)}/{m.group(2)}"})
        else:
            out.append({"group": None, "name": "platform-espressif32", "version": None, "pinned": False,
                        "purl": None, "requirement": plat[0], "kind": "platform"})
        return out
    table, ver, exact = p
    owner = "pioarduino" if table == "pioarduino" else "platformio"
    tag = ver if table == "pioarduino" else f"v{ver}"
    out.append({"group": owner, "name": "platform-espressif32", "version": ver, "pinned": exact,
                "purl": _purl("github", owner, "platform-espressif32", tag), "requirement": plat[0],
                "kind": "platform"})
    row = _table()[table].get(ver, {})
    if "arduino" in fw and row.get("arduino_core"):
        core = row["arduino_core"]
        out.append({"group": "espressif", "name": "arduino-esp32", "version": core, "pinned": exact,
                    "purl": _purl("github", "espressif", "arduino-esp32", core),
                    "requirement": f"via platform {ver}", "kind": "framework"})
        idf = _table()["arduino_core_idf"].get(core)
        if idf:
            out.append({"group": "espressif", "name": "esp-idf", "version": idf, "pinned": False,
                        "purl": _purl("github", "espressif", "esp-idf", f"release/v{idf}"),
                        "requirement": f"Arduino-ESP32 {core} is built on the ESP-IDF {idf} release branch",
                        "kind": "framework"})
    elif row.get("espidf"):
        v = row["espidf"]
        out.append({"group": "espressif", "name": "esp-idf", "version": v, "pinned": exact,
                    "purl": _purl("github", "espressif", "esp-idf", f"v{v}"),
                    "requirement": f"via platform {ver}", "kind": "framework"})
    return out


def _component(c: dict, source: str) -> dict:
    ref = c.get("purl") or f"{c.get('group') or ''}/{c['name']}@{c.get('version') or 'unpinned'}"
    comp: dict = {"type": "framework" if c.get("kind") in ("framework", "platform") else "library",
                  "bom-ref": ref, "name": c["name"]}
    if c.get("group"):
        comp["group"] = c["group"]
    if c.get("version"):
        comp["version"] = c["version"]
    if c.get("purl"):
        comp["purl"] = c["purl"]
    if c.get("vcs"):
        comp["externalReferences"] = [{"type": "vcs", "url": c["vcs"]}]
    props = [{"name": "sdkclock:requirement", "value": c["requirement"]},
             {"name": "sdkclock:source", "value": source},
             {"name": "sdkclock:pinned", "value": "true" if c.get("pinned") else "false"}]
    if c.get("local"):
        props.append({"name": "sdkclock:local", "value": "true"})
    if c.get("vendored"):
        props.append({"name": "sdkclock:linked", "value": "unknown: PlatformIO's dependency finder decides"})
    comp["properties"] = props
    return comp


def environments(root: str | Path) -> list[tuple[Path, str, dict]]:
    """Every [env:...] of every PlatformIO project under root: (platformio.ini, env, sections)."""
    root = Path(root)
    out = []
    used: set[Path] = set()
    for ini in sorted(root.rglob("platformio.ini")):
        if any(part in SKIP_DIRS for part in ini.relative_to(root).parts) or ini.resolve() in used:
            continue
        try:
            secs, files = load_project(ini, root)
        except OSError:
            continue
        used |= files
        for s in secs:
            if s.startswith("env:"):
                out.append((ini, s, secs))
    return out


def build(root: str | Path, ini: Path, env: str, secs: dict, now: dt.datetime | None = None) -> dict:
    root = Path(root)
    comps: list[dict] = []
    seen: set[str] = set()

    def add(c: dict, source: str) -> None:
        comp = _component(c, source)
        if comp["bom-ref"] not in seen:
            seen.add(comp["bom-ref"])
            comps.append(comp)

    plat = _env_values(secs, env, "platform")
    for c in _sdk_components(secs, env):
        add(c, f"{plat[2]}:{plat[1]}" if plat else str(ini.relative_to(root)))
    for raw, line, origin in _lib_deps(secs, env):
        c = parse_lib_dep(raw)
        if c:
            add(c, f"{origin}:{line}")
    extra = _env_values(secs, env, "lib_extra_dirs")
    extra_dirs = [x.strip() for x in re.split(r"[\n,]", extra[0]) if x.strip()] if extra else []
    for c in _vendored(ini.parent, extra_dirs):
        add(c, c["requirement"].removeprefix("vendored in "))

    name = env.split(":", 1)[1]
    product_ref = f"product:{name}"
    now = now or dt.datetime.now(dt.timezone.utc)
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tools": {"components": [{"type": "application", "name": "sdkclock", "version": __version__}]},
            "component": {"type": "firmware", "bom-ref": product_ref, "name": name,
                          "properties": [{"name": "sdkclock:platformio_ini", "value": str(ini.relative_to(root))}]},
        },
        "components": comps,
        # Annex I asks for top-level dependencies: every component hangs directly off the product.
        "dependencies": [{"ref": product_ref, "dependsOn": [c["bom-ref"] for c in comps]}]
                        + [{"ref": c["bom-ref"], "dependsOn": []} for c in comps],
    }
