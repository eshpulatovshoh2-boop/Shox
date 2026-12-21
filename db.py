import os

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
    _db.access.create_index([("user_id", ASCENDING), ("number", ASCENDING)], unique=True)


def _next_id(name: str) -> int:
    doc = _db.counters.find_one_and_update(
        {"_id": name},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return doc["seq"]


# ---- raqamlar (video yoki serial) ----
def _title_dict(doc, count: int) -> dict:
    return {
        "number": doc["_id"],
        "name": doc["name"],
        "price": doc["price"],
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


def create_title(number: str, name: str, price: int, poster: str | None = None) -> None:
    _db.titles.insert_one({"_id": number, "name": name, "price": price, "poster": poster})


def set_poster(number: str, file_id: str) -> None:
    _db.titles.update_one({"_id": number}, {"$set": {"poster": file_id}})


def delete_title(number: str) -> None:
    _db.episodes.delete_many({"number": number})
    _db.titles.delete_one({"_id": number})
    _db.access.delete_many({"number": number})
    _db.payments.delete_many({"number": number})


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


# ---- kartalar ----
def add_card(info: str) -> int:
    card_id = _next_id("cards")
    _db.cards.insert_one({"_id": card_id, "info": info})
    return card_id


def list_cards():
    return [{"id": d["_id"], "info": d["info"]} for d in _db.cards.find().sort("_id", ASCENDING)]


def delete_card(card_id: int) -> None:
    _db.cards.delete_one({"_id": card_id})


# ---- to'lovlar ----
def create_payment(user_id: int, number: str) -> int:
    pid = _next_id("payments")
    _db.payments.insert_one(
        {"_id": pid, "user_id": user_id, "number": number, "status": "pending"}
    )
    return pid


def get_payment(payment_id: int):
    d = _db.payments.find_one({"_id": payment_id})
    if d is None:
        return None
    return {"id": d["_id"], "user_id": d["user_id"], "number": d["number"], "status": d["status"]}


def set_payment_status(payment_id: int, status: str) -> None:
    _db.payments.update_one({"_id": payment_id}, {"$set": {"status": status}})


def grant_access(user_id: int, number: str) -> None:
    _db.access.update_one(
        {"user_id": user_id, "number": number},
        {"$setOnInsert": {"user_id": user_id, "number": number}},
        upsert=True,
    )


def has_access(user_id: int, number: str) -> bool:
    return _db.access.count_documents({"user_id": user_id, "number": number}, limit=1) > 0
