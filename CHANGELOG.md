# Changelog

## 0.4.1 (2026-12-17)

- Fix installing from source (and so the GitHub Action, which installs from its own checkout): packages are now declared explicitly, so the `action/` folder no longer breaks setuptools' discovery. Use `@v0.4.1`; `v0.4.0` does not install.

## 0.4.0 (2026-12-17)

- GitHub Action ("Firmware CRA check"): runs pqcfit's post-quantum inventory, sdkclock's SDK lifetime check and the PlatformIO SBOMs in one step, with a job summary, a report artifact, optional SARIF upload and opt-in failure settings.

## 0.3.0 (2026-12-15)

- `sdkclock sbom`: CycloneDX 1.6 SBOMs for PlatformIO projects, one per environment, covering the platform, Arduino core, ESP-IDF, `lib_deps`, and vendored libraries (`lib/`, `lib_extra_dirs`), with package URLs.
- Any PlatformIO platform (nRF52, STM32, RP2040, forks) is named by its release.

## 0.2.0 (2026-12-14)

- Reads `platformio.ini`, including `extra_configs`, `extends` and `${section.key}` references, and maps PlatformIO and pioarduino platform releases through the Arduino-ESP32 core to its ESP-IDF series.
- Version ranges in manifests (`>=5.1`, `^6.13.0`) are reported as minimums, not pins.
- Zephyr fork tags such as `v4.1.0+zmk-fixes` count as the upstream release.

## 0.1.0 (2026-12-14)

- First version: ESP-IDF, Zephyr, nRF Connect SDK and Mbed TLS lifetimes, read from `sdkconfig`, `dependencies.lock`, `idf_component.yml`, `west.yml` and version headers.
