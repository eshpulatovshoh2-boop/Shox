import html
import logging
import math
import os
import sys
import time
from datetime import datetime, timedelta, timezone

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    Update,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    TypeHandler,
    filters,
)

import db

logging.basicConfig(
    format="%(asctime)s %(levelname)s: %(message)s", level=logging.INFO
)
logging.getLogger("httpx").setLevel(logging.WARNING)  # tokenni loglarda yashiradi
log = logging.getLogger("video-bot")

UZ = timezone(timedelta(hours=5))  # O'zbekiston vaqti

ADMIN_IDS = {
    int(x)
    for x in os.environ.get("ADMIN_IDS", "").replace(" ", "").split(",")
    if x.isdigit()
}

# --- tugmalar
BTN_VIDEO = "🎬 Video yuklash"
BTN_SERIAL = "🎞 Serial yuklash"
BTN_ADD_EP = "➕ Qism qo'shish"
BTN_LIST = "📋 Ro'yxat"
BTN_SUB = "💎 Obuna"
BTN_PLANS = "💰 Tariflar"
BTN_ADD_CARD = "💳 Karta qo'shish"
BTN_CARDS = "🗂 Kartalar"
BTN_DELETE = "🗑 O'chirish"
BTN_STATS = "📊 Statistika"
BTN_NOTIFY = "🔔 Xabarnoma"
BTN_DONE = "✅ Tayyor"
ADMIN_BUTTONS = {BTN_VIDEO, BTN_SERIAL, BTN_ADD_EP, BTN_PLANS,
                 BTN_ADD_CARD, BTN_CARDS, BTN_DELETE, BTN_STATS, BTN_NOTIFY}
ADMIN_STATES = {"up_number", "up_name", "up_paid", "up_poster", "up_video",
                "plan_add", "card_add", "del_number", "del_part"}

PER_PAGE = 25  # bir bo'limda nechta qism tugmasi


# ------------------------------------------------------------------ yordamchilar
def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS


def money(n: int) -> str:
    return f"{n:,}".replace(",", " ") + " so'm"


def period(days: int) -> str:
    return {30: "1 oy", 90: "3 oy", 365: "1 yil"}.get(days, f"{days} kun")


def fmt_dt(ts: int) -> str:
    return datetime.fromtimestamp(ts, UZ).strftime("%d.%m.%Y %H:%M")


def menu(uid: int) -> ReplyKeyboardMarkup:
    if is_admin(uid):
        rows = [
            [BTN_VIDEO, BTN_SERIAL],
            [BTN_ADD_EP, BTN_LIST],
            [BTN_PLANS, BTN_CARDS],
            [BTN_ADD_CARD, BTN_DELETE],
            [BTN_STATS, BTN_NOTIFY],
        ]
    else:
        rows = [[BTN_LIST, BTN_SUB]]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


UPLOAD_MENU = ReplyKeyboardMarkup([[BTN_DONE]], resize_keyboard=True)

SERIAL_VIDEO_PROMPT = (
    "Endi qismlarni yuklang. Videolarni ketma-ket yuboring (10 tadan 1000 tagacha), "
    "har biri keyingi qism bo'ladi.\n"
    "Tugagach ✅ Tayyor tugmasini bosing."
)
VIDEO_PROMPT = "Endi videoni yuboring."


NOTIFY_COOLDOWN = 30 * 60  # bir odam bir animeda adminni 30 daqiqada bir martadan ko'p bezovta qilmaydi
_notified: dict = {}


def user_mention(user) -> str:
    """Bosiladigan ism (profilga olib boradi), @username va ID."""
    name = html.escape(user.full_name or "Noma'lum")
    text = f'<a href="tg://user?id={user.id}">{name}</a>'
    if user.username:
        text += f" (@{html.escape(user.username)})"
    return text + f", id <code>{user.id}</code>"


async def notify_admins(context, text: str, key=None) -> None:
    if not ADMIN_IDS or not db.get_setting("notify", True):
        return
    now = time.time()
    if key is not None:
        if now - _notified.get(key, 0) < NOTIFY_COOLDOWN:
            return
        if len(_notified) > 5000:
            _notified.clear()
        _notified[key] = now
    for admin in ADMIN_IDS:
        try:
            await context.bot.send_message(admin, text, parse_mode=ParseMode.HTML)
        except Exception:
            log.exception("Adminga xabar yuborib bo'lmadi: %s", admin)


async def notify_view(context, user, t, allowed: bool) -> None:
    """Tomoshabin anime ochmoqchi bo'lganda adminga xabar yuboradi."""
    if is_admin(user.id):
        return
    kind = f"serial, {t['count']} qism" if t["kind"] == "serial" else "video"
    status = "✅ ochildi" if allowed else "💎 obuna kerak — tariflar ko'rsatildi"
    await notify_admins(
        context,
        f"👤 {user_mention(user)} botdan foydalanmoqda\n"
        f"🎬 Ko'rmoqchi: {t['number']} — {html.escape(t['name'])} ({kind})\n"
        f"{status}\n🕐 {fmt_dt(int(time.time()))}",
        key=(user.id, t["number"]),
    )


def can_watch(uid: int, t) -> bool:
    return (not t["paid"]) or is_admin(uid) or db.has_subscription(uid)


def episodes_keyboard(number: str, count: int, page: int) -> InlineKeyboardMarkup:
    pages = (count + PER_PAGE - 1) // PER_PAGE
    page = max(0, min(page, pages - 1))
    start = page * PER_PAGE + 1
    end = min(start + PER_PAGE - 1, count)

    rows, row = [], []
    for i in range(start, end + 1):
        row.append(InlineKeyboardButton(str(i), callback_data=f"ep:{number}:{i}"))
        if len(row) == 5:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    if pages > 1:
        nav = []
        if page > 0:
            ps = (page - 1) * PER_PAGE + 1
            nav.append(InlineKeyboardButton(
                f"◀ {ps}–{page * PER_PAGE}", callback_data=f"pg:{number}:{page - 1}"))
        nav.append(InlineKeyboardButton(f"{page + 1}/{pages}", callback_data="noop"))
        if page < pages - 1:
            ns = (page + 1) * PER_PAGE + 1
            ne = min((page + 2) * PER_PAGE, count)
            nav.append(InlineKeyboardButton(
                f"{ns}–{ne} ▶", callback_data=f"pg:{number}:{page + 1}"))
        rows.append(nav)
    return InlineKeyboardMarkup(rows)


def plans_keyboard(plans, number: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            f"{period(p['days'])} — {money(p['price'])}",
            callback_data=f"plan:{p['id']}:{number}")]
        for p in plans
    ])


async def send_episode(bot, chat_id: int, t, ep: int) -> None:
    e = db.get_episode(t["number"], ep)
    if e is None:
        await bot.send_message(chat_id, "Bunday qism topilmadi.")
        return
    caption = f"{t['number']} — {t['name']}"
    if t["kind"] == "serial":
        caption += f" — {ep}-qism"
    protect = t["paid"]  # obunali videoni forward qilib bo'lmaydi
    if e["kind"] == "document":
        await bot.send_document(chat_id, e["file_id"], caption=caption,
                                protect_content=protect)
    else:
        await bot.send_video(chat_id, e["file_id"], caption=caption,
                             protect_content=protect)


async def deliver(bot, chat_id: int, t, ep: int | None = None) -> None:
    """Raqam bo'yicha videoni (yoki serialning rasmi va qismlar tugmalarini) yuboradi."""
    if t["kind"] == "video":
        await send_episode(bot, chat_id, t, 1)
        return

    count = t["count"]
    if ep is not None:
        if not 1 <= ep <= count:
            await bot.send_message(chat_id, f"Bunday qism yo'q. Qismlar: 1 dan {count} gacha.")
            return
        await send_episode(bot, chat_id, t, ep)
        return

    text = f"🎬 {t['name']}\nJami {count} qism. Qismni tanlang:"
    kb = episodes_keyboard(t["number"], count, 0)
    if t.get("poster"):
        try:
            await bot.send_photo(chat_id, t["poster"], caption=text, reply_markup=kb)
            return
        except Exception:
            log.exception("Poster yuborilmadi")
    await bot.send_message(chat_id, text, reply_markup=kb)


LIST_PER_PAGE = 30  # ro'yxatning bir sahifasida nechta raqam


def title_line(t) -> str:
    name = t["name"] if len(t["name"]) <= 40 else t["name"][:39] + "…"
    kind = f"🎞 {t['count']} qism" if t["kind"] == "serial" else "🎬 video"
    access = "💎" if t["paid"] else "🆓"
    return f"{t['number']} — {name} — {kind} {access}"


def list_page(page: int):
    """Ro'yxatning kerakli sahifasini (matn, tugmalar) ko'rinishida qaytaradi."""
    titles = db.list_titles()
    if not titles:
        return None
    pages = (len(titles) + LIST_PER_PAGE - 1) // LIST_PER_PAGE
    page = max(0, min(page, pages - 1))
    chunk = titles[page * LIST_PER_PAGE:(page + 1) * LIST_PER_PAGE]
    text = (
        f"📋 Barcha animelar: {len(titles)} ta — {page + 1}/{pages}-sahifa\n"
        f"💎 obuna bilan · 🆓 bepul\n\n"
        + "\n".join(title_line(t) for t in chunk)
        + "\n\nKo'rish uchun raqamini yuboring (masalan: 101).\n"
          "Serialning aniq qismi uchun: 101 5\n"
          "Nom bo'yicha qidirish uchun anime nomini yozing."
    )
    markup = None
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("◀ Oldingi", callback_data=f"lp:{page - 1}"))
        nav.append(InlineKeyboardButton(f"{page + 1}/{pages}", callback_data="noop"))
        if page < pages - 1:
            nav.append(InlineKeyboardButton("Keyingi ▶", callback_data=f"lp:{page + 1}"))
        markup = InlineKeyboardMarkup([nav])
    return text, markup


async def show_list(message) -> None:
    result = list_page(0)
    if result is None:
        await message.reply_text("Hozircha video yo'q.")
        return
    text, markup = result
    await message.reply_text(text, reply_markup=markup)


async def search_titles(update: Update, context: ContextTypes.DEFAULT_TYPE, query: str) -> None:
    """Anime nomi bo'yicha qidiradi (katta-kichik harf farqsiz, nomning bir qismi ham bo'ladi)."""
    needle = query.casefold()
    found = [t for t in db.list_titles() if needle in t["name"].casefold()]
    if not found:
        await update.message.reply_text(
            "Hech narsa topilmadi 😕\nBoshqacha yozib ko'ring yoki 📋 Ro'yxat tugmasini bosing.")
        return
    if len(found) == 1:
        await open_number(update, context, found[0]["number"], None)
        return
    shown = found[:15]
    rows = [[InlineKeyboardButton(f"{t['number']} — {t['name'][:50]}",
                                  callback_data=f"open:{t['number']}")] for t in shown]
    text = f"🔎 Natijalar: {len(found)} ta"
    if len(found) > len(shown):
        text += f" (birinchi {len(shown)} tasi ko'rsatildi, aniqroq yozing)"
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(rows))


async def ask_subscription(message, t) -> None:
    plans = db.list_plans()
    if not plans:
        await message.reply_text(
            "Bu anime obuna bilan ko'riladi, lekin tariflar hali qo'shilmagan. "
            "Admin bilan bog'laning."
        )
        return
    await message.reply_text(
        f"💎 Bu anime obuna bilan ko'riladi.\n\n{t['number']} — {t['name']}\n\n"
        f"Tarifni tanlang. Obuna davrida obunali barcha animelarni ko'rasiz:",
        reply_markup=plans_keyboard(plans, t["number"]),
    )


async def show_subscription(message) -> None:
    uid = message.from_user.id
    exp = db.get_expiry(uid)
    now = time.time()
    if exp and exp > now:
        left = math.ceil((exp - now) / 86400)
        text = f"✅ Obunangiz faol: {fmt_dt(exp)} gacha ({left} kun qoldi)."
    else:
        text = "Hozir obunangiz yo'q."
    plans = db.list_plans()
    if not plans:
        await message.reply_text(text + "\n\nTariflar hali qo'shilmagan.")
        return
    await message.reply_text(
        text + "\n\nObuna olish yoki uzaytirish uchun tarifni tanlang:",
        reply_markup=plans_keyboard(plans, "0"),
    )


async def open_number(update: Update, context: ContextTypes.DEFAULT_TYPE,
                      number: str, ep: int | None) -> None:
    uid = update.effective_user.id
    t = db.get_title(number)
    if t is None:
        await update.message.reply_text("Bu raqamda video yo'q. 📋 Ro'yxat tugmasini bosing.")
        return
    allowed = can_watch(uid, t)
    if allowed:
        await deliver(context.bot, update.effective_chat.id, t, ep)
    else:
        await ask_subscription(update.message, t)
    await notify_view(context, update.effective_user, t, allowed)


# ------------------------------------------------------------------ buyruqlar
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.clear()
    uid = update.effective_user.id
    text = ("🎬 Anime botiga xush kelibsiz!\n\n"
            "Anime raqamini yuboring (masalan: 101) yoki nomini yozing — video yoki serial chiqadi.\n"
            "📋 Ro'yxat tugmasi barcha animelarni raqami bilan ko'rsatadi.\n"
            "💎 Obuna tugmasi orqali obunali animelarni ochishingiz mumkin.")
    if is_admin(uid):
        text += "\n\n🔧 Siz adminsiz: yuklash, tariflar, kartalar va o'chirish tugmalari ochiq."
    await update.message.reply_text(text, reply_markup=menu(uid))
    if not is_admin(uid):
        await notify_admins(
            context, f"👋 {user_mention(update.effective_user)} botga kirdi.\n"
                     f"🕐 {fmt_dt(int(time.time()))}", key=(uid, "start"))


async def my_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(f"Sizning Telegram ID: {update.effective_user.id}")


async def skip(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if is_admin(update.effective_user.id) and context.user_data.get("state") == "up_poster":
        context.user_data["state"] = "up_video"
        await update.message.reply_text(SERIAL_VIDEO_PROMPT, reply_markup=UPLOAD_MENU)
    else:
        await update.message.reply_text("Hozir o'tkazib yuboradigan narsa yo'q.")


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.clear()
    await update.message.reply_text("Bekor qilindi.",
                                    reply_markup=menu(update.effective_user.id))


# ------------------------------------------------------------------ yuklash
async def finish_upload(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    up = context.user_data.get("upload", {})
    t = db.get_title(up.get("number", ""))
    if t is None:
        text = "Hech qanday video yuklanmadi."
    elif t["kind"] == "video":
        text = f"✅ Video saqlandi!\n{t['number']} — {t['name']}"
    else:
        text = f"✅ Tayyor!\n{t['number']} — {t['name']}: jami {t['count']} qism."
    context.user_data.clear()
    await update.message.reply_text(text, reply_markup=menu(uid))


async def start_upload(msg, context: ContextTypes.DEFAULT_TYPE, kind: str) -> None:
    context.user_data["state"] = "up_number"
    context.user_data["upload"] = {"kind": kind}
    if kind == "video":
        text = "Video uchun raqam yuboring (masalan: 101):"
    elif kind == "serial":
        text = "Serial uchun raqam yuboring (masalan: 201):"
    else:
        text = "Qism qo'shmoqchi bo'lgan serialning raqamini yuboring:"
    await msg.reply_text(text)


async def admin_state_text(update: Update, context: ContextTypes.DEFAULT_TYPE,
                           state: str, text: str) -> None:
    msg = update.message
    uid = update.effective_user.id
    ud = context.user_data

    if state == "up_number":
        if not (text.isdigit() and len(text) <= 9):
            await msg.reply_text("Raqam faqat sonlardan iborat bo'lsin (masalan: 101).")
            return
        number = str(int(text))
        t = db.get_title(number)
        up = ud["upload"]
        if up["kind"] == "append":
            if t is None:
                await msg.reply_text("Bunday serial yo'q. To'g'ri raqamni yuboring yoki /cancel.")
                return
            if t["kind"] != "serial":
                await msg.reply_text(
                    "Bu raqam serial emas, oddiy video. Qism faqat serialga qo'shiladi.")
                return
            up.update(number=number, created=True)
            ud["state"] = "up_video"
            await msg.reply_text(
                f"'{t['name']}' ({t['count']} qism). Yangi qismlarni ketma-ket yuboring.\n"
                f"Tugagach ✅ Tayyor tugmasini bosing.\n"
                f"Serial rasmini almashtirish uchun yangi rasm yuboring.",
                reply_markup=UPLOAD_MENU,
            )
            return
        if t is not None:
            await msg.reply_text(
                f"Bu raqam band: '{t['name']}'. Boshqa raqam yuboring.\n"
                f"Serialga qism qo'shish uchun {BTN_ADD_EP} tugmasidan foydalaning.")
            return
        up.update(number=number, created=False)
        ud["state"] = "up_name"
        await msg.reply_text("Nomini yozing:")

    elif state == "up_name":
        if not text or len(text) > 200:
            await msg.reply_text("Nom 1 dan 200 belgigacha bo'lsin.")
            return
        ud["upload"]["name"] = text
        ud["state"] = "up_paid"
        await msg.reply_text(
            "Bu anime qanday bo'lsin?",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("🆓 Bepul", callback_data="paid:0"),
                InlineKeyboardButton("💎 Obuna bilan", callback_data="paid:1"),
            ]]),
        )

    elif state == "up_paid":
        await msg.reply_text("Yuqoridagi tugmalardan birini bosing: Bepul yoki Obuna bilan.")

    elif state == "up_poster":
        await msg.reply_text("Rasm yuboring yoki /skip yozing.")

    elif state == "up_video":
        await msg.reply_text("Video yuboring yoki ✅ Tayyor tugmasini bosing.")

    elif state == "plan_add":
        nums = text.replace(",", " ").split()
        if len(nums) != 2 or not all(n.isdigit() for n in nums):
            await msg.reply_text("Ikkita son yozing: kun va narx. Masalan: 7 10000")
            return
        days, price = int(nums[0]), int(nums[1])
        if not 1 <= days <= 3650 or price < 1:
            await msg.reply_text("Kun 1 dan 3650 gacha, narx 0 dan katta bo'lsin.")
            return
        db.add_plan(days, price)
        ud.clear()
        await msg.reply_text(f"✅ Tarif qo'shildi: {period(days)} — {money(price)}",
                             reply_markup=menu(uid))

    elif state == "card_add":
        if len(text) < 8 or len(text) > 300:
            await msg.reply_text("Karta ma'lumotini to'liq yozing (raqam va ism).")
            return
        db.add_card(text)
        ud.clear()
        await msg.reply_text("✅ Karta qo'shildi.", reply_markup=menu(uid))

    elif state == "del_number":
        if not text.isdigit():
            await msg.reply_text("Raqamni yuboring (masalan: 101).")
            return
        t = db.get_title(str(int(text)))
        if t is None:
            await msg.reply_text("Bunday raqam yo'q. Boshqa raqam yuboring yoki /cancel.")
            return
        n = t["number"]
        ud["state"] = None
        rows = [[InlineKeyboardButton("🗑 Butun raqamni", callback_data=f"del:all:{n}")]]
        if t["kind"] == "serial":
            rows.append([InlineKeyboardButton("🎞 Bitta qismni", callback_data=f"del:part:{n}")])
        rows.append([InlineKeyboardButton("Bekor qilish", callback_data="del:no:0")])
        info = f"{t['count']} qism" if t["kind"] == "serial" else "video"
        await msg.reply_text(f"{n} — {t['name']} ({info})\nNimani o'chiramiz?",
                             reply_markup=InlineKeyboardMarkup(rows))

    elif state == "del_part":
        number = ud.get("del_number")
        if not text.isdigit() or not db.delete_episode(number, int(text)):
            await msg.reply_text("Bunday qism yo'q. Qism raqamini qayta yuboring yoki /cancel.")
            return
        t = db.get_title(number)
        ud.clear()
        if t is None:
            await msg.reply_text("✅ Qism o'chirildi. Boshqa qism qolmadi, raqam ham o'chirildi.",
                                 reply_markup=menu(uid))
        else:
            await msg.reply_text(f"✅ Qism o'chirildi. Endi {t['count']} qism bor.",
                                 reply_markup=menu(uid))


def notify_text(on: bool):
    state = "🔔 yoqilgan" if on else "🔕 o'chirilgan"
    text = (f"Xabarnoma: {state}\n\n"
            "Yoqilgan bo'lsa, tomoshabin botga kirganda yoki anime ochmoqchi bo'lganda "
            "sizga uning ismi bilan xabar keladi (bir odam uchun bir animeda 30 daqiqada bir marta).")
    kb = InlineKeyboardMarkup([[InlineKeyboardButton(
        "🔕 O'chirish" if on else "🔔 Yoqish", callback_data=f"ntf:{0 if on else 1}")]])
    return text, kb


async def show_stats(msg) -> None:
    s = db.get_stats()
    await msg.reply_text(
        "📊 Statistika\n\n"
        f"👥 Botdan foydalanuvchilar: {s['total']}\n"
        f"🆕 Oxirgi 24 soatda qo'shilgan: {s['new_today']}\n"
        f"🟢 Oxirgi 24 soatda faol: {s['active_today']}\n"
        f"📅 Oxirgi 7 kunda faol: {s['active_7']}\n"
        f"🗓 Oxirgi 30 kunda faol: {s['active_30']}\n\n"
        f"💎 Faol obunachilar: {s['subscribers']}\n"
        f"🎬 Raqamlar (video va serial): {s['titles']}\n"
        f"🎞 Jami video (qismlar): {s['episodes']}"
    )


_last_tracked: dict[int, float] = {}


async def track(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Har bir foydalanuvchini hisobga oladi (daqiqasiga ko'pi bilan bir marta yozadi)."""
    user = update.effective_user
    if user is None or user.is_bot:
        return
    now = time.time()
    if now - _last_tracked.get(user.id, 0) < 60:
        return
    try:
        db.track_user(user.id, user.full_name, user.username)
        _last_tracked[user.id] = now
    except Exception:
        log.exception("Foydalanuvchini hisobga olib bo'lmadi")


async def show_plans_admin(msg) -> None:
    plans = db.list_plans()
    if plans:
        lines = "\n".join(f"• {period(p['days'])} — {money(p['price'])}" for p in plans)
        text = f"💰 Obuna tariflari:\n\n{lines}"
    else:
        text = "💰 Tariflar hali yo'q."
    rows = [[InlineKeyboardButton(f"❌ {period(p['days'])} — {money(p['price'])}",
                                  callback_data=f"pdel:{p['id']}")] for p in plans]
    rows.append([InlineKeyboardButton("➕ Tarif qo'shish", callback_data="padd")])
    await msg.reply_text(text, reply_markup=InlineKeyboardMarkup(rows))


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message
    uid = update.effective_user.id
    text = (msg.text or "").strip()
    state = context.user_data.get("state")

    if text == BTN_DONE and state == "up_video" and is_admin(uid):
        await finish_upload(update, context)
        return

    if text == BTN_LIST:
        context.user_data.clear()
        await show_list(msg)
        return

    if text == BTN_SUB:
        context.user_data.clear()
        await show_subscription(msg)
        return

    if text in ADMIN_BUTTONS:
        if not is_admin(uid):
            await msg.reply_text("Bu bo'lim faqat admin uchun.")
            return
        context.user_data.clear()
        if text == BTN_VIDEO:
            await start_upload(msg, context, "video")
        elif text == BTN_SERIAL:
            await start_upload(msg, context, "serial")
        elif text == BTN_ADD_EP:
            await start_upload(msg, context, "append")
        elif text == BTN_PLANS:
            await show_plans_admin(msg)
        elif text == BTN_ADD_CARD:
            context.user_data["state"] = "card_add"
            await msg.reply_text(
                "Karta raqami va egasining ismini bitta xabarda yozing.\n"
                "Masalan: 8600 1234 5678 9012 — Ali Valiyev"
            )
        elif text == BTN_CARDS:
            cards = db.list_cards()
            if not cards:
                await msg.reply_text("Karta yo'q. 💳 Karta qo'shish tugmasini bosing.")
            for c in cards:
                await msg.reply_text(
                    f"💳 {c['info']}",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(
                        "❌ O'chirish", callback_data=f"card:del:{c['id']}")]]),
                )
        elif text == BTN_STATS:
            await show_stats(msg)
        elif text == BTN_NOTIFY:
            body, kb = notify_text(bool(db.get_setting("notify", True)))
            await msg.reply_text(body, reply_markup=kb)
        elif text == BTN_DELETE:
            context.user_data["state"] = "del_number"
            await msg.reply_text("O'chirmoqchi bo'lgan raqamni yuboring:")
        return

    if is_admin(uid) and state in ADMIN_STATES:
        await admin_state_text(update, context, state, text)
        return

    # oddiy foydalanuvchi: raqam (va ixtiyoriy qism) yuboradi
    parts = text.split()
    if (parts and parts[0].isdigit() and len(parts[0]) <= 9 and len(parts) <= 2
            and (len(parts) == 1 or parts[1].isdigit())):
        ep = int(parts[1]) if len(parts) == 2 else None
        await open_number(update, context, str(int(parts[0])), ep)
        return

    # raqam emas — anime nomi bo'yicha qidiramiz
    if len(text) >= 2:
        await search_titles(update, context, text)
    else:
        await msg.reply_text(
            "Anime raqamini yoki nomini yozing, yoki 📋 Ro'yxat tugmasini bosing.")


# ------------------------------------------------------------------ media
async def on_media(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message
    user = update.effective_user
    uid = user.id
    ud = context.user_data
    state = ud.get("state")

    video = msg.video
    kind = "video"
    if video is None and msg.document and (msg.document.mime_type or "").startswith("video/"):
        video = msg.document
        kind = "document"

    # --- admin rasm (poster) yuboryapti
    if is_admin(uid) and state in ("up_poster", "up_video") and msg.photo:
        up = ud.get("upload", {})
        if up.get("kind") == "video":
            await msg.reply_text("Oddiy video uchun rasm kerak emas. Videoni yuboring.")
            return
        poster_id = msg.photo[-1].file_id
        if up.get("created"):
            db.set_poster(up["number"], poster_id)
        else:
            up["poster"] = poster_id
        if state == "up_poster":
            ud["state"] = "up_video"
            await msg.reply_text("✅ Rasm saqlandi.\n\n" + SERIAL_VIDEO_PROMPT,
                                 reply_markup=UPLOAD_MENU)
        else:
            await msg.reply_text("✅ Rasm yangilandi.")
        return

    if state == "up_poster" and is_admin(uid):
        await msg.reply_text("Iltimos, rasm yuboring yoki /skip yozing.")
        return

    # --- admin video yuklayapti
    if state == "up_video" and is_admin(uid):
        up = ud["upload"]
        if video is None:
            if up["kind"] == "video":
                await msg.reply_text("Iltimos, video yuboring.")
            else:
                await msg.reply_text("Iltimos, video yuboring yoki ✅ Tayyor tugmasini bosing.")
            return
        if not up["created"]:
            title_kind = "video" if up["kind"] == "video" else "serial"
            db.create_title(up["number"], up["name"], up["paid"], title_kind, up.get("poster"))
            up["created"] = True
        ep = db.add_episode(up["number"], video.file_id, kind)
        if ep is None:
            await msg.reply_text(
                f"❗ {db.MAX_EPISODES} qism limitiga yetildi. Yuklash yakunlandi.")
            await finish_upload(update, context)
            return
        if up["kind"] == "video":
            await finish_upload(update, context)
            return
        await msg.reply_text(
            f"✅ {ep}-qism saqlandi. Keyingi videoni yuboring yoki ✅ Tayyor tugmasini bosing.")
        return

    # --- foydalanuvchi to'lov cheki yuboryapti
    if state == "pay_wait":
        file_id, is_photo = None, False
        if msg.photo:
            file_id, is_photo = msg.photo[-1].file_id, True
        elif msg.document and (msg.document.mime_type or "").startswith(("image/", "application/pdf")):
            file_id = msg.document.file_id
        if file_id is None:
            await msg.reply_text("Iltimos, to'lov chekini rasm (screenshot) qilib yuboring.")
            return
        plan = db.get_plan(ud.get("pay_plan", -1))
        if plan is None:
            ud.clear()
            await msg.reply_text("Bu tarif endi mavjud emas. 💎 Obuna tugmasini bosing.")
            return
        if not ADMIN_IDS:
            await msg.reply_text("Admin sozlanmagan, to'lovni qabul qilib bo'lmaydi.")
            return

        number = ud.get("pay_number", "0")
        pid = db.create_payment(uid, plan["days"], plan["price"], number)
        caption = (
            f"💳 To'lov so'rovi #{pid}\n"
            f"Foydalanuvchi: {user.full_name} (@{user.username or '—'}, id {uid})\n"
            f"Tarif: {period(plan['days'])} — {money(plan['price'])}"
        )
        t = db.get_title(number) if number != "0" else None
        if t is not None:
            caption += f"\nAnime: {number} — {t['name']}"
        kb = InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ Tasdiqlash", callback_data=f"pay:ok:{pid}"),
            InlineKeyboardButton("❌ Rad etish", callback_data=f"pay:no:{pid}"),
        ]])
        sent = 0
        for admin in ADMIN_IDS:
            try:
                if is_photo:
                    await context.bot.send_photo(admin, file_id, caption=caption, reply_markup=kb)
                else:
                    await context.bot.send_document(admin, file_id, caption=caption, reply_markup=kb)
                sent += 1
            except Exception:
                log.exception("Adminga yuborib bo'lmadi: %s", admin)
        if not sent:
            await msg.reply_text("Chekni adminga yuborib bo'lmadi, keyinroq urinib ko'ring.")
            return
        ud.clear()
        await msg.reply_text("✅ Chek adminga yuborildi. Tasdiqlangach sizga xabar beraman.")
        return

    if is_admin(uid):
        await msg.reply_text("Yuklash uchun avval 🎬 Video yuklash yoki 🎞 Serial yuklash tugmasini bosing.")
    else:
        await msg.reply_text("Anime raqamini yuboring (masalan: 101).")


# ------------------------------------------------------------------ inline tugmalar
async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    uid = q.from_user.id
    parts = (q.data or "").split(":")
    action = parts[0]

    if action == "noop":
        await q.answer()
        return

    # --- serial qismini yuborish
    if action == "ep" and len(parts) == 3:
        t = db.get_title(parts[1])
        if t is None:
            await q.answer("Bu anime topilmadi.", show_alert=True)
            return
        if not can_watch(uid, t):
            await q.answer("Bu anime obuna bilan ko'riladi. 💎 Obuna tugmasini bosing.",
                           show_alert=True)
            return
        await q.answer()
        ep = int(parts[2])
        await send_episode(context.bot, q.message.chat_id, t, ep)
        # bo'limning oxirgi qismi tanlansa, keyingi 25 talik bo'lim ochiladi
        if ep % PER_PAGE == 0 and ep < t["count"]:
            try:
                await q.edit_message_reply_markup(
                    reply_markup=episodes_keyboard(t["number"], t["count"], ep // PER_PAGE))
            except Exception:
                log.exception("Keyingi bo'limni ochib bo'lmadi")
        return

    # --- bo'lim almashtirish
    if action == "pg" and len(parts) == 3:
        t = db.get_title(parts[1])
        if t is None:
            await q.answer("Bu anime topilmadi.", show_alert=True)
            return
        await q.answer()
        try:
            await q.edit_message_reply_markup(
                reply_markup=episodes_keyboard(t["number"], t["count"], int(parts[2])))
        except Exception:
            pass
        return

    # --- ro'yxat sahifasini almashtirish
    if action == "lp" and len(parts) == 2:
        result = list_page(int(parts[1]))
        await q.answer()
        if result is not None:
            try:
                await q.edit_message_text(result[0], reply_markup=result[1])
            except Exception:
                pass
        return

    # --- qidiruv natijasidagi animeni ochish
    if action == "open" and len(parts) == 2:
        t = db.get_title(parts[1])
        if t is None:
            await q.answer("Bu anime topilmadi.", show_alert=True)
            return
        await q.answer()
        allowed = can_watch(uid, t)
        if allowed:
            await deliver(context.bot, q.message.chat_id, t)
        else:
            await ask_subscription(q.message, t)
        await notify_view(context, q.from_user, t, allowed)
        return

    # --- obuna tarifini tanlash (hamma uchun)
    if action == "plan" and len(parts) == 3:
        p = db.get_plan(int(parts[1]))
        if p is None:
            await q.answer("Bu tarif topilmadi.", show_alert=True)
            return
        cards = db.list_cards()
        if not cards:
            await q.answer("To'lov kartasi hali qo'shilmagan. Admin bilan bog'laning.",
                           show_alert=True)
            return
        context.user_data["state"] = "pay_wait"
        context.user_data["pay_plan"] = p["id"]
        context.user_data["pay_number"] = parts[2]
        await q.answer()
        card_lines = "\n".join(f"💳 {c['info']}" for c in cards)
        await context.bot.send_message(
            q.message.chat_id,
            f"💎 Obuna: {period(p['days'])} — {money(p['price'])}\n\n"
            f"Quyidagi kartaga pul tashlang:\n{card_lines}\n\n"
            f"To'lovdan keyin chek (screenshot) rasmini shu yerga yuboring. "
            f"Admin tasdiqlagach obuna ishga tushadi.",
        )
        return

    # --- quyidagilar faqat admin uchun
    if not is_admin(uid):
        await q.answer("Bu amal faqat admin uchun.", show_alert=True)
        return

    if action == "paid" and len(parts) == 2:
        ud = context.user_data
        if ud.get("state") != "up_paid":
            await q.answer("Bu tugma eskirgan.", show_alert=True)
            return
        up = ud["upload"]
        up["paid"] = parts[1] == "1"
        await q.answer()
        label = "💎 Obuna bilan" if up["paid"] else "🆓 Bepul"
        try:
            await q.edit_message_text(f"Tanlandi: {label}")
        except Exception:
            pass
        if up["kind"] == "serial":
            ud["state"] = "up_poster"
            await context.bot.send_message(
                q.message.chat_id,
                "🖼 Endi serial rasmini (poster) yuboring. Tomoshabin raqamni yuborganda "
                "shu rasm va uning tagida qismlar chiqadi.\n"
                "Rasm kerak bo'lmasa /skip yozing.",
            )
        else:
            ud["state"] = "up_video"
            await context.bot.send_message(
                q.message.chat_id, VIDEO_PROMPT, reply_markup=UPLOAD_MENU)
        return

    if action == "ntf" and len(parts) == 2:
        db.set_setting("notify", parts[1] == "1")
        await q.answer("Saqlandi")
        body, kb = notify_text(parts[1] == "1")
        try:
            await q.edit_message_text(body, reply_markup=kb)
        except Exception:
            pass
        return

    if action == "padd":
        context.user_data.clear()
        context.user_data["state"] = "plan_add"
        await q.answer()
        await context.bot.send_message(
            q.message.chat_id,
            "Tarifni 'kun narx' ko'rinishida yozing.\n"
            "Masalan: 7 10000 — 7 kunlik obuna, 10 000 so'm.")
        return

    if action == "pdel" and len(parts) == 2:
        db.delete_plan(int(parts[1]))
        await q.answer("O'chirildi")
        try:
            await q.edit_message_text("❌ Tarif o'chirildi.")
        except Exception:
            pass
        return

    if action == "pay" and len(parts) == 3:
        p = db.get_payment(int(parts[2]))
        if p is None or p["status"] != "pending":
            await q.answer("Bu to'lov allaqachon ko'rib chiqilgan.", show_alert=True)
            return
        approved = parts[1] == "ok"
        db.set_payment_status(p["id"], "approved" if approved else "rejected")
        await q.answer("Tasdiqlandi" if approved else "Rad etildi")
        try:
            mark = "✅ Tasdiqlandi" if approved else "❌ Rad etildi"
            await q.edit_message_caption(caption=(q.message.caption or "") + f"\n\n{mark}")
        except Exception:
            pass
        try:
            if approved:
                exp = db.extend_subscription(p["user_id"], p["days"])
                await context.bot.send_message(
                    p["user_id"],
                    f"✅ To'lovingiz tasdiqlandi!\n"
                    f"Obunangiz {fmt_dt(exp)} gacha faol ({p['days']} kun qo'shildi).")
                t = db.get_title(p["number"]) if p["number"] != "0" else None
                if t is not None:
                    await deliver(context.bot, p["user_id"], t)
            else:
                await context.bot.send_message(
                    p["user_id"],
                    "❌ To'lovingiz tasdiqlanmadi. Muammo bo'lsa admin bilan bog'laning.")
        except Exception:
            log.exception("Foydalanuvchiga xabar yuborib bo'lmadi")
        return

    if action == "card" and len(parts) == 3 and parts[1] == "del":
        db.delete_card(int(parts[2]))
        await q.answer("O'chirildi")
        try:
            await q.edit_message_text("❌ Karta o'chirildi.")
        except Exception:
            pass
        return

    if action == "del" and len(parts) == 3:
        sub, number = parts[1], parts[2]
        if sub == "no":
            context.user_data.clear()
            await q.answer()
            await q.edit_message_text("Bekor qilindi.")
        elif sub == "all":
            await q.answer()
            await q.edit_message_text(
                f"{number} raqamidagi hamma narsa o'chadi. Ishonchingiz komilmi?",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton("Ha, o'chirish", callback_data=f"del:yes:{number}"),
                    InlineKeyboardButton("Yo'q", callback_data="del:no:0"),
                ]]),
            )
        elif sub == "yes":
            db.delete_title(number)
            await q.answer("O'chirildi")
            await q.edit_message_text(f"🗑 {number} raqami to'liq o'chirildi.")
        elif sub == "part":
            t = db.get_title(number)
            if t is None:
                await q.answer("Bu raqam topilmadi.", show_alert=True)
                return
            context.user_data["state"] = "del_part"
            context.user_data["del_number"] = number
            await q.answer()
            await q.edit_message_text(
                f"{number} — {t['name']}: {t['count']} qism bor.\n"
                f"O'chiriladigan qism raqamini yuboring (1 dan {t['count']} gacha):")
        return

    await q.answer()


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("Xatolik:", exc_info=context.error)


def main() -> None:
    token = os.environ.get("BOT_TOKEN")
    if not token:
        log.error("BOT_TOKEN o'rnatilmagan.")
        sys.exit(1)
    if not ADMIN_IDS:
        log.warning("ADMIN_IDS bo'sh: hech kim video yuklay olmaydi. "
                    "Botga /id yozib ID ni oling.")

    db.init()
    app = Application.builder().token(token).build()
    app.add_handler(TypeHandler(Update, track), group=-1)  # foydalanuvchilarni hisoblash
    app.add_handler(CommandHandler(["start", "help"], start))
    app.add_handler(CommandHandler("id", my_id))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("skip", skip))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.add_handler(MessageHandler(
        filters.VIDEO | filters.PHOTO | filters.Document.ALL, on_media))
    app.add_error_handler(on_error)

    log.info("Bot ishga tushdi. Adminlar: %s", sorted(ADMIN_IDS))
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
