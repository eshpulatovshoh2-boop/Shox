import os
import sqlite3
from contextlib import contextmanager

DB_PATH = os.environ.get("DB_PATH", "bot.db")
MAX_EPISODES = 1000


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init() -> None:
    with db() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS titles (
                number     TEXT PRIMARY KEY,
                name       TEXT NOT NULL,
                price      INTEGER NOT NULL DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS episodes (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                number  TEXT NOT NULL,
                file_id TEXT NOT NULL,
                kind    TEXT NOT NULL DEFAULT 'video'
            );
            CREATE INDEX IF NOT EXISTS idx_episodes_number ON episodes(number);
            CREATE TABLE IF NOT EXISTS cards (
                id   INTEGER PRIMARY KEY AUTOINCREMENT,
                info TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS payments (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL,
                number     TEXT NOT NULL,
                status     TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS access (
                user_id INTEGER NOT NULL,
                number  TEXT NOT NULL,
                PRIMARY KEY (user_id, number)
            );
            """
        )


# ---- raqamlar (video yoki serial) ----
_TITLE_SQL = (
    "SELECT t.*, (SELECT COUNT(*) FROM episodes e WHERE e.number = t.number) AS count "
    "FROM titles t"
)


def get_title(number: str):
    with db() as c:
        return c.execute(_TITLE_SQL + " WHERE t.number = ?", (number,)).fetchone()


def list_titles():
    with db() as c:
        return c.execute(_TITLE_SQL + " ORDER BY CAST(t.number AS INTEGER)").fetchall()


def create_title(number: str, name: str, price: int) -> None:
    with db() as c:
        c.execute(
            "INSERT INTO titles (number, name, price) VALUES (?, ?, ?)",
            (number, name, price),
        )


def delete_title(number: str) -> None:
    with db() as c:
        c.execute("DELETE FROM episodes WHERE number = ?", (number,))
        c.execute("DELETE FROM titles WHERE number = ?", (number,))
        c.execute("DELETE FROM access WHERE number = ?", (number,))
        c.execute("DELETE FROM payments WHERE number = ?", (number,))


# ---- qismlar ----
def add_episode(number: str, file_id: str, kind: str):
    """Yangi qism qo'shadi va uning tartib raqamini qaytaradi.
    Limitga yetgan bo'lsa None qaytaradi."""
    with db() as c:
        count = c.execute(
            "SELECT COUNT(*) FROM episodes WHERE number = ?", (number,)
        ).fetchone()[0]
        if count >= MAX_EPISODES:
            return None
        c.execute(
            "INSERT INTO episodes (number, file_id, kind) VALUES (?, ?, ?)",
            (number, file_id, kind),
        )
        return count + 1


def get_episode(number: str, ep: int):
    """ep — 1 dan boshlanadigan tartib raqami."""
    with db() as c:
        return c.execute(
            "SELECT * FROM episodes WHERE number = ? ORDER BY id LIMIT 1 OFFSET ?",
            (number, ep - 1),
        ).fetchone()


def delete_episode(number: str, ep: int) -> bool:
    """Qismni o'chiradi (keyingi qismlar avtomatik bitta raqamga suriladi).
    Oxirgi qism o'chsa, butun raqam ham o'chiriladi."""
    row = get_episode(number, ep)
    if row is None:
        return False
    with db() as c:
        c.execute("DELETE FROM episodes WHERE id = ?", (row["id"],))
    t = get_title(number)
    if t is not None and t["count"] == 0:
        delete_title(number)
    return True


# ---- kartalar ----
def add_card(info: str) -> int:
    with db() as c:
        cur = c.execute("INSERT INTO cards (info) VALUES (?)", (info,))
        return cur.lastrowid


def list_cards():
    with db() as c:
        return c.execute("SELECT * FROM cards ORDER BY id").fetchall()


def delete_card(card_id: int) -> None:
    with db() as c:
        c.execute("DELETE FROM cards WHERE id = ?", (card_id,))


# ---- to'lovlar ----
def create_payment(user_id: int, number: str) -> int:
    with db() as c:
        cur = c.execute(
            "INSERT INTO payments (user_id, number) VALUES (?, ?)", (user_id, number)
        )
        return cur.lastrowid


def get_payment(payment_id: int):
    with db() as c:
        return c.execute(
            "SELECT * FROM payments WHERE id = ?", (payment_id,)
        ).fetchone()


def set_payment_status(payment_id: int, status: str) -> None:
    with db() as c:
        c.execute("UPDATE payments SET status = ? WHERE id = ?", (status, payment_id))


def grant_access(user_id: int, number: str) -> None:
    with db() as c:
        c.execute(
            "INSERT OR IGNORE INTO access (user_id, number) VALUES (?, ?)",
            (user_id, number),
        )


def has_access(user_id: int, number: str) -> bool:
    with db() as c:
        row = c.execute(
            "SELECT 1 FROM access WHERE user_id = ? AND number = ?", (user_id, number)
        ).fetchone()
        return row is not None
