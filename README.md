# Shox — Videolar Telegram boti

Raqam bo'yicha video yoki serial (10 dan 1000 tagacha qism) ko'rsatadigan bot.
Foydalanuvchi bot'ga raqam yuboradi — shu raqamga yuklangan video chiqadi.

## Funksiyalar

1. **Video yuklash** (admin) — raqam, nom, narx va serial rasmi (poster) so'raladi, keyin videolar yuklanadi.
2. **Ro'yxat** — qaysi raqamda qanday video borligi (hamma uchun).
3. **Pullik video** — foydalanuvchiga karta ko'rsatiladi, chek yuboradi, admin tasdiqlaydi.
4. **Karta qo'shish** (admin) — to'lov kartalarini qo'shish va o'chirish.
5. **O'chirish** (admin) — butun raqamni yoki serialdan bitta qismni.
6. **Serial** — bitta raqamga 1000 tagacha video ketma-ket yuklanadi, tomoshabinga rasm va uning tagida qismlar tugmalari chiqadi. Qismlar 25 tadan bo'limlarga bo'linadi; 25-qism tanlansa, keyingi 25 talik bo'lim o'zi ochiladi.

Foydalanuvchi: `101` — video/serial, `101 5` — serialning 5-qismi.

## Muhit o'zgaruvchilari

| Nom | Tavsif |
|---|---|
| `BOT_TOKEN` | @BotFather bergan token |
| `ADMIN_IDS` | Admin Telegram ID'lari, vergul bilan (ID ni botga `/id` yozib bilasiz) |
| `MONGODB_URI` | MongoDB ulanish manzili (masalan Atlas'dan: `mongodb+srv://...`) |
| `MONGODB_DB` | Ixtiyoriy: baza nomi (URI ichida bo'lmasa; standart `shox_video_bot`) |

## Ishga tushirish

```
pip install -r requirements.txt
BOT_TOKEN=... ADMIN_IDS=123456789 MONGODB_URI=... python main.py
```
