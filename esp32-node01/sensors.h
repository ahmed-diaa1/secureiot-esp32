/*
 * Sensor abstraction: one define in config.h switches DHT22 <-> BME280.
 * Both return temperature in Celsius and relative humidity in percent.
 */
#pragma once
#include <Arduino.h>
#include "config.h"

#if SENSOR_TYPE == SENSOR_DHT22

#include <DHT.h>
static DHT dht(PIN_DHT, DHT_MODEL);

inline const char* sensorName() { return "DHT22"; }
inline void sensorsBegin() { dht.begin(); }

inline bool sensorsRead(float& tempC, float& humPct) {
  float t = dht.readTemperature();
  float h = dht.readHumidity();
  if (isnan(t) || isnan(h)) return false;
  if (t < -40 || t > 80 || h < 0 || h > 100) return false;   // sanity check
  tempC = t;
  humPct = h;
  return true;
}

#elif SENSOR_TYPE == SENSOR_BME280

#include <Wire.h>
#include <Adafruit_BME280.h>
static Adafruit_BME280 bme;
static bool bmeOk = false;

inline const char* sensorName() { return "BME280"; }
inline void sensorsBegin() {
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  bmeOk = bme.begin(BME280_ADDR, &Wire);
  if (!bmeOk) bmeOk = bme.begin(0x77, &Wire);   // some modules strap the address high
  if (!bmeOk) Serial.println("[sensor] BME280 not found on I2C");
}

inline bool sensorsRead(float& tempC, float& humPct) {
  if (!bmeOk) return false;
  float t = bme.readTemperature();
  float h = bme.readHumidity();
  if (isnan(t) || isnan(h)) return false;
  tempC = t;
  humPct = h;
  return true;
}

#else
#error "SENSOR_TYPE must be SENSOR_DHT22 or SENSOR_BME280"
#endif
