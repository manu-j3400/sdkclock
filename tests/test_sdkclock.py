import datetime as dt
import json

from sdkclock.cli import main
from sdkclock.detect import detect
from sdkclock.report import assess, months_between, support_end_for

TODAY = dt.date(2026, 12, 14)


def test_support_end_rounds_to_month_end():
    assert support_end_for(dt.date(2027, 12, 1), 5) == dt.date(2032, 12, 31)


def test_months_between():
    assert months_between(dt.date(2028, 1, 18), dt.date(2032, 12, 31)) == 60
    assert months_between(dt.date(2033, 1, 1), dt.date(2032, 12, 31)) == 0


def test_esp_idf_gap_from_sdkconfig(tmp_path):
    (tmp_path / "sdkconfig").write_text('# x\nCONFIG_IDF_INIT_VERSION="5.5.1"\n')
    rows = assess(detect(tmp_path), support_end_for(dt.date(2027, 12, 1), 5), TODAY)
    assert len(rows) == 1
    r = rows[0]
    assert (r.product, r.status, r.eol) == ("ESP-IDF", "gap", dt.date(2028, 1, 18))
    assert r.covering_releases == []


def test_eol_and_unlisted(tmp_path):
    (tmp_path / "dependencies.lock").write_text("dependencies:\n  idf:\n    source:\n      type: idf\n    version: 4.3.2\n")
    rows = assess(detect(tmp_path), dt.date(2032, 12, 31), TODAY)
    assert rows[0].status == "eol"
    assert "older than every release" in rows[0].note


def test_zephyr_lts_covers_four_years(tmp_path):
    (tmp_path / "west.yml").write_text(
        "manifest:\n  projects:\n    - name: zephyr\n      remote: zephyrproject-rtos\n      revision: v3.7.0\n"
        "      import: true\n")
    rows = assess(detect(tmp_path), support_end_for(dt.date(2024, 7, 1), 5), TODAY)
    assert [(r.product, r.version if hasattr(r, "version") else r.detection.version, r.status) for r in rows] == [
        ("Zephyr", "3.7.0", "gap")]
    rows = assess(detect(tmp_path), support_end_for(dt.date(2024, 1, 1), 5), TODAY)
    assert rows[0].status == "covered"


def test_nrf_unknown_and_lts(tmp_path):
    (tmp_path / "west.yml").write_text(
        "manifest:\n  projects:\n    - name: nrf\n      repo-path: sdk-nrf\n      revision: v3.2.0\n")
    rows = assess(detect(tmp_path), dt.date(2032, 12, 31), TODAY)
    assert rows[0].status == "unknown"


def test_idf_component_minimum(tmp_path):
    (tmp_path / "idf_component.yml").write_text('dependencies:\n  idf: ">=6.0"\n')
    rows = assess(detect(tmp_path), dt.date(2032, 12, 31), TODAY)
    assert rows[0].status == "allows_gap" and "minimum" in rows[0].note


def test_mbedtls_header(tmp_path):
    d = tmp_path / "mbedtls" / "include" / "mbedtls"
    d.mkdir(parents=True)
    (d / "build_info.h").write_text('#define MBEDTLS_VERSION_STRING         "3.6.2"\n')
    rows = assess(detect(tmp_path), dt.date(2032, 12, 31), TODAY)
    assert (rows[0].product, rows[0].eol) == ("Mbed TLS", dt.date(2027, 3, 31))


def test_cli_exit_code(tmp_path, capsys):
    (tmp_path / "sdkconfig").write_text('CONFIG_IDF_INIT_VERSION="6.1.0"\n')
    code = main([str(tmp_path), "--market", "2027-12", "--today", "2026-12"])
    out = capsys.readouterr().out
    assert code == 1 and "December 2032" in out and "GAP" in out


def test_west_fork_suffix(tmp_path):
    (tmp_path / "west.yml").write_text(
        "manifest:\n  projects:\n    - name: zephyr\n      remote: zmkfirmware\n      revision: v4.1.0+zmk-fixes\n")
    rows = assess(detect(tmp_path), dt.date(2032, 12, 31), TODAY)
    assert (rows[0].detection.version, rows[0].status) == ("4.1.0", "eol")


def test_platformio_arduino_platform_release(tmp_path):
    (tmp_path / "platformio.ini").write_text(
        "[common]\nplat = espressif32 @ 6.5.0\n\n[env:board]\nplatform = ${common.plat}\nframework = arduino\n")
    rows = assess(detect(tmp_path), dt.date(2032, 12, 31), TODAY)
    assert (rows[0].detection.version, rows[0].status) == ("4.4", "eol")
    assert "Arduino-ESP32 2.0.14" in rows[0].detection.evidence


def test_pioarduino_and_extends(tmp_path):
    (tmp_path / "platformio.ini").write_text(
        "[base]\nplatform = https://github.com/pioarduino/platform-espressif32/releases/download/"
        "55.03.313/platform-espressif32.zip ; IDF 5.5\nframework = arduino\n\n[env:s3]\nextends = base\n")
    rows = assess(detect(tmp_path), dt.date(2032, 12, 31), TODAY)
    assert (rows[0].detection.version, rows[0].eol) == ("5.5", dt.date(2028, 1, 18))


def test_platformio_espidf_framework_and_floor(tmp_path):
    (tmp_path / "platformio.ini").write_text(
        "[env:a]\nplatform = espressif32@^6.13.0\nframework = espidf\n")
    rows = assess(detect(tmp_path), dt.date(2032, 12, 31), TODAY)
    assert rows[0].detection.version == "5.5.3" and rows[0].status == "allows_gap"


def test_extra_configs_are_merged(tmp_path):
    (tmp_path / "platformio.ini").write_text(
        "[platformio]\nextra_configs =\n  variants/*/platformio.ini\n\n[base]\nframework = arduino\n")
    v = tmp_path / "variants" / "boardx"
    v.mkdir(parents=True)
    (v / "platformio.ini").write_text("[env:boardx]\nextends = base\nplatform = platformio/espressif32@6.11.0\n")
    rows = assess(detect(tmp_path), dt.date(2032, 12, 31), TODAY)
    assert len(rows) == 1
    assert rows[0].detection.path == "variants/boardx/platformio.ini"
    assert rows[0].detection.version == "4.4"


def test_lib_dep_formats():
    from sdkclock.sbom import parse_lib_dep
    a = parse_lib_dep("densaugeo/base64 @ ~1.4.0")
    assert (a["group"], a["name"], a["version"], a["pinned"]) == ("densaugeo", "base64", "1.4.0", False)
    assert a["purl"] == "pkg:generic/platformio/densaugeo/base64@1.4.0"
    b = parse_lib_dep("https://github.com/netmindz/esp_dmx/#ed12a29")
    assert b["purl"] == "pkg:github/netmindz/esp_dmx@ed12a29" and b["pinned"]
    c = parse_lib_dep("ESPAsyncWebServerWLED = git+https://github.com/Aircoookie/ESPAsyncWebServer.git#v2.4.2")
    assert c["purl"] == "pkg:github/Aircoookie/ESPAsyncWebServer@v2.4.2"
    d = parse_lib_dep("https://github.com/owner/lib/archive/refs/tags/1.2.3.zip")
    assert d["version"] == "1.2.3"
    assert parse_lib_dep("-D FOO=1") is None
    e = parse_lib_dep("Wire")
    assert (e["name"], e["version"], e["pinned"]) == ("Wire", None, False)


def test_sbom_for_environment(tmp_path):
    from sdkclock.sbom import build, environments
    (tmp_path / "platformio.ini").write_text(
        "[common]\nlibs =\n  bblanchon/ArduinoJson @ 7.2.1\n  https://github.com/me/thing.git#abc123\n\n"
        "[env:board]\nplatform = espressif32 @ 6.11.0\nframework = arduino\nlib_deps = ${common.libs}\n  Wire\n")
    lib = tmp_path / "lib" / "mylib"
    lib.mkdir(parents=True)
    (lib / "library.properties").write_text("name=MyLib\nversion=0.3.0\n")
    envs = environments(tmp_path)
    assert [e[1] for e in envs] == ["env:board"]
    bom = build(tmp_path, *envs[0])
    names = [(c["name"], c.get("version")) for c in bom["components"]]
    assert ("platform-espressif32", "6.11.0") in names
    assert ("arduino-esp32", "2.0.17") in names and ("esp-idf", "4.4") in names
    assert ("ArduinoJson", "7.2.1") in names and ("thing", "abc123") in names
    assert ("Wire", None) in names and ("MyLib", "0.3.0") in names
    assert bom["specVersion"] == "1.6" and bom["metadata"]["component"]["name"] == "board"
    top = bom["dependencies"][0]
    assert top["ref"] == "product:board" and len(top["dependsOn"]) == len(bom["components"])


def test_sbom_cli_writes_directory(tmp_path, capsys):
    (tmp_path / "platformio.ini").write_text(
        "[env:a]\nplatform = espressif32@6.11.0\nframework = arduino\n\n[env:b]\nplatform = espressif32@6.11.0\n"
        "framework = espidf\n")
    out = tmp_path / "boms"
    assert main(["sbom", str(tmp_path), "-o", str(out)]) == 0
    assert sorted(p.name for p in out.iterdir()) == ["a.cdx.json", "b.cdx.json"]


def test_other_platforms_and_nested_vendored(tmp_path):
    from sdkclock.sbom import build, environments
    (tmp_path / "platformio.ini").write_text(
        "[env:nrf]\nplatform = nordicnrf52@10.6.0\nframework = arduino\nlib_extra_dirs = libs/extra\n")
    for p in ["lib/lib_basic/NeoPixelBus", "libs/extra/Foo"]:
        (tmp_path / p).mkdir(parents=True)
        (tmp_path / p / "library.json").write_text(json.dumps({"name": p.split("/")[-1], "version": "1.0.0"}))
    bom = build(tmp_path, *environments(tmp_path)[0])
    got = {(c["name"], c.get("version")) for c in bom["components"]}
    assert ("platform-nordicnrf52", "10.6.0") in got
    assert ("NeoPixelBus", "1.0.0") in got and ("Foo", "1.0.0") in got


def test_sbom_cli_duplicate_env_names(tmp_path):
    for sub in ["", "examples/two"]:
        d = tmp_path / sub
        d.mkdir(parents=True, exist_ok=True)
        (d / "platformio.ini").write_text("[env:esp32dev]\nplatform = espressif32@6.11.0\nframework = arduino\n")
    out = tmp_path / "boms"
    assert main(["sbom", str(tmp_path), "-o", str(out)]) == 0
    assert sorted(p.name for p in out.iterdir()) == ["examples__two__esp32dev.cdx.json", "root__esp32dev.cdx.json"]
