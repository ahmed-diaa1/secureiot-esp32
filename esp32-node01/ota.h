/*
 * Secure OTA
 * ----------
 * Flow (same as slide 8):
 *   1. the broker delivers a command with version, HTTPS URL and SHA-256
 *   2. we refuse anything that is not newer than the running version
 *   3. we download over HTTPS and check the server certificate against ca.crt
 *   4. the image is streamed into the inactive OTA slot while SHA-256 is computed
 *   5. hash mismatch  -> Update.abort(), nothing is installed
 *   6. success        -> boot into it and run a self-test; a failed self-test
 *                        switches the boot partition back (see the .ino file)
 */
#pragma once
#include <Arduino.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <Update.h>
#include <Preferences.h>
#include <esp_ota_ops.h>
#include <mbedtls/md.h>
#include "config.h"

typedef void (*OtaProgressCb)(const char* stage, int pct);

/* "1.2.3" -> 10203, good enough for ordering firmware versions */
static uint32_t versionCode(const char* v) {
  int a = 0, b = 0, c = 0;
  if (sscanf(v, "%d.%d.%d", &a, &b, &c) < 2) return 0;
  return (uint32_t)a * 10000u + (uint32_t)b * 100u + (uint32_t)c;
}

static void toHex(const uint8_t* in, size_t n, char* out) {
  static const char* hx = "0123456789abcdef";
  for (size_t i = 0; i < n; i++) {
    out[i * 2]     = hx[in[i] >> 4];
    out[i * 2 + 1] = hx[in[i] & 0x0F];
  }
  out[n * 2] = 0;
}

static bool sameHash(const char* a, const char* b) {
  if (!a || !b || strlen(a) != 64 || strlen(b) != 64) return false;
  for (int i = 0; i < 64; i++) {
    char x = a[i], y = b[i];
    if (x >= 'A' && x <= 'F') x += 32;
    if (y >= 'A' && y <= 'F') y += 32;
    if (x != y) return false;
  }
  return true;
}

/*
 * Returns true when the new image is written and ready to boot.
 * The caller stores the "pending self-test" flag and restarts.
 * On any failure the OTA slot is left untouched and `err` says why.
 */
inline bool otaInstall(const char* url, const char* version, const char* expectedSha,
                       const char* caCert, OtaProgressCb cb, String& err) {
  if (!url || !version || !expectedSha) { err = "missing-fields"; return false; }
  if (versionCode(version) <= versionCode(FW_VERSION)) { err = "not-newer"; return false; }
  if (strlen(expectedSha) != 64) { err = "bad-sha-format"; return false; }

  const esp_partition_t* running = esp_ota_get_running_partition();
  const esp_partition_t* target  = esp_ota_get_next_update_partition(NULL);
  if (!target) { err = "no-ota-partition"; return false; }
  Serial.printf("[ota] running %s, writing %s\n", running->label, target->label);

  WiFiClientSecure client;
  client.setCACert(caCert);           // <- a fake OTA server dies here
  client.setTimeout(OTA_HTTP_TIMEOUT);

  HTTPClient https;
  https.setTimeout(OTA_HTTP_TIMEOUT);
  https.setConnectTimeout(OTA_HTTP_TIMEOUT);
  if (!https.begin(client, url)) { err = "http-begin-failed"; return false; }

  cb("connecting", 0);
  int code = https.GET();
  if (code != HTTP_CODE_OK) {
    Serial.printf("[ota] GET %s -> %d\n", url, code);
    https.end();
    err = String("http-") + code;
    return false;
  }

  int total = https.getSize();         // -1 when the server uses chunked encoding
  Serial.printf("[ota] image size %d bytes\n", total);
  if (total > 0 && total < 100000) { https.end(); err = "image-too-small"; return false; }

  if (!Update.begin(total > 0 ? total : UPDATE_SIZE_UNKNOWN, U_FLASH)) {
    err = String("update-begin:") + Update.errorString();
    https.end();
    return false;
  }

  mbedtls_md_context_t md;
  mbedtls_md_init(&md);
  const mbedtls_md_info_t* info = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
  if (!info || mbedtls_md_setup(&md, info, 0) != 0 || mbedtls_md_starts(&md) != 0) {
    mbedtls_md_free(&md);
    Update.abort();
    https.end();
    err = "sha-init-failed";
    return false;
  }

  WiFiClient* stream = https.getStreamPtr();
  uint8_t buf[1024];
  size_t written = 0;
  int lastPct = -1;
  uint32_t lastData = millis();

  while (https.connected() && (total < 0 || (int)written < total)) {
    size_t avail = stream->available();
    if (!avail) {
      if (millis() - lastData > OTA_HTTP_TIMEOUT) { err = "download-timeout"; break; }
      delay(5);
      continue;
    }
    size_t n = stream->readBytes(buf, avail > sizeof(buf) ? sizeof(buf) : avail);
    if (!n) continue;
    lastData = millis();
    if (Update.write(buf, n) != n) { err = String("flash-write:") + Update.errorString(); break; }
    mbedtls_md_update(&md, buf, n);
    written += n;
    if (total > 0) {
      int pct = (int)((written * 100) / total);
      if (pct >= lastPct + 5) { lastPct = pct; cb("download", pct); }
    }
  }

  uint8_t digest[32];
  mbedtls_md_finish(&md, digest);
  mbedtls_md_free(&md);
  https.end();

  if (err.length()) { Update.abort(); return false; }

  char got[65];
  toHex(digest, sizeof(digest), got);
  if (!sameHash(got, expectedSha)) {
    Serial.printf("[ota] hash mismatch\n  expected %s\n  got      %s\n", expectedSha, got);
    Update.abort();                    // nothing is installed, old firmware keeps running
    err = "sha-mismatch";
    return false;
  }
  if (total > 0 && (int)written != total) { Update.abort(); err = "short-image"; return false; }

  if (!Update.end(true)) { err = String("update-end:") + Update.errorString(); return false; }
  cb("written", 100);
  Serial.println("[ota] image written and verified");
  return true;
}
