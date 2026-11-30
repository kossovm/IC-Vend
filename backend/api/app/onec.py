"""Обмен с 1С.

Каждая продажа, возврат за выданный товар и изменение остатка становятся событием в очереди (таблица onec_events).
Дальше два режима:
    push — сервер сам отправляет события по одному в HTTP-сервис 1С (POST JSON) и повторяет, пока 1С не ответит 2xx;
    pull — 1С сама забирает события по курсору: GET /api/onec/events?after=<последний обработанный id>.
Порядок событий сохраняется: пока первое в очереди не принято, следующие не отправляются.
Формат описан в app/admin/1c_integration.md (его же отдаёт /admin/1c.md).
"""
import json
import logging
import secrets
import uuid
from datetime import timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import utcnow
from .models import Cell, Machine, OneCEvent, OneCSettings, Order

log = logging.getLogger("icvend.onec")

KZ = timezone(timedelta(hours=5))
BATCH = 20
MAX_BACKOFF = timedelta(minutes=30)


def settings(db: Session) -> OneCSettings:
    row = db.get(OneCSettings, 1)
    if row is None:
        row = OneCSettings(id=1, enabled=False, mode="push")
        db.add(row)
        db.commit()
    return row


def iso(dt) -> str | None:
    """Время Казахстана с поясом: 2026-11-30T15:20:11+05:00."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc).astimezone(KZ).replace(microsecond=0).isoformat()


def _machine(db: Session, machine_id: int) -> dict:
    m = db.get(Machine, machine_id)
    return {"id": machine_id, "code": m.code if m else "", "name": (m.name if m else "") or ""}


def _enqueue(db: Session, event_id: str, type_: str, body: dict) -> bool:
    """Ставит событие в очередь. Повтор с тем же event_id ничего не делает. True — добавлено."""
    if not settings(db).enabled:
        return False
    if db.scalar(select(OneCEvent.id).where(OneCEvent.event_id == event_id)) is not None:
        return False
    now = utcnow()
    payload = {"event_id": event_id, "type": type_, "created_at": iso(now), **body}
    db.add(OneCEvent(event_id=event_id, type=type_, payload=json.dumps(payload, ensure_ascii=False),
                     created_at=now, next_try_at=now, attempts=0))
    try:
        db.commit()
    except IntegrityError:  # то же событие добавили параллельно
        db.rollback()
        return False
    return True


def _cell(db: Session, machine_id: int, number: int) -> Cell | None:
    return db.scalar(select(Cell).where(Cell.machine_id == machine_id, Cell.number == number))


def _order_body(db: Session, o: Order) -> dict:
    free = o.amount == 0 and not o.kaspi_op_id
    cell = _cell(db, o.machine_id, o.cell_number)
    return {
        "machine": _machine(db, o.machine_id),
        "order": {
            "id": o.id,
            "number": o.id[:8].upper(),
            "payment": "free" if free else "kaspi_qr",
            "kaspi_operation": o.kaspi_op_id,
            "paid_at": iso(o.paid_at),
            "dispensed_at": iso(o.dispensed_at),
        },
        "item": {
            "cell": o.cell_number,
            "title": o.title,
            "sku": o.sku or (cell.sku if cell else None),
            "quantity": 1,
            "price": o.amount,
            "cost": o.cost,
        },
        "stock_after": cell.stock if cell else None,
    }


# ── события ──


def record_sale(db: Session, o: Order) -> bool:
    """Товар выдан покупателю (одна штука)."""
    return _enqueue(db, f"sale-{o.id}", "sale", _order_body(db, o))


def record_refund(db: Session, o: Order, reason: str | None = None) -> bool:
    """Деньги вернули за уже выданный товар: в 1С это возврат по продаже. Товар в автомат не вернулся."""
    if o.dispensed_at is None:
        return False  # продажи не было — в 1С нечего сторнировать
    body = _order_body(db, o)
    body["order"]["refunded_at"] = iso(o.refunded_at)
    body["order"]["reason"] = reason or o.note
    return _enqueue(db, f"refund-{o.id}", "refund", body)


def record_stock(db: Session, cell: Cell, before: int, after: int, source: str) -> bool:
    """Остаток в ячейке изменили руками: пополнение (source=admin|machine) или корректировка."""
    if before == after:
        return False
    return _enqueue(db, f"stock-{uuid.uuid4().hex}", "stock", {
        "machine": _machine(db, cell.machine_id),
        "item": {"cell": cell.number, "title": cell.title, "sku": cell.sku},
        "stock_before": before,
        "stock_after": after,
        "delta": after - before,
        "source": source,
    })


def record_snapshot(db: Session) -> int:
    """Текущие остатки всех автоматов, по событию на автомат. Для сверки и первого заполнения."""
    added = 0
    for m in db.scalars(select(Machine).order_by(Machine.id)).all():
        cells = db.scalars(select(Cell).where(Cell.machine_id == m.id).order_by(Cell.number)).all()
        added += _enqueue(db, f"snapshot-{uuid.uuid4().hex}", "stock_snapshot", {
            "machine": _machine(db, m.id),
            "cells": [
                {"cell": c.number, "title": c.title, "sku": c.sku, "stock": c.stock, "price": c.price, "enabled": c.enabled}
                for c in cells
            ],
        })
    return added


def export_history(db: Session, start, end) -> int:
    """Ставит в очередь продажи и возвраты за период (UTC-границы). Уже отправленные не повторяются."""
    from . import orders as svc

    added = 0
    rows = db.scalars(
        select(Order).where(Order.dispensed_at.is_not(None), Order.dispensed_at >= start, Order.dispensed_at < end)
        .order_by(Order.dispensed_at)
    ).all()
    for o in rows:
        if o.status in (svc.DONE, svc.REFUNDED, svc.REFUND_PENDING, svc.REFUND_FAILED):
            added += record_sale(db, o)
        if o.status == svc.REFUNDED:
            added += record_refund(db, o)
    return added


# ── отправка (push) ──


def _post(client: httpx.Client, s: OneCSettings, payload: str, event_id: str) -> tuple[bool, str]:
    auth = (s.username, s.password or "") if s.username else None
    try:
        r = client.post(
            s.url,
            content=payload.encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8", "X-Event-Id": event_id},
            auth=auth,
            timeout=15,
        )
    except httpx.HTTPError as e:
        return False, f"нет связи с 1С: {e.__class__.__name__}"
    # 409 — 1С уже знает это событие (повтор после потерянного ответа): считаем доставленным.
    if 200 <= r.status_code < 300 or r.status_code == 409:
        return True, ""
    return False, f"1С ответила {r.status_code}: {r.text[:300]}"


def send_pending(db: Session, client: httpx.Client | None = None) -> int:
    """Отправляет очередь по порядку. Возвращает число доставленных событий."""
    s = settings(db)
    if not s.enabled or s.mode != "push" or not s.url:
        return 0
    now = utcnow()
    events = db.scalars(select(OneCEvent).where(OneCEvent.sent_at.is_(None)).order_by(OneCEvent.id).limit(BATCH)).all()
    if not events or events[0].next_try_at > now:
        return 0
    own = client is None
    client = client or httpx.Client()
    sent = 0
    try:
        for ev in events:
            ok, err = _post(client, s, ev.payload, ev.event_id)
            if not ok:
                ev.attempts += 1
                ev.last_error = err
                ev.next_try_at = utcnow() + min(timedelta(seconds=10 * 2 ** min(ev.attempts - 1, 10)), MAX_BACKOFF)
                db.commit()
                log.warning("1С не приняла %s: %s", ev.event_id, err)
                break  # порядок важен: следующие ждут, пока пройдёт это
            ev.sent_at = utcnow()
            ev.last_error = None
            db.commit()
            sent += 1
    finally:
        if own:
            client.close()
    return sent


def ping(db: Session, client: httpx.Client | None = None) -> dict:
    s = settings(db)
    if not s.url:
        return {"ok": False, "detail": "Не указан адрес HTTP-сервиса 1С"}
    event_id = f"ping-{uuid.uuid4().hex}"
    payload = json.dumps({"event_id": event_id, "type": "ping", "created_at": iso(utcnow())})
    own = client is None
    client = client or httpx.Client()
    try:
        ok, err = _post(client, s, payload, event_id)
    finally:
        if own:
            client.close()
    return {"ok": ok, "detail": "1С приняла тестовое событие" if ok else err}


# ── забор (pull) ──


def pull(db: Session, after: int, limit: int) -> list[dict]:
    """1С сообщает номер последнего обработанного события (after) и получает следующие.
    Всё, что ≤ after, считается доставленным."""
    now = utcnow()
    for ev in db.scalars(select(OneCEvent).where(OneCEvent.id <= after, OneCEvent.sent_at.is_(None))).all():
        ev.sent_at = now
    db.commit()
    rows = db.scalars(select(OneCEvent).where(OneCEvent.id > after).order_by(OneCEvent.id).limit(limit)).all()
    return [{"seq": ev.id, **json.loads(ev.payload)} for ev in rows]


def new_pull_token() -> str:
    return secrets.token_urlsafe(32)


def status(db: Session) -> dict:
    s = settings(db)
    pending = db.scalars(select(OneCEvent).where(OneCEvent.sent_at.is_(None)).order_by(OneCEvent.id)).all()
    last_sent = db.scalar(select(OneCEvent).where(OneCEvent.sent_at.is_not(None)).order_by(OneCEvent.sent_at.desc()))
    recent = db.scalars(select(OneCEvent).order_by(OneCEvent.id.desc()).limit(30)).all()
    head = pending[0] if pending else None
    return {
        "enabled": s.enabled,
        "mode": s.mode,
        "url": s.url or "",
        "username": s.username or "",
        "password_set": bool(s.password),
        "pull_token": s.pull_token if s.mode == "pull" else None,
        "pending": len(pending),
        "error": head.last_error if head and head.attempts else None,
        "next_try_at": iso(head.next_try_at) if head and head.attempts else None,
        "last_sent_at": iso(last_sent.sent_at) if last_sent else None,
        "recent": [
            {
                "seq": ev.id, "event_id": ev.event_id, "type": ev.type, "created_at": iso(ev.created_at),
                "sent_at": iso(ev.sent_at), "attempts": ev.attempts, "error": ev.last_error,
                "summary": _summary(ev),
            }
            for ev in recent
        ],
    }


def _summary(ev: OneCEvent) -> str:
    p = json.loads(ev.payload)
    item = p.get("item") or {}
    if ev.type == "sale":
        return f"{item.get('title') or 'ячейка ' + str(item.get('cell'))}, {item.get('price')} ₸"
    if ev.type == "refund":
        return f"возврат: {item.get('title')}, {item.get('price')} ₸"
    if ev.type == "stock":
        return f"{item.get('title') or 'ячейка ' + str(item.get('cell'))}: {p.get('stock_before')} → {p.get('stock_after')}"
    if ev.type == "stock_snapshot":
        return f"остатки автомата {p.get('machine', {}).get('name') or p.get('machine', {}).get('code')}"
    return ev.type
