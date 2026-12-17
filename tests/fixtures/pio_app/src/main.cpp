// Test fixture for the Firmware CRA check action: one quantum-vulnerable use.
#include <Arduino.h>
#include <mbedtls/ecdsa.h>

void setup() {
  mbedtls_ecdsa_context ctx;
  mbedtls_ecdsa_init(&ctx);
}

void loop() {}
