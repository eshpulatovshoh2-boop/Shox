# Shox — Videolar Telegram boti

Raqam bo'yicha video yoki serial (10 dan 1000 tagacha qism) ko'rsatadigan bot.
Foydalanuvchi bot'ga raqam yuboradi — shu raqamga yuklangan video chiqadi.

## Funksiyalar

1. **Video yuklash** (admin) — raqam, nom, narx so'raladi, keyin video yuklanadi.
2. **Ro'yxat** — qaysi raqamda qanday video borligi (hamma uchun).
3. **Pullik video** — foydalanuvchiga karta ko'rsatiladi, chek yuboradi, admin tasdiqlaydi.
4. **Karta qo'shish** (admin) — to'lov kartalarini qo'shish va o'chirish.
5. **O'chirish** (admin) — butun raqamni yoki serialdan bitta qismni.
6. **Serial** — bitta raqamga 1000 tagacha video ketma-ket yuklanadi, qismlar tugmalarda chiqadi.

Foydalanuvchi: `101` — video/serial, `101 5` — serialning 5-qismi.

## Muhit o'zgaruvchilari

| Nom | Tavsif |
|---|---|
| `BOT_TOKEN` | @BotFather bergan token |
| `ADMIN_IDS` | Admin Telegram ID'lari, vergul bilan (ID ni botga `/id` yozib bilasiz) |
| `DB_PATH` | Baza fayli yo'li (Railway'da Volume ulab, masalan `/data/bot.db`) |

## Ishga tushirish

```
pip install -r requirements.txt
BOT_TOKEN=... ADMIN_IDS=123456789 python main.py
```
