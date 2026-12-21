# SecureIoT — Phase 1

مشروع IoT آمن بالكامل: ESP32 بيقرا حرارة ورطوبة، بيبعتهم على MQTT، وبيتشغّل
منه ريلاي — كل ده فوق TLS بمصادقة متبادلة (mTLS)، مع ACL لكل جهاز، وتحديث
فيرموير آمن (OTA) بيتحقق من الـ SHA-256 وبيرجع لوحده لو النسخة الجديدة فشلت.

مبني على البرزنتيشن بتاع الفريق (12 سلايد)، ونفس المكوّنات اللي فيه بالحرف.
كله بيشتغل على ويندوز، من غير Docker ومن غير أي خدمة مدفوعة.

**اللي في إيدك فعلاً:** ESP32 DevKit V1 (Type-C) + DHT22 module MD-400 +
Relay MD-305 + بريدبورد + 2 LED و2 مقاومة. الـ BME280 اختياري (define واحد).

---

## 0) خريطة المشروع

```
secureiot/
├─ esp32-node01/            فيرموير ESP32 (Arduino IDE)
│   ├─ esp32-node01.ino     الملف الرئيسي
│   ├─ config.h             كل الإعدادات: واي فاي، IP، GPIO، ريلاي
│   ├─ sensors.h            DHT22 أو BME280
│   ├─ replay.h             حماية من إعادة الإرسال
│   ├─ ota.h                تنزيل + تحقق + تثبيت
│   └─ certs.h              بيتولّد من الشهادات (مش موجود في الأصل)
├─ broker/                  mosquitto.conf + acl.conf
├─ scripts/                 الشهادات، سيرفر OTA، مراقبة اللوج، ملفات .bat
├─ tools/                   أدوات بايثون: أوامر، replay، اختبارات هجوم
├─ nodered/                 secureiot-flow.json
├─ ota/                     manifest.json + مجلد الفيرموير
├─ tests/                   اختبارات آلية (من غير هاردوير)
└─ docs/                    الشرح ده + CODE_EXPLAINED + صورة التوصيلات + ATTACK-LAB + STRIDE
```

---

## 1) توصيل الدواير

الصورة الكاملة: `docs/wiring-diagram.png`

| المكوّن | طرف المكوّن | ESP32 |
|---|---|---|
| DHT22 MD-400 | VCC | 3V3 |
| DHT22 MD-400 | DATA | GPIO4 |
| DHT22 MD-400 | GND | GND |
| Relay MD-305 | VCC | VIN (5V) |
| Relay MD-305 | IN | GPIO26 |
| Relay MD-305 | GND | GND |
| الحمل | VIN → 330Ω → LED → NO → COM → GND | — |

موديول MD-400 فيه المقاومة مدمجة، فمش محتاج 10k خارجي.
**متوصّلش أي حاجة 220V على البريدبورد.**

### إزاي تتأكد إن الريلاي active-low ولا active-high

أغلب موديولات MD-305 بتشتغل لما IN يبقى LOW. عندك طريقتين:

1. من غير كود: وصّل VCC وGND بس، وبعدين المس سلك IN على GND — لو سمعت كليك
   يبقى active-low، وسيب `RELAY_ACTIVE_LOW 1` في `config.h`.
2. من الكود: لو الليد نوّر أول ما الجهاز قام (وإنت مش باعت أمر)، يبقى الموديول
   معكوس — غيّرها لـ `0` وارفع تاني.

---

## 2) تنصيب Arduino IDE

1. نزّل Arduino IDE 2.x.
2. `File → Preferences → Additional boards manager URLs` وحط:
```
https://espressif.github.io/arduino-esp32/package_esp32_index.json
```
3. `Tools → Board → Boards Manager` → دوّر على `esp32` → نزّل **esp32 by Espressif Systems** (النسخة اللي اتجربت: 4.0.0).
4. `Tools → Manage Libraries` ونزّل:
```
PubSubClient            (2.8)
ArduinoJson             (7.x)
DHT sensor library      (1.4.7)
Adafruit Unified Sensor (1.2.0)
```
   ولو هتستخدم BME280 كمان: `Adafruit BME280 Library` و `Adafruit BusIO`.

5. الإعدادات المهمة قبل الرفع:
```
Board            : ESP32 Dev Module
Partition Scheme : Minimal SPIFFS (1.9MB APP with OTA / 190KB SPIFFS)
Upload Speed     : 921600
```
**Partition Scheme مهم جداً** — من غيره مفيش slot تاني للـ OTA.

---

## 3) الشهادات (الـ CA والجهاز)

من فولدر المشروع في PowerShell:

```
powershell -ExecutionPolicy Bypass -File scripts\gen-certs.ps1 -BrokerIp 192.168.137.1
```
أو دبل كليك على `scripts\gen-certs.bat`.

بعدها:
```
python scripts\embed_certs.py --device esp32-node-01
```

الأول بيطلّع في `certs\`:
- `ca.crt` / `ca.key` — الـ CA بتاعك. **`ca.key` ميعملش share وميتحطش على جيت.**
- `server.crt` / `server.key` — هوية الـ broker وسيرفر الـ OTA.
- `dashboard.crt` / `.key` — هوية Node-RED.
- `esp32-node-01.crt` / `.key` — هوية الجهاز.

التاني بيحوّلهم لـ `esp32-node01/certs.h` عشان الفيرموير يشيلهم جوّاه.

> محتاج `openssl.exe`. لو مش عندك، نصّب Git for Windows (فيه openssl) أو
> `winget install --id ShiningLight.OpenSSL.Light`. السكريبت بيدوّر عليه لوحده.

---

## 4) الـ Broker (Mosquitto) على ويندوز

1. نزّل Mosquitto من mosquitto.org واعمله install.
2. افتح PowerShell كـ Administrator مرة واحدة واسمح للبورت في الفايروول:
```
netsh advfirewall firewall add rule name="SecureIoT MQTT TLS" dir=in action=allow protocol=TCP localport=8883
netsh advfirewall firewall add rule name="SecureIoT OTA HTTPS" dir=in action=allow protocol=TCP localport=8443
```
3. من فولدر المشروع:
```
scripts\run-broker.bat
```

الإعداد في `broker\mosquitto.conf`:
- listener واحد بس على 8883، **مفيش 1883 خالص**.
- `require_certificate true` — أي عميل من غير شهادة بيترفض في الـ handshake.
- `use_identity_as_username true` — الـ CN بتاع الشهادة هو اليوزر.
- `allow_anonymous false` + `acl_file`.

الـ ACL في `broker\acl.conf`: الجهاز بيكتب في الـ telemetry/state/status/ota
بتاعه بس، والداشبورد بيقرا كل الحساسات ويكتب أوامر.

---

## 5) إعداد الجهاز ورفع الفيرموير

افتح `esp32-node01\config.h` وغيّر:

```c
#define WIFI_SSID   "SecureIoT-Lab"     // اسم الهوتسبوت
#define WIFI_PASS   "ChangeMe12345"     // 8 حروف على الأقل
#define MQTT_HOST   "192.168.137.1"     // IP اللابتوب
```

طريقة الحصول على الـ IP: شغّل الموبايل هوتسبوت من اللابتوب
(`Settings → Network → Mobile hotspot`)، وويندوز بيدي اللابتوب `192.168.137.1`.
لو مختلف، اكتب `ipconfig` وخد الـ IPv4 بتاع الـ adapter.

وبعدين `Upload`. أول ما يقوم، افتح Serial Monitor على 115200 وده اللي المفروض تشوفه:

```
=== SecureIoT node esp32-node-01 fw 1.0.0 ===
[wifi] up, ip=192.168.137.42 rssi=-48
[time] epoch=1766...
[mqtt] connected over TLS
```

---

## 6) تجربة الأوامر من غير داشبورد

```
pip install -r tools\requirements.txt
python tools\send_command.py --state on
python tools\send_command.py --state toggle
python tools\send_command.py --cmd status
```

المتوقع: سطر `<- devices/esp32-node-01/state {"ok":true,...}` والريلاي يفتح/يقفل.

---

## 7) الـ Dashboard (Node-RED)

```
npm install -g --unsafe-perm node-red
cd %USERPROFILE%\.node-red
npm install node-red-dashboard
node-red
```
افتح `http://localhost:1880` → قائمة → `Import` → اختار `nodered\secureiot-flow.json` → `Deploy`.

قبل الـ Deploy، عدّل عقدتين:
- **SecureIoT broker (TLS 8883)**: الـ IP بتاع اللابتوب.
- **SecureIoT mTLS (dashboard cert)**: مسارات `dashboard.crt` و`dashboard.key` و`ca.crt` (مطلقة، مثلاً `C:\SecureIoT\certs\...`).

الداشبورد على `http://localhost:1880/ui` وفيه: جاج للحرارة، جاج للرطوبة،
جراف، سويتش للريلاي، وسطر بيعرض آخر رد من الجهاز. فيه كمان زر
**replay last command** بيبعت نفس الأمر مرتين — التاني بيترفض، وده عرض حي
لحماية الـ replay.

---

## 8) الـ OTA

1. غيّر `FW_VERSION` في `config.h` لـ `1.1.0`.
2. `Sketch → Export Compiled Binary`.
3. من فولدر المشروع:
```
python scripts\make_manifest.py --bin esp32-node01\build\esp32.esp32.esp32\esp32-node01.ino.bin --version 1.1.0
scripts\run-ota-server.bat
python tools\send_ota.py
```
الجهاز هينزّل من `https://192.168.137.1:8443`، يتأكد من شهادة السيرفر بالـ
`ca.crt`، يحسب SHA-256 وهو بينزّل، ويقارن. لو كل حاجة تمام بيعيد التشغيل على
الـ slot الجديد ويعمل self-test. لو فشل بيرجع للقديم.

التفاصيل والهجوم على الـ OTA في `docs/ATTACK-LAB.md`.

---

## 9) اختبارات الأمان

كل خطوات Wireshark والهجمات الخمسة والـ rollback في `docs/ATTACK-LAB.md`.
وممكن تشغّل الاختبارات الآلية من غير أي هاردوير:

```
python tests\run_tests.py
python tests\test_ota_server.py
```

---

## 10) إضافة جهاز تاني (esp32-node-02)

1. ```
   powershell -ExecutionPolicy Bypass -File scripts\gen-certs.ps1 -DeviceName esp32-node-02
   python scripts\embed_certs.py --device esp32-node-02 --out esp32-node02\certs.h
   ```
2. في `broker\acl.conf` انسخ بلوك الجهاز وغيّر الأرقام.
3. في `config.h`: `DEVICE_ID "esp32-node-02"` — ولازم يطابق الـ CN بالحرف.

---

## 11) لو حصلت مشكلة

| اللي بيحصل | السبب وال حل |
|---|---|
| `[mqtt] failed, state=-2` | الـ broker مش شغال، أو الفايروول قافل 8883 |
| `state=-4` أو `-5` | المصافحة فشلت: الشهادة مش من نفس الـ CA، أو الـ CN مش مطابق لـ `DEVICE_ID` |
| الـ broker بيرفض: `not authorised` | الـ ACL مش فيه `user` بالاسم ده بالظبط |
| `certs.h: No such file` | ما شغّلتش `embed_certs.py` |
| الكومبايل بيقول الحجم كبير | Partition Scheme مش `Minimal SPIFFS` |
| الريلاي شغال بالعكس | `RELAY_ACTIVE_LOW` غلط |
| `temp: null` | قراية الحساس فشلت: تأكد من GPIO4 والتوصيل و3V3 |
| الداشبورد مش بيدخل | مسارات الشهادات في عقدة الـ TLS غلط، أو الـ IP غلط |

---

## 12) إيه اللي اتجرب فعلاً وإيه اللي لسه

اتجرب على الكمبيوتر (مش على البورد):
- الكود بيتجمّع على esp32 core 4.0.0 بحجم 1,135,881 بايت (57% من الفلاش)،
  ونسخة BME280 كذلك.
- توليد الشهادات وسلسلة التحقق (`openssl verify`) وSANs.
- mTLS: عميل من غير شهادة بيترفض، وعميل بشهادة بيعدّي.
- ACL: النشر على topic جهاز تاني بيترفض.
- replay: نفس الأمر مرتين، التاني بيترفض.
- سيرفر OTA: الشهادة بتتحقق، والـ hash بيطابق، والملف المتلاعب فيه بيطلع hash مختلف.

اللي محتاج البورد نفسه:
- المصافحة الحقيقية مع mosquitto على ويندوز.
- قراية DHT22 الفعلية وسلوك الريلاي.
- الـ OTA الحقيقي والـ rollback على الجهاز.
- التقاط Wireshark على الشبكة.

---

## ملاحظات أمان

- `ca.key` و`*.key` ميعملوش commit. فيه `.gitignore` جاهز.
- الشهادات اللي في `certs\` على اللابتوب بتاعتك أنت؛ أي حد عنده `ca.key`
  يقدر يعمل شهادة جهاز ويخش. خليها على اللابتوب بس.
- المشروع ده ليه حدود: مفيش Secure Boot ولا Flash Encryption ولا توقيع للصور
  (مذكورين كـ stretch في البرزنتيشن). التفاصيل في `docs/STRIDE.md`.
