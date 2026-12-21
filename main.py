import logging
import os
import sys

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

import db

logging.basicConfig(
    format="%(asctime)s %(levelname)s: %(message)s", level=logging.INFO
)
logging.getLogger("httpx").setLevel(logging.WARNING)  # tokenni loglarda yashiradi
log = logging.getLogger("video-bot")

ADMIN_IDS = {
    int(x)
    for x in os.environ.get("ADMIN_IDS", "").replace(" ", "").split(",")
    if x.isdigit()
}

BTN_UPLOAD = "➕ Video yuklash"
BTN_LIST = "📋 Ro'yxat"
BTN_ADD_CARD = "💳 Karta qo'shish"
BTN_CARDS = "🗂 Kartalar"
BTN_DELETE = "🗑 O'chirish"
BTN_DONE = "✅ Tayyor"
ADMIN_BUTTONS = {BTN_UPLOAD, BTN_ADD_CARD, BTN_CARDS, BTN_DELETE}
ADMIN_STATES = {"up_number", "up_name", "up_price", "up_poster", "up_video",
                "card_add", "del_number", "del_part"}

PER_PAGE = 25  # bir sahifada nechta qism tugmasi


# ------------------------------------------------------------------ yordamchilar
def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS


def money(n: int) -> str:
    return f"{n:,}".replace(",", " ") + " so'm"


def menu(uid: int) -> ReplyKeyboardMarkup:
    if is_admin(uid):
        rows = [[BTN_UPLOAD, BTN_LIST], [BTN_ADD_CARD, BTN_CARDS], [BTN_DELETE]]
    else:
        rows = [[BTN_LIST]]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


UPLOAD_MENU = ReplyKeyboardMarkup([[BTN_DONE]], resize_keyboard=True)

VIDEO_PROMPT = (
    "Endi videolarni yuklang. Serial bo'lsa (10 tadan 1000 tagacha qism) "
    "videolarni ketma-ket yuboring, har biri keyingi qism bo'ladi.\n"
    "Tugagach ✅ Tayyor tugmasini bosing."
)


def can_watch(uid: int, t) -> bool:
    return t["price"] == 0 or is_admin(uid) or db.has_access(uid, t["number"])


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


async def send_episode(bot, chat_id: int, t, ep: int) -> None:
    e = db.get_episode(t["number"], ep)
    if e is None:
        await bot.send_message(chat_id, "Bunday qism topilmadi.")
        return
    caption = f"{t['number']} — {t['name']}"
    if t["count"] > 1:
        caption += f" — {ep}-qism"
    protect = t["price"] > 0  # pullik videoni forward qilib bo'lmaydi
    if e["kind"] == "document":
        await bot.send_document(chat_id, e["file_id"], caption=caption,
                                protect_content=protect)
    else:
        await bot.send_video(chat_id, e["file_id"], caption=caption,
                             protect_content=protect)


async def deliver(bot, chat_id: int, t, ep: int | None = None) -> None:
    """Raqam bo'yicha videoni (yoki serial qismlari ro'yxatini) yuboradi."""
    count = t["count"]
    if ep is not None:
        if not 1 <= ep <= count:
            await bot.send_message(chat_id, f"Bunday qism yo'q. Qismlar: 1 dan {count} gacha.")
            return
        await send_episode(bot, chat_id, t, ep)
        return
    if count == 1:
        await send_episode(bot, chat_id, t, 1)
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


async def show_list(message) -> None:
    titles = db.list_titles()
    if not titles:
        await message.reply_text("Hozircha video yo'q.")
        return
    lines = []
    for t in titles:
        kind = f"{t['count']} qism" if t["count"] > 1 else "1 video"
        price = "🆓 Bepul" if t["price"] == 0 else f"💰 {money(t['price'])}"
        lines.append(f"{t['number']} — {t['name']} — {kind} — {price}")
    text = ("📋 Videolar ro'yxati:\n\n" + "\n".join(lines)
            + "\n\nKo'rish uchun raqamini yuboring (masalan: 101).\n"
              "Serialning aniq qismi uchun: 101 5")
    for i in range(0, len(text), 4000):
        await message.reply_text(text[i:i + 4000])


async def ask_payment(update: Update, context: ContextTypes.DEFAULT_TYPE, t) -> None:
    cards = db.list_cards()
    if not cards:
        await update.message.reply_text(
            "Bu video pullik, lekin to'lov kartasi hali qo'shilmagan. "
            "Admin bilan bog'laning."
        )
        return
    card_lines = "\n".join(f"💳 {c['info']}" for c in cards)
    context.user_data["state"] = "pay_wait"
    context.user_data["pay_for"] = t["number"]
    await update.message.reply_text(
        f"💰 Bu video pullik.\n\n"
        f"{t['number']} — {t['name']}\n"
        f"Narxi: {money(t['price'])}\n\n"
        f"Quyidagi kartaga pul tashlang:\n{card_lines}\n\n"
        f"To'lovdan keyin chek (screenshot) rasmini shu yerga yuboring. "
        f"Admin tasdiqlagach video ochiladi."
    )


async def open_number(update: Update, context: ContextTypes.DEFAULT_TYPE,
                      number: str, ep: int | None) -> None:
    uid = update.effective_user.id
    t = db.get_title(number)
    if t is None:
        await update.message.reply_text("Bu raqamda video yo'q. 📋 Ro'yxat tugmasini bosing.")
        return
    if not can_watch(uid, t):
        await ask_payment(update, context, t)
        return
    await deliver(context.bot, update.effective_chat.id, t, ep)


# ------------------------------------------------------------------ buyruqlar
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.clear()
    uid = update.effective_user.id
    text = ("🎬 Videolar botiga xush kelibsiz!\n\n"
            "Video raqamini yuboring (masalan: 101) — video yoki serial chiqadi.\n"
            "📋 Ro'yxat tugmasi barcha videolarni ko'rsatadi.")
    if is_admin(uid):
        text += "\n\n🔧 Siz adminsiz: yuklash, o'chirish va karta qo'shish tugmalari ochiq."
    await update.message.reply_text(text, reply_markup=menu(uid))


async def my_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(f"Sizning Telegram ID: {update.effective_user.id}")


async def skip(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if is_admin(update.effective_user.id) and context.user_data.get("state") == "up_poster":
        context.user_data["state"] = "up_video"
        await update.message.reply_text(VIDEO_PROMPT, reply_markup=UPLOAD_MENU)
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
    else:
        text = f"✅ Tayyor!\n{t['number']} — {t['name']}: jami {t['count']} qism."
    context.user_data.clear()
    await update.message.reply_text(text, reply_markup=menu(uid))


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
        if t:
            ud["upload"] = {"number": number, "created": True}
            ud["state"] = "up_video"
            await msg.reply_text(
                f"'{t['name']}' ({t['count']} qism) mavjud. Yangi qismlar shu serialga qo'shiladi.\n"
                f"Videolarni ketma-ket yuboring. Tugagach ✅ Tayyor tugmasini bosing.\n"
                f"Serial rasmini almashtirish uchun yangi rasm yuboring.",
                reply_markup=UPLOAD_MENU,
            )
        else:
            ud["upload"] = {"number": number, "created": False}
            ud["state"] = "up_name"
            await msg.reply_text("Video yoki serial nomini yozing:")

    elif state == "up_name":
        if not text or len(text) > 200:
            await msg.reply_text("Nom 1 dan 200 belgigacha bo'lsin.")
            return
        ud["upload"]["name"] = text
        ud["state"] = "up_price"
        await msg.reply_text("Narxini so'mda yozing (bepul bo'lsa 0):")

    elif state == "up_price":
        digits = text.replace(" ", "")
        if not digits.isdigit():
            await msg.reply_text("Narx faqat son bo'lsin (bepul uchun 0).")
            return
        ud["upload"]["price"] = int(digits)
        ud["state"] = "up_poster"
        await msg.reply_text(
            "🖼 Endi serial rasmini (poster) yuboring. Tomoshabin raqamni yuborganda "
            "shu rasm va uning tagida qismlar chiqadi.\n"
            "Rasm kerak bo'lmasa /skip yozing."
        )

    elif state == "up_poster":
        await msg.reply_text("Rasm yuboring yoki /skip yozing.")

    elif state == "up_video":
        await msg.reply_text("Video yuboring yoki ✅ Tayyor tugmasini bosing.")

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
        await msg.reply_text(
            f"{n} — {t['name']} ({t['count']} qism)\nNimani o'chiramiz?",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("🗑 Butun raqamni", callback_data=f"del:all:{n}")],
                [InlineKeyboardButton("🎞 Bitta qismni", callback_data=f"del:part:{n}")],
                [InlineKeyboardButton("Bekor qilish", callback_data="del:no:0")],
            ]),
        )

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

    if text in ADMIN_BUTTONS:
        if not is_admin(uid):
            await msg.reply_text("Bu bo'lim faqat admin uchun.")
            return
        context.user_data.clear()
        if text == BTN_UPLOAD:
            context.user_data["state"] = "up_number"
            await msg.reply_text(
                "Video uchun raqam yuboring (masalan: 101).\n"
                "Mavjud raqamni yuborsangiz, shu serialga yangi qismlar qo'shiladi.",
                reply_markup=menu(uid),
            )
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
        elif text == BTN_DELETE:
            context.user_data["state"] = "del_number"
            await msg.reply_text("O'chirmoqchi bo'lgan raqamni yuboring:")
        return

    if is_admin(uid) and state in ADMIN_STATES:
        await admin_state_text(update, context, state, text)
        return

    # oddiy foydalanuvchi: raqam (va ixtiyoriy qism) yuboradi
    parts = text.split()
    if parts and parts[0].isdigit() and len(parts[0]) <= 9 and len(parts) <= 2:
        ep = None
        if len(parts) == 2:
            if not parts[1].isdigit():
                await msg.reply_text("Masalan: 101 yoki 101 5 (serialning 5-qismi).")
                return
            ep = int(parts[1])
        await open_number(update, context, str(int(parts[0])), ep)
        return

    await msg.reply_text("Video raqamini yuboring (masalan: 101) yoki 📋 Ro'yxat tugmasini bosing.")


# ------------------------------------------------------------------ media
async def on_media(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message
    user = update.effective_user
    uid = user.id
    state = context.user_data.get("state")

    video = msg.video
    kind = "video"
    if video is None and msg.document and (msg.document.mime_type or "").startswith("video/"):
        video = msg.document
        kind = "document"

    # --- admin rasm (poster) yuboryapti
    if is_admin(uid) and state in ("up_poster", "up_video") and msg.photo:
        poster_id = msg.photo[-1].file_id
        up = context.user_data.get("upload", {})
        if up.get("created"):
            db.set_poster(up["number"], poster_id)
        else:
            up["poster"] = poster_id
        if state == "up_poster":
            context.user_data["state"] = "up_video"
            await msg.reply_text("✅ Rasm saqlandi.\n\n" + VIDEO_PROMPT,
                                 reply_markup=UPLOAD_MENU)
        else:
            await msg.reply_text("✅ Rasm yangilandi.")
        return

    if state == "up_poster" and is_admin(uid):
        await msg.reply_text("Iltimos, rasm yuboring yoki /skip yozing.")
        return

    # --- admin video yuklayapti
    if state == "up_video" and is_admin(uid):
        if video is None:
            await msg.reply_text("Iltimos, video yuboring yoki ✅ Tayyor tugmasini bosing.")
            return
        up = context.user_data["upload"]
        if not up["created"]:
            db.create_title(up["number"], up["name"], up["price"], up.get("poster"))
            up["created"] = True
        ep = db.add_episode(up["number"], video.file_id, kind)
        if ep is None:
            await msg.reply_text(
                f"❗ {db.MAX_EPISODES} qism limitiga yetildi. Yuklash yakunlandi.")
            await finish_upload(update, context)
            return
        await msg.reply_text(
            f"✅ {ep}-qism saqlandi. Keyingi videoni yuboring yoki ✅ Tayyor tugmasini bosing.")
        return

    # --- foydalanuvchi to'lov cheki yuboryapti
    if state == "pay_wait":
        photo_id, is_photo = None, False
        if msg.photo:
            photo_id, is_photo = msg.photo[-1].file_id, True
        elif msg.document and (msg.document.mime_type or "").startswith(("image/", "application/pdf")):
            photo_id = msg.document.file_id
        if photo_id is None:
            await msg.reply_text("Iltimos, to'lov chekini rasm (screenshot) qilib yuboring.")
            return
        number = context.user_data.get("pay_for")
        t = db.get_title(number) if number else None
        if t is None:
            context.user_data.clear()
            await msg.reply_text("Bu video endi mavjud emas.")
            return
        if not ADMIN_IDS:
            await msg.reply_text("Admin sozlanmagan, to'lovni qabul qilib bo'lmaydi.")
            return

        pid = db.create_payment(uid, number)
        caption = (
            f"💳 To'lov so'rovi #{pid}\n"
            f"Foydalanuvchi: {user.full_name} (@{user.username or '—'}, id {uid})\n"
            f"Video: {number} — {t['name']}\n"
            f"Summa: {money(t['price'])}"
        )
        kb = InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ Tasdiqlash", callback_data=f"pay:ok:{pid}"),
            InlineKeyboardButton("❌ Rad etish", callback_data=f"pay:no:{pid}"),
        ]])
        sent = 0
        for admin in ADMIN_IDS:
            try:
                if is_photo:
                    await context.bot.send_photo(admin, photo_id, caption=caption, reply_markup=kb)
                else:
                    await context.bot.send_document(admin, photo_id, caption=caption, reply_markup=kb)
                sent += 1
            except Exception:
                log.exception("Adminga yuborib bo'lmadi: %s", admin)
        if not sent:
            await msg.reply_text("Chekni adminga yuborib bo'lmadi, keyinroq urinib ko'ring.")
            return
        context.user_data.clear()
        await msg.reply_text("✅ Chek adminga yuborildi. Tasdiqlangach sizga xabar beraman.")
        return

    if is_admin(uid):
        await msg.reply_text("Video yuklash uchun avval ➕ Video yuklash tugmasini bosing.")
    else:
        await msg.reply_text("Video raqamini yuboring (masalan: 101).")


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
            await q.answer("Bu video topilmadi.", show_alert=True)
            return
        if not can_watch(uid, t):
            await q.answer("Avval to'lov qiling.", show_alert=True)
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

    # --- sahifa almashtirish
    if action == "pg" and len(parts) == 3:
        t = db.get_title(parts[1])
        if t is None:
            await q.answer("Bu video topilmadi.", show_alert=True)
            return
        await q.answer()
        try:
            await q.edit_message_reply_markup(
                reply_markup=episodes_keyboard(t["number"], t["count"], int(parts[2])))
        except Exception:
            pass
        return

    # --- quyidagilar faqat admin uchun
    if not is_admin(uid):
        await q.answer("Bu amal faqat admin uchun.", show_alert=True)
        return

    if action == "pay" and len(parts) == 3:
        p = db.get_payment(int(parts[2]))
        if p is None or p["status"] != "pending":
            await q.answer("Bu to'lov allaqachon ko'rib chiqilgan.", show_alert=True)
            return
        approved = parts[1] == "ok"
        db.set_payment_status(p["id"], "approved" if approved else "rejected")
        t = db.get_title(p["number"])
        if approved:
            db.grant_access(p["user_id"], p["number"])
        await q.answer("Tasdiqlandi" if approved else "Rad etildi")
        try:
            mark = "✅ Tasdiqlandi" if approved else "❌ Rad etildi"
            await q.edit_message_caption(caption=(q.message.caption or "") + f"\n\n{mark}")
        except Exception:
            pass
        try:
            if approved and t is not None:
                await context.bot.send_message(p["user_id"], "✅ To'lovingiz tasdiqlandi!")
                await deliver(context.bot, p["user_id"], t)
            else:
                await context.bot.send_message(
                    p["user_id"], "❌ To'lovingiz tasdiqlanmadi. Muammo bo'lsa admin bilan bog'laning.")
        except Exception:
            log.exception("Foydalanuvchiga xabar yuborib bo'lmadi")
        return

    if action == "card" and parts[1] == "del" and len(parts) == 3:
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
