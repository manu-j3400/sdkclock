# sdkclock

Does the SDK under your firmware outlive the support period you promise?

From 11 December 2027 the EU Cyber Resilience Act (Art. 13(8)) requires a support period of at least five years for products with digital elements, with the end month and year shown at purchase. The SDKs most small hardware teams build on are maintained for much less: an ESP-IDF release gets 30 months, and a regular Zephyr release about a year. `sdkclock` reads the SDK versions a firmware repo already pins, looks up each one's published end of life, and tells you how much of your support period it leaves uncovered.

```
$ sdkclock path/to/zmk --market 2027-12
| SDK    | Version | Found in          | End of life | Status      | Months uncovered |
| Zephyr | 4.1.0   | app/west.yml:8    | -           | END OF LIFE | 73               |
```

The exit code is 1 when any pinned SDK has a gap or is already end of life, so it can gate CI.

## SBOMs for PlatformIO projects

The CRA also requires a software bill of materials "in a commonly used and machine-readable format covering at the very least the top-level dependencies" (Annex I, Part II (1)), kept in the technical documentation from 11 December 2027. ESP-IDF (`idf.py sbom-create`) and Zephyr (`west spdx`) can make one; PlatformIO and the Arduino toolchain cannot. `sdkclock sbom` writes a CycloneDX 1.6 SBOM for each PlatformIO environment:

```
$ sdkclock sbom path/to/project --list          # environments found
$ sdkclock sbom path/to/project --env esp32dev  # one SBOM to stdout
$ sdkclock sbom path/to/project -o sbom/        # one file per environment
```

Each SBOM lists the platform release, the Arduino-ESP32 core and ESP-IDF it resolves to, every `lib_deps` entry (registry libraries, git URLs with their commit or tag, archives), and libraries vendored under `lib/` or `lib_extra_dirs`. Every component hangs directly off the product, which is the top-level dependency list Annex I asks for, and carries properties for where it was declared, the requirement as written, and whether it is pinned.

Package URLs: GitHub dependencies and platforms get `pkg:github/...`. PlatformIO registry libraries get `pkg:generic/platformio/<owner>/<name>@<version>`, because `platformio` is only a candidate type in the purl spec. A range such as `~1.4.0` is recorded with its base version and `sdkclock:pinned=false`; build the project and read `.pio/libdeps` if you need the version that was actually resolved.

To be alerted when a component is actively exploited (the CRA's 24-hour reporting duty, in force since 11 September 2026), upload the SBOM to [OWASP Dependency-Track](https://dependencytrack.org) 5.1 or later, which mirrors the CISA and EU known-exploited catalogs by default.

Run on 1,036 environments across MeshCore, WLED, OpenMQTTGateway, ESPHome and Tasmota, every SBOM passed strict CycloneDX 1.6 schema validation.

## What it reads

| SDK | Files |
| --- | --- |
| ESP-IDF | `sdkconfig` (`CONFIG_IDF_INIT_VERSION`), `dependencies.lock`, `idf_component.yml` (a minimum, reported as such) |
| ESP-IDF via PlatformIO | `platformio.ini` and its `extra_configs`: the `platform` release (PlatformIO or pioarduino), `${section.key}` references, `extends`, and `platform_packages` pins. For Arduino projects it follows the platform to the Arduino-ESP32 core and the core to the ESP-IDF it is built on |
| Zephyr | `west.yml` (fork tags like `v4.1.0+zmk-fixes` count as the upstream release), Zephyr's own `VERSION` file |
| nRF Connect SDK | `west.yml` |
| Mbed TLS | `build_info.h` / `version.h` |

## GitHub Action

One step runs three checks on every push and puts the results in the job summary and a `firmware-cra-check` artifact:

1. **Quantum-vulnerable cryptography** with [pqcfit](https://github.com/manu-j3400/pqcfit): where the firmware uses RSA, ECDSA, ECDH, TLS and similar, whether the post-quantum replacement fits the chip, a CycloneDX CBOM, and SARIF for code scanning.
2. **SDK end of life vs your support period** (sdkclock), when you give a market date.
3. **CycloneDX SBOMs** for each PlatformIO environment.

```yaml
name: Firmware CRA check
on: [push, pull_request]

jobs:
  cra:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      security-events: write   # only needed with upload-sarif: true
    steps:
      - uses: actions/checkout@v4
      - uses: manu-j3400/sdkclock@v0.4.1
        with:
          market: "2027-12"        # first placed on the EU market; omit to skip the lifetime check
          support-years: 5
          chip: esp32s3            # optional: pqcfit detects it otherwise
          fail-on-pqc: never       # or: blocked, broken
          fail-on-sdk-gap: false   # true fails the job on an end-of-life SDK
          upload-sarif: false      # true sends pqcfit findings to code scanning
```

Outputs: `report-dir`, `pqcfit-exit`, `sdkclock-exit`, `sbom-count`. By default nothing fails the job; turn on `fail-on-pqc` or `fail-on-sdk-gap` once you have triaged the first report.

## On real projects

Run on public firmware with a December 2027 launch and a five-year period (support owed to December 2032), as of 14 December 2026:

| Project | Builds on | Result |
| --- | --- | --- |
| ZMK | Zephyr 4.1 (`v4.1.0+zmk-fixes`) | already end of life |
| MeshCore | PlatformIO espressif32 6.11.0 -> Arduino-ESP32 2.0.17 -> ESP-IDF 4.4 | end of life since July 2024 |
| OpenMQTTGateway | espressif32 6.10.0 (IDF 4.4) for some boards, pioarduino 55.03.39 (IDF 5.5) for others | end of life / 60 months uncovered |
| WLED | pioarduino 55.03.37 -> ESP-IDF 5.5 | ends January 2028: 60 months uncovered |
| ESPHome | ESP-IDF 6.1.1 | ends February 2029: 47 months uncovered |

Every PlatformIO `espressif32` release from 6.0 to 6.13 ships an Arduino-ESP32 2.0.x core, built on ESP-IDF 4.4, which reached end of life in July 2024.

## The lifetime table

Every date is in `sdkclock/data/*.json` with the vendor page it comes from and an as-of date. Release dates are the release tags in each vendor's repository. The PlatformIO mapping (`data/platformio-espressif32.json`) is generated by `tools/build_platformio_map.py` from `platform.json` at every release tag of the PlatformIO and pioarduino platforms, and from the package index at every Arduino-ESP32 tag.

| SDK | Policy (as of 2026-12-14) |
| --- | --- |
| ESP-IDF | 30 months per release: 12 in service, 18 for high-severity and security fixes |
| Zephyr | LTS about 5 years (3.7 LTS to 2029-07-27); regular releases about 1 year |
| nRF Connect SDK | LTS from v3.4.0: at least 5 years; no end of life published for other releases |
| Mbed TLS | LTS branches 3 years (3.6 to March 2027, 4.1 to March 2029); other versions unsupported |

Corrections and new SDKs are welcome: one JSON file each, with a source link for every date.

## Usage

```
pip install sdkclock
sdkclock PATH --market YYYY-MM [--years 5] [--format md|json]
```

`--market` is the month the product is first placed on the EU market. The support end is that month plus `--years`, rounded to the end of the month.

## Limits

- An unpinned `platform = espressif32` means "latest at build time" and is not reported. Forks such as Tasmota's platform are not mapped.
- Libraries (MCUboot, ArduinoIoTCloud) don't pin an SDK, so there is nothing to report; the product that uses them does.
- SBOMs list declared dependencies. Vendored libraries are listed whether or not PlatformIO's dependency finder links them into a given build (`sdkclock:linked=unknown`), and transitive dependencies of registry libraries are not resolved.
- A vendor's policy can change, and some vendors sell extended support (Canonical for Zephyr, Silicon Labs SEMS). sdkclock reports published free support only.
- It states dates. Whether backporting fixes yourself satisfies Art. 13 is a legal question, and this is not legal advice.

## License

MIT
