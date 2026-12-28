import os
import time

from pymongo import ASCENDING, MongoClient, ReturnDocument
from pymongo.errors import ConfigurationError

MAX_EPISODES = 1000

_db = None


def init(client=None) -> None:
    """MongoDB ga ulanadi. Manzil MONGODB_URI muhit o'zgaruvchisidan olinadi."""
    global _db
    if client is None:
        uri = os.environ.get("MONGODB_URI")
        if not uri:
            raise RuntimeError("MONGODB_URI o'rnatilmagan. Railway Variables'ga qo'shing.")
        client = MongoClient(uri, serverSelectionTimeoutMS=15000)
    try:
        _db = client.get_default_database()
    except ConfigurationError:
        # URI ichida baza nomi yo'q bo'lsa
        _db = client[os.environ.get("MONGODB_DB", "shox_video_bot")]

    _db.command("ping")  # ulanishni tekshiradi
    _db.episodes.create_index([("number", ASCENDING), ("seq", ASCENDING)])
    _seed_plans()


# Boshlang'ich tariflar: (kun, narx). Faqat bir marta qo'shiladi, keyin admin
# 💰 Tariflar tugmasi orqali o'zgartirishi yoki o'chirishi mumkin.
DEFAULT_PLANS = ((30, 25000), (90, 45000), (365, 55000))


def _seed_plans() -> None:
    if _db.meta.find_one({"_id": "default_plans_v1"}):
        return
    existing = {d["days"] for d in _db.plans.find()}
    for days, price in DEFAULT_PLANS:
        if days not in existing:
            add_plan(days, price)
    _db.meta.insert_one({"_id": "default_plans_v1"})


def _next_id(name: str) -> int:
    doc = _db.counters.find_one_and_update(
        {"_id": name},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return doc["seq"]


# ---- raqamlar (oddiy video yoki serial) ----
def _title_dict(doc, count: int) -> dict:
    # Eski yozuvlarda "paid" va "kind" bo'lmasligi mumkin: narxdan va qismlar sonidan aniqlaymiz
    paid = doc.get("paid")
    if paid is None:
        paid = doc.get("price", 0) > 0
    kind = doc.get("kind") or ("serial" if count > 1 else "video")
    return {
        "number": doc["_id"],
        "name": doc["name"],
        "paid": bool(paid),
        "kind": kind,
        "poster": doc.get("poster"),
        "count": count,
    }


def get_title(number: str):
    doc = _db.titles.find_one({"_id": number})
    if doc is None:
        return None
    return _title_dict(doc, _db.episodes.count_documents({"number": number}))


def list_titles():
    counts = {
        row["_id"]: row["c"]
        for row in _db.episodes.aggregate([{"$group": {"_id": "$number", "c": {"$sum": 1}}}])
    }
    docs = sorted(_db.titles.find(), key=lambda d: int(d["_id"]))
    return [_title_dict(d, counts.get(d["_id"], 0)) for d in docs]


def create_title(number: str, name: str, paid: bool, kind: str,
                 poster: str | None = None) -> None:
    _db.titles.insert_one(
        {"_id": number, "name": name, "paid": paid, "kind": kind, "poster": poster}
    )


def set_poster(number: str, file_id: str) -> None:
    _db.titles.update_one({"_id": number}, {"$set": {"poster": file_id}})


def delete_title(number: str) -> None:
    _db.episodes.delete_many({"number": number})
    _db.titles.delete_one({"_id": number})


# ---- qismlar ----
def add_episode(number: str, file_id: str, kind: str):
    """Yangi qism qo'shadi va uning tartib raqamini qaytaradi.
    Limitga yetgan bo'lsa None qaytaradi."""
    count = _db.episodes.count_documents({"number": number})
    if count >= MAX_EPISODES:
        return None
    _db.episodes.insert_one(
        {"number": number, "seq": _next_id("episodes"), "file_id": file_id, "kind": kind}
    )
    return count + 1


def get_episode(number: str, ep: int):
    """ep — 1 dan boshlanadigan tartib raqami."""
    if ep < 1:
        return None
    cursor = (
        _db.episodes.find({"number": number}).sort("seq", ASCENDING).skip(ep - 1).limit(1)
    )
    for doc in cursor:
        return doc
    return None


def delete_episode(number: str, ep: int) -> bool:
    """Qismni o'chiradi (keyingi qismlar avtomatik bitta raqamga suriladi).
    Oxirgi qism o'chsa, butun raqam ham o'chiriladi."""
    row = get_episode(number, ep)
    if row is None:
        return False
    _db.episodes.delete_one({"_id": row["_id"]})
    t = get_title(number)
    if t is not None and t["count"] == 0:
        delete_title(number)
    return True


# ---- sozlamalar ----
def get_setting(key: str, default=None):
    d = _db.settings.find_one({"_id": key})
    return d["value"] if d else default


def set_setting(key: str, value) -> None:
    _db.settings.update_one({"_id": key}, {"$set": {"value": value}}, upsert=True)


# ---- foydalanuvchilar va statistika ----
def track_user(user_id: int, full_name: str, username) -> None:
    now = int(time.time())
    _db.users.update_one(
        {"_id": user_id},
        {"$set": {"last_seen": now, "name": full_name, "username": username},
         "$setOnInsert": {"first_seen": now}},
        upsert=True,
    )


def get_stats() -> dict:
    now = int(time.time())
    day = 86400
    return {
        "total": _db.users.count_documents({}),
        "new_today": _db.users.count_documents({"first_seen": {"$gte": now - day}}),
        "active_today": _db.users.count_documents({"last_seen": {"$gte": now - day}}),
        "active_7": _db.users.count_documents({"last_seen": {"$gte": now - 7 * day}}),
        "active_30": _db.users.count_documents({"last_seen": {"$gte": now - 30 * day}}),
        "subscribers": _db.subscriptions.count_documents({"expires_at": {"$gt": now}}),
        "titles": _db.titles.count_documents({}),
        "episodes": _db.episodes.count_documents({}),
    }


# ---- kartalar ----
def add_card(info: str) -> int:
    card_id = _next_id("cards")
    _db.cards.insert_one({"_id": card_id, "info": info})
    return card_id


def list_cards():
    return [{"id": d["_id"], "info": d["info"]} for d in _db.cards.find().sort("_id", ASCENDING)]


def delete_card(card_id: int) -> None:
    _db.cards.delete_one({"_id": card_id})


# ---- obuna tariflari ----
def add_plan(days: int, price: int) -> int:
    plan_id = _next_id("plans")
    _db.plans.insert_one({"_id": plan_id, "days": days, "price": price})
    return plan_id


def list_plans():
    docs = _db.plans.find().sort([("days", ASCENDING), ("_id", ASCENDING)])
    return [{"id": d["_id"], "days": d["days"], "price": d["price"]} for d in docs]


def get_plan(plan_id: int):
    d = _db.plans.find_one({"_id": plan_id})
    if d is None:
        return None
    return {"id": d["_id"], "days": d["days"], "price": d["price"]}


def delete_plan(plan_id: int) -> None:
    _db.plans.delete_one({"_id": plan_id})


# ---- to'lovlar ----
def create_payment(user_id: int, days: int, price: int, number: str) -> int:
    pid = _next_id("payments")
    _db.payments.insert_one({
        "_id": pid, "user_id": user_id, "days": days, "price": price,
        "number": number, "status": "pending",
    })
    return pid


def get_payment(payment_id: int):
    d = _db.payments.find_one({"_id": payment_id})
    if d is None:
        return None
    return {
        "id": d["_id"], "user_id": d["user_id"], "days": d.get("days", 0),
        "price": d.get("price", 0), "number": d.get("number", "0"), "status": d["status"],
    }


def set_payment_status(payment_id: int, status: str) -> None:
    _db.payments.update_one({"_id": payment_id}, {"$set": {"status": status}})


# ---- obunalar ----
def get_expiry(user_id: int):
    d = _db.subscriptions.find_one({"_id": user_id})
    return d["expires_at"] if d else None


def has_subscription(user_id: int) -> bool:
    exp = get_expiry(user_id)
    return exp is not None and exp > time.time()


def extend_subscription(user_id: int, days: int) -> int:
    """Obunani uzaytiradi (faol bo'lsa, tugash sanasiga qo'shadi) va yangi tugash vaqtini qaytaradi."""
    now = int(time.time())
    base = max(now, get_expiry(user_id) or 0)
    new_exp = base + days * 86400
    _db.subscriptions.update_one({"_id": user_id}, {"$set": {"expires_at": new_exp}}, upsert=True)
    return new_exp
