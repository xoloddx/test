"""Работа с SQLite через aiosqlite.

Каждая операция открывает отдельное соединение — для MVP этого достаточно,
а WAL-режим не даёт чтению блокировать запись.
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

import aiosqlite

BASE_DIR = Path(__file__).resolve().parent.parent


def _resolve_db_path() -> Path:
    """DB_PATH > DATA_DIR (BotHost) > папка проекта."""
    env_path = os.getenv("DB_PATH", "").strip()
    if env_path:
        return Path(env_path)
    data_dir = os.getenv("DATA_DIR", "").strip()
    if data_dir:
        return Path(data_dir) / "bot.db"
    return BASE_DIR / "bot.db"


DB_PATH = _resolve_db_path()

SCHEMA = """
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS services (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT    NOT NULL,
    price        INTEGER NOT NULL DEFAULT 0,
    duration_min INTEGER NOT NULL DEFAULT 60,
    is_active    INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS bookings (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    username   TEXT,
    name       TEXT    NOT NULL,
    phone      TEXT    NOT NULL,
    service_id INTEGER NOT NULL REFERENCES services(id),
    date       TEXT    NOT NULL,
    time       TEXT    NOT NULL,
    status     TEXT    NOT NULL DEFAULT 'pending'
               CHECK (status IN ('pending', 'confirmed', 'cancelled')),
    created_at TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_bookings_date ON bookings(date);
CREATE INDEX IF NOT EXISTS idx_bookings_user ON bookings(user_id);

-- Один слот = одна активная запись (отменённые слот не занимают).
CREATE UNIQUE INDEX IF NOT EXISTS idx_bookings_slot
    ON bookings(date, time) WHERE status != 'cancelled';

-- Пользователь не может записаться на одно время дважды.
CREATE UNIQUE INDEX IF NOT EXISTS idx_bookings_user_slot
    ON bookings(user_id, date, time) WHERE status != 'cancelled';
"""

SEED_SERVICES: tuple[tuple[str, int, int], ...] = (
    ("Стрижка", 1500, 60),
    ("Маникюр", 2000, 90),
    ("Консультация", 1000, 30),
)


@asynccontextmanager
async def _connect() -> AsyncIterator[aiosqlite.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = await aiosqlite.connect(DB_PATH)
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA foreign_keys = ON")
    await conn.execute("PRAGMA busy_timeout = 5000")
    try:
        yield conn
    finally:
        await conn.close()


async def init_db() -> None:
    """Создаёт таблицы и добавляет услуги-заглушки при первом запуске."""
    async with _connect() as conn:
        await conn.executescript(SCHEMA)
        async with conn.execute("SELECT COUNT(*) AS cnt FROM services") as cur:
            row = await cur.fetchone()
        if row is not None and int(row["cnt"]) == 0:
            await conn.executemany(
                "INSERT INTO services (name, price, duration_min) VALUES (?, ?, ?)",
                SEED_SERVICES,
            )
        await conn.commit()


async def get_services() -> list[dict[str, Any]]:
    async with _connect() as conn:
        async with conn.execute(
            "SELECT id, name, price, duration_min FROM services "
            "WHERE is_active = 1 ORDER BY id"
        ) as cur:
            rows = await cur.fetchall()
    return [dict(row) for row in rows]


async def get_service(service_id: int) -> dict[str, Any] | None:
    async with _connect() as conn:
        async with conn.execute(
            "SELECT id, name, price, duration_min FROM services "
            "WHERE id = ? AND is_active = 1",
            (service_id,),
        ) as cur:
            row = await cur.fetchone()
    return dict(row) if row else None


async def get_booked_times(booking_date: str) -> set[str]:
    """Время, занятое активными записями на указанную дату."""
    async with _connect() as conn:
        async with conn.execute(
            "SELECT time FROM bookings "
            "WHERE date = ? AND status IN ('pending', 'confirmed')",
            (booking_date,),
        ) as cur:
            rows = await cur.fetchall()
    return {str(row["time"]) for row in rows}


async def user_has_booking_at(
    user_id: int, booking_date: str, booking_time: str
) -> bool:
    async with _connect() as conn:
        async with conn.execute(
            "SELECT 1 FROM bookings "
            "WHERE user_id = ? AND date = ? AND time = ? "
            "AND status != 'cancelled' LIMIT 1",
            (user_id, booking_date, booking_time),
        ) as cur:
            return await cur.fetchone() is not None


async def create_booking(
    *,
    user_id: int,
    username: str | None,
    name: str,
    phone: str,
    service_id: int,
    booking_date: str,
    booking_time: str,
) -> int:
    """Создаёт запись. При конфликте слота бросает sqlite3.IntegrityError."""
    async with _connect() as conn:
        async with conn.execute(
            "INSERT INTO bookings "
            "(user_id, username, name, phone, service_id, date, time) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                username,
                name,
                phone,
                service_id,
                booking_date,
                booking_time,
            ),
        ) as cur:
            await conn.commit()
            return int(cur.lastrowid or 0)


async def get_user_bookings(user_id: int) -> list[dict[str, Any]]:
    async with _connect() as conn:
        async with conn.execute(
            "SELECT b.*, s.name AS service_name, s.price AS price "
            "FROM bookings b JOIN services s ON s.id = b.service_id "
            "WHERE b.user_id = ? AND b.status != 'cancelled' "
            "ORDER BY b.date, b.time",
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
    return [dict(row) for row in rows]


async def get_booking(booking_id: int) -> dict[str, Any] | None:
    async with _connect() as conn:
        async with conn.execute(
            "SELECT b.*, s.name AS service_name, s.price AS price "
            "FROM bookings b JOIN services s ON s.id = b.service_id "
            "WHERE b.id = ?",
            (booking_id,),
        ) as cur:
            row = await cur.fetchone()
    return dict(row) if row else None


async def cancel_booking(booking_id: int, user_id: int | None = None) -> bool:
    """Отменяет запись. user_id ограничивает отмену владельцем."""
    sql = (
        "UPDATE bookings SET status = 'cancelled' "
        "WHERE id = ? AND status != 'cancelled'"
    )
    params: list[Any] = [booking_id]
    if user_id is not None:
        sql += " AND user_id = ?"
        params.append(user_id)
    async with _connect() as conn:
        async with conn.execute(sql, params) as cur:
            await conn.commit()
            return cur.rowcount > 0


async def set_booking_status(booking_id: int, status: str) -> bool:
    """pending → confirmed/cancelled, confirmed → cancelled."""
    if status == "confirmed":
        sql = (
            "UPDATE bookings SET status = 'confirmed' "
            "WHERE id = ? AND status = 'pending'"
        )
    elif status == "cancelled":
        sql = (
            "UPDATE bookings SET status = 'cancelled' "
            "WHERE id = ? AND status IN ('pending', 'confirmed')"
        )
    else:
        raise ValueError(f"Недопустимый статус: {status}")

    async with _connect() as conn:
        async with conn.execute(sql, (booking_id,)) as cur:
            await conn.commit()
            return cur.rowcount > 0


async def get_bookings_by_date(booking_date: str) -> list[dict[str, Any]]:
    """Активные записи на дату, по времени."""
    async with _connect() as conn:
        async with conn.execute(
            "SELECT b.*, s.name AS service_name, s.price AS price "
            "FROM bookings b JOIN services s ON s.id = b.service_id "
            "WHERE b.date = ? AND b.status != 'cancelled' "
            "ORDER BY b.time",
            (booking_date,),
        ) as cur:
            rows = await cur.fetchall()
    return [dict(row) for row in rows]


async def get_recent_bookings(limit: int = 30) -> list[dict[str, Any]]:
    async with _connect() as conn:
        async with conn.execute(
            "SELECT b.*, s.name AS service_name, s.price AS price "
            "FROM bookings b JOIN services s ON s.id = b.service_id "
            "ORDER BY b.date DESC, b.time DESC, b.id DESC LIMIT ?",
            (limit,),
        ) as cur:
            rows = await cur.fetchall()
    return [dict(row) for row in rows]


async def add_service(name: str, price: int, duration_min: int) -> int:
    async with _connect() as conn:
        async with conn.execute(
            "INSERT INTO services (name, price, duration_min) VALUES (?, ?, ?)",
            (name, price, duration_min),
        ) as cur:
            await conn.commit()
            return int(cur.lastrowid or 0)


async def service_has_active_bookings(service_id: int) -> bool:
    async with _connect() as conn:
        async with conn.execute(
            "SELECT 1 FROM bookings "
            "WHERE service_id = ? AND status IN ('pending', 'confirmed') LIMIT 1",
            (service_id,),
        ) as cur:
            return await cur.fetchone() is not None


async def delete_service(service_id: int) -> bool:
    """Мягкое удаление: услуга скрывается, история записей сохраняется."""
    async with _connect() as conn:
        async with conn.execute(
            "UPDATE services SET is_active = 0 "
            "WHERE id = ? AND is_active = 1",
            (service_id,),
        ) as cur:
            await conn.commit()
            return cur.rowcount > 0


async def get_all_user_ids() -> list[int]:
    async with _connect() as conn:
        async with conn.execute(
            "SELECT DISTINCT user_id FROM bookings"
        ) as cur:
            rows = await cur.fetchall()
    return [int(row["user_id"]) for row in rows]
