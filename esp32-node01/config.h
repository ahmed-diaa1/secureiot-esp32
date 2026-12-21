/*
 * SecureIoT - Phase 1  |  Node configuration
 * ------------------------------------------
 * Everything you normally change lives here. Nothing else in the sketch
 * needs editing when you move to another network or another device.
 *
 * Board   : ESP32 DevKit V1 (Type-C, 30-pin)
 * Sensor  : DHT22 module MD-400 (3 pins, pull-up already on the module)
 * Actuator: Relay module MD-305 (5 V, 1 channel, opto-isolated, usually ACTIVE-LOW)
 */
#pragma once

/* ---------------- identity ---------------- */
#define DEVICE_ID        "esp32-node-01"     // must equal the certificate CN
#define FW_VERSION       "1.0.0"             // shown in telemetry and used by OTA

/* ---------------- sensor ---------------- */
#define SENSOR_DHT22     1
#define SENSOR_BME280    2
#define SENSOR_TYPE      SENSOR_DHT22        // you have the DHT22 -> keep 1

#define PIN_DHT          4                   // DHT22 DATA -> GPIO4
#define DHT_MODEL        DHT22               // DHT11 / DHT21 / DHT22

/* BME280 only (optional, I2C) */
#define PIN_I2C_SDA      21
#define PIN_I2C_SCL      22
#define BME280_ADDR      0x76                // 0x76 or 0x77 depending on the module

/* ---------------- relay ---------------- */
#define PIN_RELAY        26                  // relay IN -> GPIO26
/*
 * MD-305 (and most blue relay boards) switch ON when IN is pulled LOW.
 * Set to 0 if your board is the opposite kind. README explains how to test it
 * in 30 seconds without a multimeter: power the board, listen for the click.
 */
#define RELAY_ACTIVE_LOW 1

/* ---------------- Wi-Fi ---------------- */
#define WIFI_SSID        "SecureIoT-Lab"     // laptop hotspot name
#define WIFI_PASS        "ChangeMe12345"     // hotspot password (WPA2, 8+ chars)
#define WIFI_TIMEOUT_MS  20000

/* ---------------- MQTT ---------------- */
#define MQTT_HOST        "192.168.137.1"     // laptop IP on its own hotspot
#define MQTT_PORT        8883                // TLS only; 1883 stays closed
#define MQTT_KEEPALIVE   20
#define MQTT_SOCKET_TIMEOUT_S 10
#define MQTT_BUFFER_SIZE 1024                // OTA command carries a long URL
#define TELEMETRY_MS     5000

/* ---------------- topics (must match broker/acl.conf) ---------------- */
#define TOPIC_TELEMETRY  "sensors/" DEVICE_ID "/telemetry"
#define TOPIC_CMD        "devices/" DEVICE_ID "/cmd"
#define TOPIC_STATE      "devices/" DEVICE_ID "/state"
#define TOPIC_STATUS     "devices/" DEVICE_ID "/status"
#define TOPIC_OTA        "devices/" DEVICE_ID "/ota"

/* ---------------- replay protection ---------------- */
/*
 * Every command carries "seq" (a counter) and "ts" (unix time).
 * A command is accepted only if seq is strictly greater than the last accepted
 * seq for this device (persisted in NVS) and ts is inside this window.
 */
#define CMD_MAX_SKEW_S   120

/* ---------------- OTA ---------------- */
#define OTA_SELF_TEST_MS 30000               // time allowed to prove the new image works
#define OTA_HTTP_TIMEOUT 15000
