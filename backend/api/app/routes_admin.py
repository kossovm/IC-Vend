"""Админ-API. Каждый запрос несёт заголовок X-Admin-Token. Удобно дёргать через /docs."""
import hashlib
import hmac
import secrets
import threading
import time
from datetime import date, timedelta

from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import kaspi as k
from . import media
from . import onec
from . import orders as svc
from . import stats
from .config import settings
from .db import get_db, utcnow
from .models import CELLS_PER_MACHINE, Cell, KaspiSession, Machine, Order


def require_admin(x_admin_token: str = Header(...)) -> None:
    if not settings.admin_token or not hmac.compare_digest(settings.admin_token, x_admin_token):
        raise HTTPException(401, "Неверный токен администратора")


router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


# ── Kaspi: вход кассира ──


class LoginStart(BaseModel):
    phone: str = Field(min_length=10, max_length=16, description="Номер кассира Kaspi Pay")


class LoginVerify(BaseModel):
    process_id: str
    otp: str = Field(min_length=4, max_length=8)


def _kaspi_call(fn, *args):
    try:
        return fn(*args)
    except k.KaspiError as e:
        raise HTTPException(502, str(e)) from e


@router.post("/kaspi/login/start")
def kaspi_login_start(body: LoginStart, kaspi: k.KaspiClient = Depends(k.get_kaspi)):
    """Шаг 1: Kaspi отправит SMS на номер кассира."""
    return _kaspi_call(kaspi.auth_start, body.phone)


@router.post("/kaspi/login/verify")
def kaspi_login_verify(
    body: LoginVerify, db: Session = Depends(get_db), kaspi: k.KaspiClient = Depends(k.get_kaspi)
):
    """Шаг 2: код из SMS. Сессия сохраняется и дальше используется всеми автоматами."""
    r = _kaspi_call(kaspi.auth_verify, body.process_id, body.otp)
    row = db.get(KaspiSession, 1) or KaspiSession(id=1, token_sn="", vtoken_secret="")
    row.token_sn = r["tokenSN"]
    row.vtoken_secret = r["vtokenSecret"]
    row.profile_id = str(r["profileId"]) if r.get("profileId") is not None else None
    row.org_name = r.get("orgName")
    row.phone = r.get("phone")
    row.updated_at = utcnow()
    db.merge(row)
    db.commit()
    return {"ok": True, "org_name": row.org_name, "phone": row.phone}


@router.get("/kaspi/status")
def kaspi_status(db: Session = Depends(get_db), kaspi: k.KaspiClient = Depends(k.get_kaspi)):
    """Жива ли сессия кассира (делает реальный запрос в Kaspi)."""
    row = db.get(KaspiSession, 1)
    if row is None:
        return {"connected": False, "active": False}
    try:
        active = kaspi.session_check(svc.get_creds(db))
    except k.KaspiError as e:
        return {"connected": True, "active": None, "error": str(e), "org_name": row.org_name}
    return {"connected": True, "active": active, "org_name": row.org_name, "since": row.updated_at.isoformat() + "Z"}


# ── автоматы и ячейки ──


class MachineCreate(BaseModel):
    code: str = Field(min_length=1, max_length=64, description="Например, заводской номер ZX20000901")
    name: str = ""


class MachineUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    monthly_cost: int | None = Field(default=None, ge=0, le=100_000_000, description="Аренда места, интернет и т.п. в месяц")
    support_phone: str | None = Field(default=None, max_length=32, description="Телефон помощи на экране автомата")
    service_pin: str | None = Field(
        default=None, pattern=r"^(\d{4,8})?$",
        description="Новый PIN сервисного режима, 4–8 цифр. Пустая строка — снять, тогда действует PIN на автомате",
    )


def pin_hash(salt: str, pin: str) -> str:
    """Так же считает автомат: SHA-256 от соли и PIN, в hex."""
    return hashlib.sha256((salt + pin).encode()).hexdigest()


class CellUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    price: int | None = Field(default=None, ge=0, le=1_000_000)
    cost: int | None = Field(default=None, ge=0, le=1_000_000, description="Себестоимость одной штуки")
    sku: str | None = Field(default=None, max_length=64, description="Код номенклатуры в 1С")
    stock: int | None = Field(default=None, ge=0, le=999)
    image_url: str | None = Field(default=None, max_length=500)
    enabled: bool | None = None


ONLINE_WINDOW = timedelta(seconds=90)


def _machine_view(db: Session, m: Machine, with_token: bool = False) -> dict:
    cells = db.scalars(select(Cell).where(Cell.machine_id == m.id).order_by(Cell.number)).all()
    out = {
        "id": m.id,
        "code": m.code,
        "name": m.name,
        "monthly_cost": m.monthly_cost or 0,
        "support_phone": m.support_phone or "",
        "pin_set": bool(m.pin_hash),
        "last_seen_at": m.last_seen_at.isoformat() + "Z" if m.last_seen_at else None,
        # Автомат спрашивает сервер каждые 5 с, а отметку мы обновляем раз в 30 с.
        "online": bool(m.last_seen_at and utcnow() - m.last_seen_at < ONLINE_WINDOW),
        "cells": [
            {
                "number": c.number, "title": c.title, "price": c.price, "cost": c.cost or 0, "sku": c.sku or "",
                "stock": c.stock,
                "image_url": c.image_url, "enabled": c.enabled,
            }
            for c in cells
        ],
    }
    if with_token:
        out["token"] = m.token
    return out


@router.post("/machines")
def create_machine(body: MachineCreate, db: Session = Depends(get_db)):
    """Создаёт автомат и 8 пустых ячеек. Токен из ответа вводится на автомате один раз."""
    if db.scalar(select(Machine).where(Machine.code == body.code)):
        raise HTTPException(409, "Автомат с таким кодом уже есть")
    m = Machine(code=body.code, name=body.name, token=secrets.token_urlsafe(32))
    db.add(m)
    db.flush()
    for n in range(1, CELLS_PER_MACHINE + 1):
        db.add(Cell(machine_id=m.id, number=n))
    db.commit()
    return _machine_view(db, m, with_token=True)


@router.get("/machines")
def list_machines(db: Session = Depends(get_db)):
    return [_machine_view(db, m) for m in db.scalars(select(Machine).order_by(Machine.id)).all()]


@router.put("/machines/{machine_id}")
def update_machine(machine_id: int, body: MachineUpdate, db: Session = Depends(get_db)):
    m = db.get(Machine, machine_id)
    if m is None:
        raise HTTPException(404, "Автомат не найден")
    data = body.model_dump(exclude_unset=True)
    if "service_pin" in data:
        pin = data.pop("service_pin") or ""
        if pin:
            m.pin_salt = secrets.token_hex(8)
            m.pin_hash = pin_hash(m.pin_salt, pin)
        else:
            m.pin_salt = m.pin_hash = None
    if "support_phone" in data:
        data["support_phone"] = (data["support_phone"] or "").strip() or None
    for field, value in data.items():
        setattr(m, field, value)
    db.commit()
    return _machine_view(db, m)


@router.post("/machines/{machine_id}/rotate-token")
def rotate_token(machine_id: int, db: Session = Depends(get_db)):
    m = db.get(Machine, machine_id)
    if m is None:
        raise HTTPException(404, "Автомат не найден")
    m.token = secrets.token_urlsafe(32)
    db.commit()
    return _machine_view(db, m, with_token=True)


def _cell(db: Session, machine_id: int, number: int) -> Cell:
    cell = db.scalar(select(Cell).where(Cell.machine_id == machine_id, Cell.number == number))
    if cell is None:
        raise HTTPException(404, "Нет такой ячейки")
    return cell


@router.put("/machines/{machine_id}/cells/{number}")
def update_cell(machine_id: int, number: int, body: CellUpdate, db: Session = Depends(get_db)):
    cell = _cell(db, machine_id, number)
    old_image = cell.image_url
    old_stock = cell.stock
    data = body.model_dump(exclude_unset=True)
    if "sku" in data:
        data["sku"] = (data["sku"] or "").strip() or None
    for field, value in data.items():
        setattr(cell, field, value)
    db.commit()
    if cell.image_url != old_image:
        media.delete_local(old_image)
    onec.record_stock(db, cell, old_stock, cell.stock, "admin")
    return _machine_view(db, db.get(Machine, machine_id))


@router.post("/machines/{machine_id}/cells/{number}/image")
def upload_cell_image(machine_id: int, number: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Фото товара. Сервер сам повернёт его по EXIF и уменьшит до 800 px."""
    cell = _cell(db, machine_id, number)
    data = file.file.read(media.MAX_UPLOAD + 1)
    try:
        url = media.save_product_image(data)
    except media.ImageError as e:
        raise HTTPException(400, str(e)) from e
    old_image = cell.image_url
    cell.image_url = url
    db.commit()
    media.delete_local(old_image)
    return _machine_view(db, db.get(Machine, machine_id))


@router.delete("/machines/{machine_id}/cells/{number}/image")
def delete_cell_image(machine_id: int, number: int, db: Session = Depends(get_db)):
    cell = _cell(db, machine_id, number)
    old_image = cell.image_url
    cell.image_url = None
    db.commit()
    media.delete_local(old_image)
    return _machine_view(db, db.get(Machine, machine_id))


# ── заказы ──


def _order_admin_view(o: Order) -> dict:
    iso = lambda d: d.isoformat() + "Z" if d else None  # noqa: E731
    return {
        "id": o.id, "number": o.id[:8].upper(), "machine_id": o.machine_id, "cell": o.cell_number,
        "title": o.title, "amount": o.amount, "cost": o.cost,
        "status": o.status, "kaspi_op_id": o.kaspi_op_id, "kaspi_status": o.kaspi_status,
        "created_at": iso(o.created_at), "paid_at": iso(o.paid_at), "finished_at": iso(o.finished_at),
        "dispensed_at": iso(o.dispensed_at), "refunded_at": iso(o.refunded_at),
        "refundable": bool(o.paid_at and o.kaspi_op_id and o.status in svc.REFUNDABLE_BY_ADMIN),
        "note": o.note,
    }


PROBLEM_STATUSES = [svc.NEEDS_REVIEW, svc.REFUND_FAILED, svc.REFUND_PENDING]


@router.get("/orders")
def list_orders(
    status: str | None = None,
    problems: bool = False,
    machine_id: int | None = None,
    q: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    """problems=true — только заказы, где нужен человек: needs_review, refund_failed, refund_pending.
    q — номер заказа (первые символы, как на экране автомата) или номер операции Kaspi."""
    query = select(Order).order_by(Order.created_at.desc()).limit(min(max(limit, 1), 500))
    if status:
        query = query.where(Order.status == status)
    if problems:
        query = query.where(Order.status.in_(PROBLEM_STATUSES))
    if machine_id is not None:
        query = query.where(Order.machine_id == machine_id)
    if q and q.strip():
        needle = q.strip().replace("%", "").replace("_", "")
        query = query.where(or_(Order.id.like(needle.lower() + "%"), Order.kaspi_op_id.like(needle + "%")))
    if date_from or date_to:
        start, end = stats.utc_bounds(date_from or date(2020, 1, 1), date_to or stats.today_kz())
        query = query.where(Order.created_at >= start, Order.created_at < end)
    return [_order_admin_view(o) for o in db.scalars(query).all()]


@router.post("/orders/{order_id}/recheck")
def recheck(order_id: str, db: Session = Depends(get_db), kaspi: k.KaspiClient = Depends(k.get_kaspi)):
    """Заново спросить Kaspi о платеже (для заказов в needs_review)."""
    o = db.get(Order, order_id)
    if o is None:
        raise HTTPException(404, "Заказ не найден")
    ok = svc.check_now(db, kaspi, o)
    return {"checked": ok, "order": _order_admin_view(o)}


class RefundBody(BaseModel):
    password: str = Field(min_length=1, max_length=200, description="Пароль администратора, вводится при каждом возврате")
    reason: str = Field(default="", max_length=300)


# Подбор пароля возврата: после 5 ошибок за 15 минут возвраты закрываются на 15 минут.
REFUND_MAX_FAILS = 5
REFUND_WINDOW = 15 * 60
_refund_fails: list[float] = []
_refund_lock = threading.Lock()


def check_refund_password(password: str) -> None:
    now = time.monotonic()
    with _refund_lock:
        _refund_fails[:] = [t for t in _refund_fails if now - t < REFUND_WINDOW]
        if len(_refund_fails) >= REFUND_MAX_FAILS:
            wait = int(REFUND_WINDOW - (now - _refund_fails[0])) // 60 + 1
            raise HTTPException(429, f"Слишком много неверных паролей. Возвраты закрыты ещё на {wait} мин.")
        ok = bool(settings.refund_password) and hmac.compare_digest(
            password.encode(), settings.refund_password.encode()
        )
        if not ok:
            _refund_fails.append(now)
            raise HTTPException(403, "Неверный пароль администратора")


@router.post("/orders/{order_id}/refund")
def refund(
    order_id: str,
    body: RefundBody,
    db: Session = Depends(get_db),
    kaspi: k.KaspiClient = Depends(k.get_kaspi),
):
    """Вернуть деньги покупателю на Kaspi. Работает для любого оплаченного заказа,
    в том числе выданного (жалоба покупателя). Остаток в ячейке не меняется.
    Каждый раз нужен пароль администратора (REFUND_PASSWORD, а если он не задан — ADMIN_TOKEN)."""
    o = db.get(Order, order_id)
    if o is None:
        raise HTTPException(404, "Заказ не найден")
    check_refund_password(body.password)
    if o.status not in svc.REFUNDABLE_BY_ADMIN:
        raise HTTPException(409, "По этому заказу деньги уже возвращены или возврат идёт")
    reason = body.reason.strip() or "без причины"
    ok = svc.refund_order(db, kaspi, o, f"возврат администратором: {reason}", by_admin=True)
    return {"refunded": ok, "order": _order_admin_view(o)}


class Resolve(BaseModel):
    status: str = Field(pattern="^(done|refunded|cancelled)$")
    note: str = ""


@router.post("/orders/{order_id}/resolve")
def resolve(order_id: str, body: Resolve, db: Session = Depends(get_db)):
    """Закрыть спорный заказ после ручной проверки (деньги при этом никуда не двигаются)."""
    o = db.get(Order, order_id)
    if o is None:
        raise HTTPException(404, "Заказ не найден")
    if o.status not in (svc.NEEDS_REVIEW, svc.REFUND_FAILED):
        raise HTTPException(409, "Вручную закрываются только заказы needs_review и refund_failed")
    now = utcnow()
    took_item = body.status == svc.DONE and o.dispensed_at is None
    o.status = body.status
    o.status_changed_at = now
    o.finished_at = now
    o.kaspi_closed = True
    if body.status == svc.DONE and o.dispensed_at is None:
        o.dispensed_at = now
    if body.status == svc.REFUNDED and o.refunded_at is None:
        o.refunded_at = now
    o.note = ((o.note or "") + f" | закрыт вручную: {body.note}").strip(" |")
    db.commit()
    if took_item:  # товар всё-таки выпал: снимаем его с остатка
        svc.take_from_stock(db, o)
    if o.status == svc.DONE:
        onec.record_sale(db, o)
    elif o.status == svc.REFUNDED:
        onec.record_refund(db, o, body.note)
    return _order_admin_view(o)


# ── статистика и финансы ──


def _period(date_from: date | None, date_to: date | None) -> tuple[date, date]:
    d_to = date_to or stats.today_kz()
    d_from = date_from or d_to - timedelta(days=6)
    if d_from > d_to:
        raise HTTPException(400, "Начало периода позже конца")
    if (d_to - d_from).days > 366:
        raise HTTPException(400, "Период не больше года")
    return d_from, d_to


@router.get("/stats")
def get_stats(
    date_from: date | None = None,
    date_to: date | None = None,
    machine_id: int | None = None,
    db: Session = Depends(get_db),
):
    """Продажи, выручка, себестоимость, комиссия, налоги и прибыль за период (дни по времени Казахстана).
    По умолчанию — последние 7 дней."""
    d_from, d_to = _period(date_from, date_to)
    return stats.compute(db, d_from, d_to, machine_id)


@router.get("/orders.csv")
def export_csv(
    date_from: date | None = None,
    date_to: date | None = None,
    machine_id: int | None = None,
    db: Session = Depends(get_db),
):
    d_from, d_to = _period(date_from, date_to)
    body = stats.orders_csv(db, d_from, d_to, machine_id)
    name = f"icvend_{d_from.isoformat()}_{d_to.isoformat()}.csv"
    return Response(
        body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/low-stock")
def get_low_stock(threshold: int = 2, db: Session = Depends(get_db)):
    """Включённые ячейки, где осталось threshold штук или меньше."""
    return stats.low_stock(db, max(threshold, 0))


class FinanceUpdate(BaseModel):
    tax_mode: str | None = Field(default=None, pattern="^(revenue|profit|none)$")
    tax_rate: float | None = Field(default=None, ge=0, le=50)
    vat_enabled: bool | None = None
    vat_rate: float | None = Field(default=None, ge=0, le=50)
    kaspi_fee_rate: float | None = Field(default=None, ge=0, le=20)


@router.get("/finance")
def get_finance(db: Session = Depends(get_db)):
    return stats.finance_view(stats.finance(db))


@router.put("/finance")
def put_finance(body: FinanceUpdate, db: Session = Depends(get_db)):
    """Налоговый режим и ставки. По умолчанию: упрощённая декларация 4% от дохода, без НДС, Kaspi 0,95%."""
    f = stats.finance(db)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(f, field, value)
    f.updated_at = utcnow()
    db.commit()
    return stats.finance_view(f)


# ── 1С ──


class OneCUpdate(BaseModel):
    enabled: bool | None = None
    mode: str | None = Field(default=None, pattern="^(push|pull)$")
    url: str | None = Field(default=None, max_length=500, description="Адрес HTTP-сервиса 1С для режима push")
    username: str | None = Field(default=None, max_length=200)
    password: str | None = Field(default=None, max_length=200, description="Пусто — не менять")


@router.get("/onec")
def onec_status(db: Session = Depends(get_db)):
    """Настройки обмена с 1С и состояние очереди."""
    return onec.status(db)


@router.put("/onec")
def onec_update(body: OneCUpdate, db: Session = Depends(get_db)):
    s = onec.settings(db)
    data = body.model_dump(exclude_unset=True)
    was_enabled = s.enabled
    if "url" in data:
        url = (data.pop("url") or "").strip()
        if url and not url.startswith(("http://", "https://")):
            raise HTTPException(400, "Адрес 1С должен начинаться с http:// или https://")
        s.url = url or None
    if "password" in data:
        pwd = data.pop("password")
        if pwd:
            s.password = pwd
    if "username" in data:
        s.username = (data.pop("username") or "").strip() or None
    for field, value in data.items():
        setattr(s, field, value)
    if s.mode == "pull" and not s.pull_token:
        s.pull_token = onec.new_pull_token()
    s.updated_at = utcnow()
    db.commit()
    if s.enabled and not was_enabled:
        onec.record_snapshot(db)  # 1С сразу узнаёт, что лежит в автоматах
    return onec.status(db)


@router.post("/onec/test")
def onec_test(db: Session = Depends(get_db)):
    """Отправляет в 1С тестовое событие type=ping (в очередь не попадает)."""
    return onec.ping(db)


@router.post("/onec/snapshot")
def onec_snapshot(db: Session = Depends(get_db)):
    if not onec.settings(db).enabled:
        raise HTTPException(409, "Сначала включите обмен с 1С")
    return {"added": onec.record_snapshot(db)}


class OneCExport(BaseModel):
    date_from: date
    date_to: date


@router.post("/onec/export")
def onec_export(body: OneCExport, db: Session = Depends(get_db)):
    """Поставить в очередь продажи и возвраты за прошлый период (то, что было до включения обмена)."""
    if not onec.settings(db).enabled:
        raise HTTPException(409, "Сначала включите обмен с 1С")
    d_from, d_to = _period(body.date_from, body.date_to)
    start, end = stats.utc_bounds(d_from, d_to)
    return {"added": onec.export_history(db, start, end)}


@router.post("/onec/retry")
def onec_retry(db: Session = Depends(get_db)):
    """Не ждать паузы после ошибки: попробовать отправить очередь сейчас."""
    from .models import OneCEvent

    for ev in db.scalars(select(OneCEvent).where(OneCEvent.sent_at.is_(None))).all():
        ev.next_try_at = utcnow()
    db.commit()
    return {"sent": onec.send_pending(db), **onec.status(db)}


@router.post("/onec/rotate-pull-token")
def onec_rotate(db: Session = Depends(get_db)):
    s = onec.settings(db)
    s.pull_token = onec.new_pull_token()
    db.commit()
    return onec.status(db)
