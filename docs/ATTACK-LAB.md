# خطوات التجربة والهجوم — Attack Lab

الهدف: تثبت في المناقشة إنك مش بس "عملت TLS"، لكنك جرّبت تكسره وفشلت.
كل خطوة فيها: تعمل إيه، تشوف إيه، والنتيجة المتوقعة.

> قبل أي حاجة: شغّل الـ broker الآمن من فولدر المشروع
> ```
> scripts\run-broker.bat
> ```
> وافتح Wireshark على الواي فاي بتاع اللابتوب.

---

## 1) Plaintext مقابل TLS

**الهدف:** الفرق بين 1883 و8883 يبان بعينك في الـ capture.

1. شغّل الـ broker غير الآمن (للتجربة بس) في تيرمنال تاني:
   ```
   mosquitto_passwd -c broker\passwd.txt esp32
   mosquitto -c broker\lab-insecure-1883.conf -v
   ```
2. ابدأ تسجيل في Wireshark على الـ interface بتاع الهوتسبوت.
3. ابعت بيانات plaintext:
   ```
   python tools\plain_connect.py --host 192.168.137.1 --user esp32 --password iot1234 --seconds 20
   ```
4. في Wireshark اكتب الفلتر `tcp.port == 1883` واتبع stream.
   **هتشوف:** `CONNECT` وفيه اليوزر، و`PUBLISH sensors/esp32-node-01/telemetry`
   والـ JSON كامل `{"temp": 27.4 ...}`.
5. اقفل السيرفر ده، وشغّل الآمن، وابعت أمر من الداشبورد.
6. الفلتر `tcp.port == 8883` → **هتشوف:** `Client Hello`, `Server Hello`,
   `Certificate`, وبعدها `Application Data` مش مفهومة.

**اللي بتقوله في المناقشة:** نفس الرسالة بالظبط، الفرق إن كل حاجة بعد
الـ handshake بقت أرقام مش مقروءة.

---

## 2) اتصال من غير شهادة جهاز

```
python tools\no_cert_connect.py
```
**المتوقع:** `REFUSED` ورسالة `peer did not return a certificate`.
في لوج الـ broker هتلاقي سطر فشل مصافحة، والـ watcher هيبعت تنبيه تيليجرام.

---

## 3) النشر على topic جهاز تاني

```
python tools\wrong_topic.py
```
الداشبورد شغال بشهادة `dashboard`، مسموح له يكتب `devices/+/cmd` بس.
لما يحاول يكتب `sensors/esp32-node-02/telemetry`:
**المتوقع:** الـ broker يرفض ويقفل الاتصال (`DENY publish ... acl-denied`).

---

## 4) إعادة إرسال أمر (Replay)

```
python tools\replay_command.py --state toggle
```
**المتوقع:**
```
1) first send   -> {"seq": 1797..., "ts": 1797..., "cmd": "relay", "state": "toggle"}
   <- ... {"ok": true, "reason": "relay", ...}
2) replay, identical bytes -> نفس الرسالة بالحرف
   <- ... {"ok": false, "reason": "replay", ...}
```
السبب: الجهاز بيحتفظ بآخر `seq` مقبول في الـ NVS. أي رقم أصغر أو مساوي بيترفض،
وكمان `ts` لازم يكون جوه ±120 ثانية.

**سؤال الدكتور المتوقع:** "مهو لو مشفّر، المهاجم مش شايف الأمر عشان يبعته تاني!"
الرد: صح، والتشفير هو خط الدفاع الأول. الـ counter بيمنع الحالة التانية: عميل
مسموح له (شهادة مسروقة أو داشبورد مخترق) بيعيد نفس الأمر، وكمان بيمنع الرسائل
المحفوظة الـ retained إنها تتنفذ تاني بعد restart.

---

## 5) فيرموير متلاعب فيه

1. ابنِ نسخة جديدة وغيّر `FW_VERSION` لـ `1.1.0`، واعمل Export Compiled Binary.
2. ```
   python scripts\make_manifest.py --bin build\esp32.esp32.esp32\esp32-node01.ino.bin --version 1.1.0
   scripts\run-ota-server.bat
   python tools\send_ota.py
   ```
   **المتوقع:** الجهاز ينزّل، يتحقق، يعيد التشغيل، ويعمل self-test، ويبعت
   `ota-validated`.
3. اعمل نفس الحاجة بس بالـ tamper:
   ```
   scripts\run-ota-server.bat --tamper
   python tools\send_ota.py
   ```
   **المتوقع:** `{"stage":"rejected","reason":"sha-mismatch"}` والجهاز يفضل على
   النسخة القديمة. الصورة بتتكتب في الـ slot غير النشط، فلو الـ hash غلط
   بنعمل `Update.abort()` ومفيش أي تغيير.

### إضافة: سيرفر OTA بشهادة مش من الـ CA بتاعنا
لو حطيت شهادة self-signed مكان `certs\server.crt`، الجهاز هيرفض قبل ما ينزّل
أي بايت لأن `WiFiClientSecure` بيتحقق من `ca.crt`. ده بيثبت إن التحقق من
شهادة السيرفر مش كلام على الورق.

---

## 6) الـ rollback

1. ابني نسخة `1.1.0` فيها عيب مقصود: بعد الاتصال، خليها تعمل `ESP.restart()`
   كل 5 ثواني أو خليها تفشل في الاتصال بالـ broker.
2. ثبّتها. الجهاز هيقلع عليها، الـ self-test هيفشل خلال 30 ثانية، وبعدها
   بيرجع للـ partition القديمة لوحده ويطبع:
   ```
   [ota] self-test failed -> booting ota_0 again
   ```
3. تأكد من النسخة على `devices/esp32-node-01/telemetry` (`"ver"`).

**ملاحظة أمانة علمية:** Arduino-ESP32 مش بيفعّل `CONFIG_APP_ROLLBACK_ENABLE` في
الـ bootloader افتراضياً، عشان كده إحنا عاملين rollback على مستوى التطبيق:
بنحفظ الـ partition اللي جينا منه في NVS، ولو الـ self-test فشل بنعمل
`esp_ota_set_boot_partition()` ونعيد التشغيل. ده شغال ومُختبر، لكن لو الصورة
الجديدة بتعمل crash قبل ما توصل للكود بتاعنا، البوت لودر مش هيرجع لوحده.
الحل الكامل في Phase 2: تفعيل rollback في الـ bootloader أو Secure Boot.

---

## 7) الـ alert على تيليجرام

```
python scripts\watch_broker_log.py --log logs\broker.log --token <BOT_TOKEN> --chat-id <CHAT_ID>
```
وبعدها جرّب خطوة 2 أو 3. هتلاقي رسالة فيها سبب الرفض والساعة.
الـ script بيعمل cooldown دقيقة لكل نوع تنبيه عشان ما يزعجكش.
