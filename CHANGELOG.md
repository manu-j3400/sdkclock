# Changelog

## 0.2.0 (2026-12-14)

- Reads `platformio.ini`, including `extra_configs`, `extends` and `${section.key}` references, and maps PlatformIO and pioarduino platform releases through the Arduino-ESP32 core to its ESP-IDF series.
- Version ranges in manifests (`>=5.1`, `^6.13.0`) are reported as minimums, not pins.
- Zephyr fork tags such as `v4.1.0+zmk-fixes` count as the upstream release.

## 0.1.0 (2026-12-14)

- First version: ESP-IDF, Zephyr, nRF Connect SDK and Mbed TLS lifetimes, read from `sdkconfig`, `dependencies.lock`, `idf_component.yml`, `west.yml` and version headers.
