"""Добавляет новые колонки в уже существующую базу.

create_all создаёт только недостающие таблицы, а колонки в старых таблицах не трогает.
Здесь — только добавления nullable-колонок: это безопасно и в Postgres, и в SQLite.
"""
import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

log = logging.getLogger("icvend.migrate")

NEW_COLUMNS = {
    "machines": [
        ("monthly_cost", "INTEGER"), ("support_phone", "VARCHAR(32)"),
        ("pin_salt", "VARCHAR(32)"), ("pin_hash", "VARCHAR(64)"),
    ],
    "cells": [("cost", "INTEGER"), ("sku", "VARCHAR(64)")],
    "orders": [
        ("cost", "INTEGER"), ("dispensed_at", "TIMESTAMP"), ("refunded_at", "TIMESTAMP"), ("sku", "VARCHAR(64)"),
    ],
}


def migrate(engine: Engine) -> list[str]:
    added = []
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, columns in NEW_COLUMNS.items():
            if not insp.has_table(table):
                continue
            have = {c["name"] for c in insp.get_columns(table)}
            for name, sql_type in columns:
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}"))
                    added.append(f"{table}.{name}")
        if "orders.dispensed_at" in added:
            # Старые выданные заказы: момент выдачи = момент завершения.
            conn.execute(text("UPDATE orders SET dispensed_at = finished_at WHERE status = 'done'"))
        if "orders.refunded_at" in added:
            conn.execute(text("UPDATE orders SET refunded_at = finished_at WHERE status = 'refunded'"))
    if added:
        log.info("добавлены колонки: %s", ", ".join(added))
    return added
