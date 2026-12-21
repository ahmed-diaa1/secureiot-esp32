/*
 * Replay protection
 * -----------------
 * Two independent checks on every command:
 *   1. timestamp window  -> a capture from an hour ago is useless
 *   2. monotonic counter -> the very same frame re-sent twice is useless
 * The counter is stored in NVS so a reboot does not reset it to zero.
 */
#pragma once
#include <Arduino.h>
#include <Preferences.h>
#include <time.h>
#include "config.h"

static uint32_t g_lastSeq = 0;

inline bool clockIsSet() {
  return time(nullptr) > 1700000000;   // 2023-11-14, i.e. NTP has answered
}

inline void replayLoad(Preferences& prefs) {
  g_lastSeq = prefs.getULong("seq", 0);
}

inline uint32_t replayLastSeq() { return g_lastSeq; }

/*
 * Returns nullptr when the command may run, or a short reason string when it
 * must be dropped. The reason is published back on the state topic so the
 * dashboard (and the report) can show why a replay failed.
 */
inline const char* replayCheck(Preferences& prefs, uint32_t seq, long ts) {
  if (seq == 0) return "missing-seq";
  if (clockIsSet()) {
    long now = (long)time(nullptr);
    long skew = now > ts ? now - ts : ts - now;
    if (skew > CMD_MAX_SKEW_S) return "stale-timestamp";
  }
  if (seq <= g_lastSeq) return "replay";
  g_lastSeq = seq;
  prefs.putULong("seq", seq);        // survive reboot
  return nullptr;
}
