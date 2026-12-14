import datetime as dt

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
