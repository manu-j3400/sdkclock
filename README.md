# sdkclock

Does the SDK under your firmware outlive the support period you promise?

From 11 December 2027 the EU Cyber Resilience Act (Art. 13(8)) requires a support period of at least five years for products with digital elements, with the end month and year shown at purchase. The SDKs most small hardware teams build on are maintained for much less: an ESP-IDF release gets 30 months, and a regular Zephyr release about a year. `sdkclock` reads the SDK versions a firmware repo already pins, looks up each one's published end of life, and tells you how much of your support period it leaves uncovered.

```
$ sdkclock path/to/zmk --market 2027-12
| SDK    | Version | Found in          | End of life | Status      | Months uncovered |
| Zephyr | 4.1.0   | app/west.yml:8    | -           | END OF LIFE | 73               |
```

The exit code is 1 when any pinned SDK has a gap or is already end of life, so it can gate CI.

## What it reads

| SDK | Files |
| --- | --- |
| ESP-IDF | `sdkconfig` (`CONFIG_IDF_INIT_VERSION`), `dependencies.lock`, `platformio.ini` (`framework-espidf`), `idf_component.yml` (a minimum, reported as such) |
| Zephyr | `west.yml` (fork tags like `v4.1.0+zmk-fixes` count as the upstream release), Zephyr's own `VERSION` file |
| nRF Connect SDK | `west.yml` |
| Mbed TLS | `build_info.h` / `version.h` |

## The lifetime table

Every date is in `sdkclock/data/*.json` with the vendor page it comes from and an as-of date. Release dates are the release tags in each vendor's repository.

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

- PlatformIO projects that pick a platform release instead of pinning `framework-espidf` (most Arduino-ESP32 projects) are not mapped to an IDF version yet.
- A vendor's policy can change, and some vendors sell extended support (Canonical for Zephyr, Silicon Labs SEMS). sdkclock reports published free support only.
- It states dates. Whether backporting fixes yourself satisfies Art. 13 is a legal question, and this is not legal advice.

## License

MIT
