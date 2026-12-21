# شرح الكود — SecureIoT Phase 1

الملف ده بيشرح كل سطر مهم في المشروع: الملف بيعمل إيه، الجزء ده ليه مكتوب
كده، وإيه اللي هيحصل لو اتشال. مكتوب لمستوى سنة تالتة: لازم تكون عارف C++
أساسي وPython أساسي، مش أكتر.

---

## الأول: رحلة الرسالة من الحساس للداشبورد

قبل أي كود، افهم الترتيب ده — لو حفظته، هتعرف تجاوب 70% من الأسئلة:

```
DHT22  →  GPIO4  →  ESP32 (كل 5 ثواني)
                        |
                        |  JSON فيه temp/hum/relay/seq/ts
                        v
              TLS 1.2 (شهادة الجهاز + التحقق من شهادة البروكر)
                        |
                        v
              Mosquitto على 8883
                        |
             ACL: هل esp32-node-01 مسموح يكتب sensors/esp32-node-01/telemetry؟
                        |
                        v
              Node-RED (شهادة dashboard) → جاج وجراف

والعكس: الداشبورد بيبعت أمر على devices/esp32-node-01/cmd
        → البروكر يتأكد إن dashboard مسموح يكتب في الـ topic ده
        → الجهاز يستقبل، يتأكد من seq/ts (مش replay)، ينفّذ، يرد على state
```

فكرة مهمة: **البروكر مش بيثق في حد.** كل واحد بيثبت هويته بشهادة، والبروكر
بيقرر من الـ CN بتاع الشهادة هو مسموح له يعمل إيه.

---

## 1) `esp32-node01/esp32-node01.ino` — الملف الرئيسي

### 1.1 الاستدعاءات (includes)

```cpp
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <PubSubClient.h>
#include <Preferences.h>
#include <ArduinoJson.h>
```

- `WiFiClientSecure` هو اللي بيعمل TLS. **مش** `WiFiClient` العادي.
- `PubSubClient` هو مكتبة MQTT، بس هو مش بيعرف TLS لوحده — بنمرّر له
  `tls` كـ transport.
- `Preferences` هي الـ NVS: ذاكرة صغيرة بتفضل محفوظة بعد ما الجهاز يطفي.
  بنستخدمها في حاجتين: آخر `seq` مقبول، ومكان الـ partition القديم.
- `ArduinoJson` لفك الأوامر.

**لو شيلت `Preferences`:** الـ counter هيبدأ من صفر كل restart، وده معناه إن
أي أمر قديم متسجل يقدر يتنفذ تاني — حماية الـ replay بتبقى مكسورة عملياً.

### 1.2 `relayApply(bool on)`

```cpp
int onLevel  = RELAY_ACTIVE_LOW ? LOW  : HIGH;
int offLevel = RELAY_ACTIVE_LOW ? HIGH : LOW;
digitalWrite(PIN_RELAY, on ? onLevel : offLevel);
```

بنفصل "المنطق" (الريلاي مفتوح/مقفول) عن "الكهربا" (HIGH/LOW) في متغيرين.
ليه؟ لأن الموديول ممكن يكون active-low. لو حطينا `HIGH` على طول، الكود هيبقى
غلط على أغلب الموديولات الصينية، وهتعدّل في كل مكان بيتكلم عن الريلاي.

**لو اتشال السطر بتاع `onLevel/offLevel`:** الريلاي هيشتغل بالعكس.

### 1.3 `publishTelemetry()`

بيبني JSON بـ `snprintf` مش بـ ArduinoJson. ليه؟

- البناء بـ `snprintf` أخف ومش بيحجز ذاكرة كل 5 ثواني (fragmentation على ESP32
  مشكلة حقيقية لو شغال أيام).
- بنستخدم `%.1f` عشان الحرارة تطلع `27.4` مش `27.4000001`.

الحقول: `device, seq, ts, temp, hum, relay, sensor, ver, rssi, uptime`.
`ver` مهم جداً لأنه اللي بيثبت في المناقشة إن الـ OTA نجح.
`rssi` و`uptime` مش مطلوبين في السلايد، بس بيفيدوا في التشخيص.

**لو القراية فشلت:** بنبعت `"temp": null` و`"error":"read-failed"` بدل ما
نبعت صفر — الصفر معناه "الحرارة صفر"، وده غلط. `null` معناه "مش عارف".

### 1.4 `onCommand()` — أهم دالة في المشروع

الترتيب هنا مقصود، ومينفعش يتغيّر:

```cpp
if (otaBusy) return;                                   // 1
if (len == 0 || len > 900) { ... }                     // 2
if (err) { publishState(false, "bad-json", -1); }      // 3
if (!doc["seq"].is<uint32_t>() || !doc["ts"].is<long>()) // 4
   { publishState(false, "missing-seq-ts", -1); return; }
const char* why = replayCheck(prefs, seq, ts);         // 5
if (why) { publishState(false, why, seq); return; }
```

1. `otaBusy`: إحنا جوه تحديث، مفيش وقت لأوامر تانية.
2. طول الرسالة: PubSubClient عنده buffer محدود (1024 هنا). رسالة أكبر = رسالة
   مشبوهة أو URL طويل جداً.
3. JSON غلط = مش أمر.
4. **قبل أي تنفيذ** لازم يكون فيه `seq` و`ts`. أمر من غيرهم بيترفض حتى لو
   جاي من الداشبورد — لأن ده معناه إن حد بيحاول يلعب.
5. `replayCheck` بترجع `nullptr` لو تمام، أو سبب الرفض.

بعد كده بنوزّع على الأوامر: `relay` و`ping` و`status` و`ota`.

**نقطة مهمة للدكتور:** الرد على كل أمر — سواء نجح أو فشل — بيروح على
`devices/esp32-node-01/state`. يعني مفيش أمر بيختفي في السكات، وده اللي
بيمنع "أنا ما وصلنيش".

### 1.5 `mqttConnect()`

```cpp
tls.setCACert(CA_CERT);            // بنتحقق من البروكر
tls.setCertificate(CLIENT_CERT);   // البروكر بيتحقق مننا
tls.setPrivateKey(CLIENT_KEY);
...
mqtt.connect(DEVICE_ID, TOPIC_STATUS, 1, true, "offline")
```

- أول تلاتة هما mTLS. **لو شيلت `setCACert`**: الجهاز هيقبل أي بروكر، وده
  بالظبط هجوم man-in-the-middle.
- **لو شيلت `setCertificate`/`setPrivateKey`**: البروكر هيرفض المصافحة،
  لأن `require_certificate true`.
- `mqtt.connect(...)` هنا مش بس بيربط: بيبعت Will message. الباراميترز:
  `(clientId, willTopic, willQos, willRetain, willMessage)`. الـ Will معناه
  لو الجهاز مات فجأة، البروكر يبعت `offline` من نفسه على `.../status`،
  فالداشبورد يبان له إن الجهاز فصل مش إنه بيسكت.
- `mqtt.subscribe(TOPIC_CMD, 1)` بـ QoS 1: على الأقل مرة. مقبول هنا لأن
  الـ replay protection بتفلتر التكرار.
- `mqtt.setBufferSize(1024)`: الافتراضي 256 بايت، وأمر الـ OTA فيه URL طويل
  + hash، فالافتراضي مش كفاية.

### 1.6 `runOta()`

```cpp
bool ok = otaInstall(url, version, sha, CA_CERT, otaProgress, err);
...
prefs.putUInt("prev_part", running->address);
prefs.putUChar("pending_test", 1);
ESP.restart();
```

قبل ما نعمل restart بنحفظ حاجتين في الـ NVS:
- `prev_part`: مكان الـ partition اللي إحنا شغالين منه دلوقتي (عشان نقدر
  نرجع له).
- `pending_test = 1`: علامة "الصورة الجديدة دي لسه متجربتش".

**لو اتشالت الحاجتين دول:** مفيش rollback، والجهاز هيفضل على صورة بايظة.

### 1.7 `selfTestNewImage()` و`rollbackToPrevious()`

```cpp
if (!wifiConnect(WIFI_TIMEOUT_MS)) { rollbackToPrevious(); return; }
...
if (mqttConnect()) { prefs.putUChar("pending_test", 0); ... return; }
```

الفكرة: الصورة الجديدة لازم تثبت إنها شغالة خلال 30 ثانية (واي فاي + MQTT).
لو ما قدرتش، بنغيّر الـ boot partition بــ`esp_ota_set_boot_partition()` ونعمل
restart، فتقوم النسخة القديمة.

`rollbackToPrevious()` بتدور على الـ partition بالعنوان المحفوظ:

```cpp
esp_partition_iterator_t it = esp_partition_find(ESP_PARTITION_TYPE_APP, ...);
while (it) { if (p->address == prevAddr) { target = p; break; } ... }
```

**ليه مش بنستخدم `esp_ota_mark_app_invalid_rollback_and_reboot()`؟** لأنها
محتاجة `CONFIG_APP_ROLLBACK_ENABLE` في الـ bootloader، وArduino-ESP32 مش
بيفعّلها افتراضياً. عملناها على مستوى التطبيق — أبطأ شوية في الكود لكن
مضمونة على أي إعداد.

### 1.8 `loop()`

```cpp
if (WiFi.status() != WL_CONNECTED) { ... return; }
if (!mqtt.connected()) { ... backoff ... return; }
mqtt.loop();
if (millis() - lastTelemetry >= TELEMETRY_MS) publishTelemetry();
```

- `mqtt.loop()` لازم تتنده باستمرار، هي اللي بتقرا الرسائل الجاية وتبعت
  الـ keepalive.
- الـ backoff: 2 ثانية، 4، 8… لحد 60. ليه؟ لو البروكر وقع، الجهاز مش بيغرق
  الشبكة بمحاولات كل جزء من الثانية.
- المقارنة بـ `millis() - last >= interval` مش `millis() >= next` عشان
  الـ overflow بعد 49 يوم.

---

## 2) `config.h` — كل اللي هتغيّره

| الثابت | معناه | هتغيّره امتى |
|---|---|---|
| `DEVICE_ID` | اسم الجهاز، **لازم يطابق CN الشهادة** | لما تضيف جهاز تاني |
| `FW_VERSION` | نسخة الفيرموير | قبل كل OTA |
| `SENSOR_TYPE` | `SENSOR_DHT22` أو `SENSOR_BME280` | لو جبت BME280 |
| `PIN_DHT` | GPIO4 | لو غيّرت التوصيل |
| `PIN_RELAY` | GPIO26 | لو غيّرت التوصيل |
| `RELAY_ACTIVE_LOW` | 1 لو IN=LOW بيشغّل | لو الريلاي بالعكس |
| `WIFI_SSID` / `WIFI_PASS` | شبكة اللابتوب | أول تشغيل |
| `MQTT_HOST` | IP اللابتوب | أول تشغيل / لو الشبكة اتغيرت |
| `MQTT_PORT` | 8883 | **متغيّرهاش** لـ 1883 |
| `CMD_MAX_SKEW_S` | نافذة الوقت للأوامر (120 ثانية) | لو النت بطيء جداً |
| `TELEMETRY_MS` | كل قد إيه يبعت قراية | للعرض |

**`DEVICE_ID` = CN الشهادة** دي نقطة بيسألوا عليها. البروكر بيستخدم الـ CN
كـ username، والـ ACL مكتوب فيه `user esp32-node-01`. لو الاسم مختلف،
الاتصال هيتم بنجاح (الشهادة سليمة) لكن كل publish هيترفض — وهتلاقي في لوج
البروكر `Denied PUBLISH`.

---

## 3) `sensors.h` — حساس واحد بواجهة واحدة

```cpp
inline bool sensorsRead(float& tempC, float& humPct)
```

الدالة بترجع `true/false` مش أرقام. ليه؟ عشان الفشل يبقى واضح. `isnan` check
لأن DHT22 بيرجع NaN لو القراية اتقطعت، و`if (t < -40 || t > 80)` حماية من
قراية سخيفة (حساس مش متوصل بيرجع 0 أو قيم عشوائية).

`#if SENSOR_TYPE == SENSOR_DHT22 ... #elif ... #else #error` — الـ `#error`
مهم: لو حد كتب رقم غلط، الكومبايلر يقف ويقول له، مش يبني نسخة مش شغالة.

**لو اتشال الـ `#if`:** هتحتاج تعدّل في `esp32-node01.ino` نفسه كل مرة
تغيّر الحساس، وده اللي عايزين نتجنبه.

---

## 4) `replay.h` — حماية من إعادة الإرسال

```cpp
if (seq == 0) return "missing-seq";
if (clockIsSet()) { if (skew > CMD_MAX_SKEW_S) return "stale-timestamp"; }
if (seq <= g_lastSeq) return "replay";
g_lastSeq = seq;
prefs.putULong("seq", seq);
```

تلات طبقات:

1. **`seq == 0`**: أمر من غير counter مش أمر.
2. **نافذة الوقت**: الأمر لازم يكون جوه ±120 ثانية. لو حد سجّل أمر من ساعة
   وأعاده، هيترفض. الشرط `clockIsSet()` لأن الجهاز قبل ما يجيب الوقت من
   NTP بيكون `time()` = 1970، ولو طبقنا النافذة ساعتها كنا هنرفض كل حاجة.
3. **الـ counter**: `seq` لازم يكون أكبر من آخر واحد. `<=` مش `<` — لأن
   إعادة نفس الرقم replay برضه.

`prefs.putULong` بتحفظ في الـ NVS، فلو الجهاز عمل restart، الـ counter مش
بيرجع صفر.

**ليه مش timestamp بس؟** لأن الوقت ممكن يتظبط غلط أو يتغيّر، والـ counter
مستحيل يلف لورا. الاتنين مع بعض بيغطوا نقاط ضعف بعض.

**الرد لما يترفض:** بنبعت `{"ok":false,"reason":"replay","last_seq":...}`
على `state`. الدكتور ممكن يسأل "إزاي عرفت إنها replay؟" — الرد: الرسالة
نفسها فيها السبب، ودي حاجة إحنا مصممينها عشان الـ demo.

---

## 5) `ota.h` — التحديث الآمن

### 5.1 التحقق قبل التنزيل

```cpp
if (versionCode(version) <= versionCode(FW_VERSION)) { err = "not-newer"; return false; }
if (strlen(expectedSha) != 64) { err = "bad-sha-format"; return false; }
```

`versionCode("1.2.3")` بترجع `10203` — مقارنة أرقام مش نصوص، عشان
`"1.10.0"` تبقى أكبر من `"1.9.0"` (لو قارنا نصوص كانت هتبقى أصغر).

### 5.2 التحقق من شهادة سيرفر الـ OTA

```cpp
client.setCACert(caCert);
```

نفس الـ CA بتاع البروكر. يعني لو حد حط سيرفر OTA بشهادة self-signed، الجهاز
هيرفض قبل ما ينزّل بايت واحد. **لو اتشال السطر ده:** أي سيرفر يقدر يبعت
فيرموير، والـ hash مش هينفع لأن المهاجم هيبعت الـ hash بتاع ملفه.

### 5.3 التنزيل والحساب في نفس الوقت

```cpp
mbedtls_md_update(&md, buf, n);
Update.write(buf, n);
```

بنحسب الـ hash على الأجزاء وإحنا بنكتبها في الفلاش. ليه؟ لأن صورة الفيرموير
~1.1 ميجا والـ RAM 320 كيلو — مستحيل نحتفظ بالملف كله في الذاكرة.

الكتابة بتروح للـ partition غير النشط (`esp_ota_get_next_update_partition`)،
فالنسخة الشغالة مش بتتلمس.

### 5.4 لو الـ hash غلط

```cpp
if (!sameHash(got, expectedSha)) { Update.abort(); err = "sha-mismatch"; return false; }
```

`Update.abort()` بيلغي الحجز، ومفيش أي تغيير في الـ boot. الجهاز يفضل شغال
على النسخة القديمة ويبعت الرفض للداشبورد.

**ملاحظة أمانة:** الـ SHA-256 بيمنع التلاعب في السكة وفي السيرفر، لكنه مش
توقيع رقمي. لو حد اخترق سيرفر الـ OTA نفسه، يقدر يقدّم صورة تانية بحشّها
الصحيح. الحل الحقيقي: توقيع الصورة بمفتاح خاص والتحقق بمفتاح عام جوه
الفيرموير — ده Phase 2.

---

## 6) `certs.h` — الشهادات جوّه الفيرموير

بيتولّد بأمر واحد، ومحتواه 3 نصوص PEM:

```cpp
static const char CA_CERT[] = R"CERT( ... )CERT";
```

`R"CERT(...)CERT"` هو raw string في C++ — بيخلي علامات `\n` والـ `-----BEGIN`
تفضل زي ما هي من غير escaping.

**ليه الشهادات جوه الكود مش على SPIFFS؟** لأن ده أبسط للطالب: مفيش filesystem
نعمل format، مفيش مسار غلط. العيب إن أي تغيير في الشهادة = إعادة كومبايل
ورفع. لمشروع 4 أجهزة ده مقبول.

**تحذير:** الملف ده فيه private key. ميعملش commit.

---

## 7) `broker/mosquitto.conf`

```
listener 8883 0.0.0.0
cafile   certs/ca.crt
certfile certs/server.crt
keyfile  certs/server.key
require_certificate true
use_identity_as_username true
allow_anonymous false
acl_file broker/acl.conf
```

- مفيش `listener 1883` خالص. في Mosquitto 2.x، البورت 1883 مش بيتفتح إلا لو
  كتبت له listener — فغيابه معناه إنه مقفول فعلاً، مش إننا سايبينه مفتوح
  ومتأملين محدش يستخدمه.
- `cafile` هنا معناه: "هتحقق من شهادات العملاء بالـ CA ده".
- `certfile`/`keyfile` = هوية البروكر نفسه.
- `require_certificate true` = من غير شهادة عميل، المصافحة بتفشل. مش
  "بيتصل وبيترفض بعدين" — بتفشل في TLS نفسه.
- `use_identity_as_username true` = الـ CN بقى username. عشان كده الـ ACL
  بيتكلم بـ `user esp32-node-01`.

## 8) `broker/acl.conf`

```
user esp32-node-01
topic write sensors/esp32-node-01/telemetry
topic read  devices/esp32-node-01/cmd
```

`write` = publish، `read` = subscribe. الجهاز مش قادر يقرا telemetry جهاز
تاني ولا يكتب أوامر لحد. الداشبورد ليه `devices/+/cmd` — الـ `+` بتغطي كل
الأجهزة، لأن الداشبورد لازم يتحكم في الكل.

**لو الـ ACL اتشال:** أي شهادة سليمة تقدر تتحكم في أي جهاز. المصادقة لوحدها
مش كفاية — دي الفكرة اللي اسمها least privilege.

---

## 9) السكريبتات

### `scripts/gen-certs.ps1`

- `openssl genrsa` = مفتاح خاص 2048 بت.
- `openssl req -x509 ... -addext "basicConstraints=critical,CA:TRUE"` = الـ CA.
  `critical` معناه إن أي برنامج بيتحقق لازم يحترم القيد ده.
- شهادة البروكر: `extendedKeyUsage=serverAuth` و`subjectAltName` فيها الـ IP
  والاسم. **الـ SAN هو اللي بيتحقق منه المتصفح/الجهاز، مش الـ CN** — عشان
  كده لازم الـ IP بتاع اللابتوب يكون موجود.
- شهادة الجهاز: `extendedKeyUsage=clientAuth` و`subjectAltName=DNS:esp32-node-01`.
- `-days 825` = الحد الأقصى اللي المتصفحات بتقبله (مش مهم هنا بس عادة كويسة).

لو عايز شهادة لجهاز تاني: نفس السكريبت بـ `-DeviceName esp32-node-02`، وهو
بيلاقي الـ CA موجود فيستخدمه بدل ما يعمل واحد جديد.

### `scripts/embed_certs.py`

بيقرا `certs/*.crt|key` ويكتب `esp32-node01/certs.h`. ليه سكريبت؟ عشان
تنسخ ولصق 3 نصوص طويلة باليد = خطأ مضمون.

### `scripts/make_manifest.py`

بيحسب `sha256` للـ bin، ينسخه لـ `ota/firmware/`، ويكتب `manifest.json`.
الـ hash ده هو اللي الجهاز هيقارن بيه. لو الملف اتغيّر بايت واحد، القيمة
بتتغير كلها — ودي فكرة الـ hash.

### `scripts/ota_server.py`

سيرفر HTTPS بسيط بـ Python. الشهادة والبروكر نفس الـ CA. الـ `--tamper`
بيقلب بايت في الملف وهو بيبعته (من غير ما يلمس الـ manifest) — ده بيمثل
مهاجم بيعدّل الصورة في السكة.

### `scripts/watch_broker_log.py`

بيقرا `logs\broker.log` سطر سطر (بيبدأ من آخر الملف عشان الهجمات القديمة
متبعتش تنبيه)، ولو لقى `not authorised` أو `OpenSSL Error` بيبعت رسالة
تيليجرام. فيه cooldown دقيقة عشان ما يغرقكش برسائل.

---

## 10) أدوات الاختبار والهجوم (`tools/`)

| الملف | بيعمل إيه |
|---|---|
| `mqtt_common.py` | بناء عميل TLS بالشهادة المطلوبة (من غير fallback لـ plaintext) |
| `send_command.py` | يبعت أمر عادي بـ seq/ts جديدين ويستنى الرد |
| `replay_command.py` | يبعت نفس الأمر مرتين ويقارن الردّين |
| `no_cert_connect.py` | يحاول يوصل من غير شهادة جهاز |
| `wrong_topic.py` | يحاول ينشر على topic جهاز تاني بشهادة الداشبورد |
| `plain_connect.py` | ينشر plaintext على 1883 (للمقارنة في Wireshark) |
| `send_ota.py` | يقرا الـ manifest ويبعت أمر الـ OTA |

في `mqtt_common.py`:

```python
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
ctx.minimum_version = ssl.TLSVersion.TLSv1_2
ctx.load_verify_locations(cafile=ca)
ctx.load_cert_chain(certfile=cert, keyfile=key)
```

`PROTOCOL_TLS_CLIENT` بيفعّل التحقق من الشهادة والـ hostname تلقائياً.
`minimum_version` بيمنع TLS 1.0/1.1 القديمة.

---

## 11) `tests/` — الاختبار من غير هاردوير

- `test_broker.py`: بروكر MQTT صغير (مش بديل لـ Mosquitto) بيطبق نفس
  السياسة: شهادة عميل إجبارية + CN كـ username + نفس الـ ACL.
- `device_sim.py`: بيمثل الجهاز، بنفس قواعد `replay.h` بالحرف، عشان تقدر
  تجرب الأوامر والـ replay قبل ما توصّل البورد.
- `run_tests.py`: بيشغّل كل ده ويتأكد من النتيجة.
- `test_ota_server.py`: بيتأكد إن السيرفر بيقدم الشهادة الصح وإن الـ hash
  بيطابق، وإن الملف المتلاعب فيه بيطلع hash مختلف.

---

## 12) الـ Node-RED flow

- عقدة `mqtt in` على `sensors/esp32-node-01/telemetry` → function بتفصل
  الحرارة والرطوبة → جاج وجراف.
- `ui_switch` → function بتبني الأمر:

```js
const now = Math.floor(Date.now() / 1000);
const body = { seq: now, ts: now, cmd: 'relay', state: msg.payload ? 1 : 0 };
```

استخدام الوقت كـ seq مقبول للداشبورد (مستخدم واحد، أمر كل كام ثانية).
لو كان فيه أكتر من مصدر أوامر، الأفضل counter مشترك أو `seq` من الباك إند.
- زر **replay last command** بياخد آخر payload من الـ flow context ويبعته
  تاني بالحرف → الجهاز يرد `replay`.
- عقدة الـ TLS فيها `dashboard.crt` — الداشبورد عميل زيه زي أي عميل، مش
  "مسموح له" بحكم إنه على نفس اللابتوب.

---

## 13) أسئلة الدكتور عن الكود (وردود مختصرة)

**س: ليه mTLS مش TLS عادي؟**
عشان TLS عادي بيأمّن القناة بس. mTLS بيخلي البروكر يتأكد مين الجهاز اللي
واقف على الباب. من غيرها، أي حد على الشبكة يقدر يبعت بيانات مكان الجهاز.

**س: ليه شهادة لكل جهاز مش شهادة واحدة للكل؟**
لو واحدة اتسرقت، كل الأجهزة بقت مكشوفة، ومش هتعرف مين اللي بعت. مع شهادة
لكل جهاز: الـ CN بيقول لك مين، والـ ACL بيحدد كل واحد يعمل إيه، وإلغاء جهاز
= تشيل شهادته بس.

**س: إيه اللي يمنع replay لو الرسالة مشفرة؟**
التشفير بيمنع القراءة في السكة. الـ replay بييجي من مصدر مسموح (شهادة
مسروقة، داشبورد مخترق، رسالة retained قديمة). عشان كده بنعمل counter + وقت
جوه الرسالة نفسها.

**س: ليه الـ counter في NVS مش في RAM؟**
عشان restart. لو في RAM بس، أي reboot بيصفّر التسلسل، وأي أمر قديم يرجع
يتنفذ.

**س: ليه ما تحطش الشهادات على SPIFFS؟**
ممكن، بس بيزوّد خطوات (رفع ملفات منفصل، مسارات، format). لمشروع بحجم ده،
تضمينها في الفيرموير أبسط وأقل عرضة للخطأ. العيب إن تغيير الشهادة = رفع
فيرموير جديد.

**س: ليه استخدمتوا `Update.abort()` مش تحذفوا الـ partition؟**
لأن الـ partition مش بتتغير إلا لما `Update.end()` تنجح. `abort()` بس
بيحرّر الحجز. النسخة الشغالة ما اتلمستش من الأساس.

**س: إزاي بتتأكدوا إن النسخة الجديدة شغالة؟**
`pending_test` في الـ NVS. الصورة الجديدة بتقوم، بتحاول توصل بالواي فاي
والبروكر خلال 30 ثانية. لو فشلت، بنغيّر الـ boot partition ونرجع.

**س: ليه الـ rollback مش من البوت لودر؟**
لأن Arduino-ESP32 مش بيفعّل `CONFIG_APP_ROLLBACK_ENABLE`. عملناها في
التطبيق. عيبها إن صورة بتعمل crash قبل كودنا مش هترجع لوحدها — وده مذكور
كحدود للمشروع.

**س: ليه بتستخدموا `snprintf` مش ArduinoJson في الإرسال؟**
أخف، ومفيش حجز ذاكرة متكرر. ArduinoJson بنستخدمها في الاستقبال لأنها بتفك
JSON معقد بأمان.

**س: إيه اللي يمنع جهاز إنه يقرا بيانات جهاز تاني؟**
الـ ACL. الجهاز مسموح له `read devices/<id>/cmd` بس. الـ subscribe على
`sensors/#` بيترفض.

**س: لو الجهاز فصل؟**
الـ Will message بتبعت `offline` (retained) على `.../status`، والـ loop
بيعيد الاتصال بـ backoff لحد 60 ثانية.

**س: ليه الـ keepalive 20 ثانية؟**
توازن: أقصر = اكتشاف أسرع للفصل وموبايل/شبكة أكتر؛ أطول = اكتشاف أبطأ.
20 ثانية معناها البروكر بيعتبره فاصل بعد ~30 ثانية.

**س: إيه الفرق بين 8883 و1883؟**
1883 = MQTT عادي، أي حد على الشبكة يقدر يقرا. 8883 = MQTT فوق TLS. في
مشروعنا 1883 مش موجود أصلاً على البروكر.

**س: ليه الـ OTA محتاج partition scheme مخصوص؟**
لأن التحديث بيتكتب في slot تاني غير اللي شغال، عشان لو فشل تفضل النسخة
القديمة سليمة. الـ scheme الافتراضي عنده app واحد بس.

**س: إزاي بتخلوا الجهاز يتحقق من البروكر مش العكس بس؟**
`setCACert(CA_CERT)` على الجهاز: لو البروكر قدّم شهادة مش موقعة من الـ CA
بتاعنا، المصافحة بتفشل من ناحية الجهاز. الاتجاهين شغالين.

**س: لو عايزين نضيف مستخدم بشري يتحكم؟**
يدخل بشهادة `dashboard` (أو شهادة ليه)، والـ ACL يحدد يكتب على
`devices/+/cmd` بس. مفيش يوزر/باسورد نصي في النظام كله.

---

## 14) لو الدكتور قال "وريني"

| الطلب | اعمل إيه |
|---|---|
| "وريني إن الشهادة مطلوبة" | `python tools\no_cert_connect.py` |
| "وريني إن الـ ACL شغال" | `python tools\wrong_topic.py` |
| "وريني الـ replay" | `python tools\replay_command.py` |
| "وريني الفرق بين TLS وplain" | Wireshark على 1883 ثم 8883 |
| "وريني الـ OTA بيفشل" | `scripts\run-ota-server.bat --tamper` + `python tools\send_ota.py` |
| "وريني الـ rollback" | نسخة بتفشل في الـ self-test → لوج `self-test failed -> booting ota_0 again` |
| "إزاي الجهاز بيتحقق من البروكر" | اقرا `setCACert` في `mqttConnect()` + جرّب سيرفر بشهادة غلط |
