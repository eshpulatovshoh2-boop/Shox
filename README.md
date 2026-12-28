# Shox — Anime Telegram boti

Raqam bo'yicha video yoki serial ko'rsatadigan bot. Tomoshabin botga raqam yuboradi — shu raqamga
yuklangan anime chiqadi. Obunali animelar pulli tarif (masalan 7 kun — 10 000 so'm) bilan ochiladi.

## Admin tugmalari

| Tugma | Vazifasi |
|---|---|
| 🎬 Video yuklash | Bitta video: raqam, nom, bepul/obuna, video |
| 🎞 Serial yuklash | Serial: raqam, nom, bepul/obuna, rasm (poster), qismlar (1000 tagacha) |
| ➕ Qism qo'shish | Mavjud serialga yangi qismlar (va rasmni almashtirish) |
| 📋 Ro'yxat | Qaysi raqamda nima borligi |
| 💰 Tariflar | Obuna tariflarini qo'shish/o'chirish (masalan `7 10000`) |
| 💳 Karta qo'shish / 🗂 Kartalar | To'lov kartalari |
| 🗑 O'chirish | Butun raqamni yoki serialdan bitta qismni |
| 📊 Statistika | Foydalanuvchilar, faol obunachilar, videolar soni |
| 🔔 Xabarnoma | Tomoshabin botga kirganda yoki anime ochmoqchi bo'lganda adminga ism bilan xabar (yoqish/o'chirish) |

## Tomoshabin uchun

- 📋 Ro'yxat: barcha animelar raqami bilan, 30 tadan sahifalarda (◀ Oldingi / Keyingi ▶).
- Nom yozsa, bot qidiradi (nomning bir qismi ham bo'ladi, katta-kichik harf farqsiz).
- Raqam yuboradi (`101`): video yoki serial rasmi va tagida qismlar (25 tadan bo'limlarda; 25-qism
  tanlansa keyingi 25 talik bo'lim ochiladi). `101 5` — serialning 5-qismi.
- Obunali anime ochilmasa tariflar chiqadi → tanlaydi → kartaga pul tashlaydi → chek yuboradi →
  admin tasdiqlaydi → obuna shu kunlarga ochiladi. Faol obunaga qayta to'lansa, kunlar ustiga qo'shiladi.
- 💎 Obuna tugmasi: obuna holati va tariflar.

## Muhit o'zgaruvchilari

| Nom | Tavsif |
|---|---|
| `BOT_TOKEN` | @BotFather bergan token |
| `ADMIN_IDS` | Admin Telegram ID'lari, vergul bilan (ID ni botga `/id` yozib bilasiz) |
| `MONGODB_URI` | MongoDB ulanish manzili |
| `MONGODB_DB` | Ixtiyoriy: baza nomi (URI ichida bo'lmasa; standart `shox_video_bot`) |

## Ishga tushirish

```
pip install -r requirements.txt
BOT_TOKEN=... ADMIN_IDS=123456789 MONGODB_URI=... python main.py
```
