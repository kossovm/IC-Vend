"""Статистика продаж, прибыль и налоги.

Как считается (все суммы в тенге):
    выручка         = сумма выданных заказов (status done)
    НДС             = выручка × ставка / (100 + ставка), если компания плательщик НДС (цены его включают)
    комиссия Kaspi  = выручка × ставка комиссии
    себестоимость   = себестоимость выданных товаров
    потери          = себестоимость товаров, которые выдали, а деньги потом вернули
    бесплатно       = себестоимость товаров с ценой 0 (раздача)
    валовая прибыль = выручка − НДС − комиссия − себестоимость − потери − бесплатно
    пост. расходы   = расходы точек в месяц × дни периода / 30,44
    налог           = % от (выручка − НДС) или % от прибыли до налога, по настройкам
    чистая прибыль  = валовая прибыль − пост. расходы − налог

День заказа — день оплаты (или создания, если не оплачен) по времени Казахстана (UTC+5).
"""
import csv
import io
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import orders as svc
from .models import Cell, FinanceSettings, Machine, Order

# С 1 марта 2024 года во всём Казахстане одно время, UTC+5.
KZ = timezone(timedelta(hours=5))
DAYS_PER_MONTH = 365.25 / 12
UNRESOLVED = [svc.NEEDS_REVIEW, svc.REFUND_FAILED, svc.REFUND_PENDING]


def finance(db: Session) -> FinanceSettings:
    row = db.get(FinanceSettings, 1)
    if row is None:
        row = FinanceSettings(id=1)
        db.add(row)
        db.commit()
    return row


def local(dt: datetime) -> datetime:
    """Наше время в базе — UTC без tzinfo."""
    return dt.replace(tzinfo=timezone.utc).astimezone(KZ)


def today_kz() -> date:
    return datetime.now(KZ).date()


def utc_bounds(d_from: date, d_to: date) -> tuple[datetime, datetime]:
    start = datetime.combine(d_from, datetime.min.time(), KZ).astimezone(timezone.utc).replace(tzinfo=None)
    end = datetime.combine(d_to + timedelta(days=1), datetime.min.time(), KZ).astimezone(timezone.utc).replace(tzinfo=None)
    return start, end


def order_moment(o: Order) -> datetime:
    return o.paid_at or o.created_at


def orders_in_period(db: Session, d_from: date, d_to: date, machine_id: int | None) -> list[Order]:
    start, end = utc_bounds(d_from, d_to)
    # Оплата бывает позже создания: берём с запасом и фильтруем по моменту оплаты.
    q = select(Order).where(Order.created_at >= start - timedelta(hours=1), Order.created_at < end)
    if machine_id is not None:
        q = q.where(Order.machine_id == machine_id)
    return [o for o in db.scalars(q).all() if start <= order_moment(o) < end]


class Bucket:
    __slots__ = ("sales", "revenue", "cogs", "losses", "refunds", "refunds_amount", "cost_missing", "free", "free_cost")

    def __init__(self):
        self.sales = self.revenue = self.cogs = self.losses = 0
        self.refunds = self.refunds_amount = self.cost_missing = 0
        self.free = self.free_cost = 0

    def add(self, o: Order) -> None:
        if o.status == svc.DONE and svc.is_free(o):
            self.free += 1
            self.free_cost += o.cost or 0
            if o.cost is None:
                self.cost_missing += 1
        elif o.status == svc.DONE:
            self.sales += 1
            self.revenue += o.amount
            self.cogs += o.cost or 0
            if o.cost is None:
                self.cost_missing += 1
        elif o.status == svc.REFUNDED:
            self.refunds += 1
            self.refunds_amount += o.amount
            if o.dispensed_at is not None:  # товар ушёл, а деньги вернули
                self.losses += o.cost or 0

    def view(self, f: FinanceSettings) -> dict:
        vat = vat_of(self.revenue, f)
        fee = round(self.revenue * f.kaspi_fee_rate / 100)
        gross = self.revenue - vat - fee - self.cogs - self.losses - self.free_cost
        net_revenue = self.revenue - vat
        return {
            "sales": self.sales,
            "revenue": self.revenue,
            "avg_check": round(self.revenue / self.sales) if self.sales else 0,
            "vat": vat,
            "kaspi_fee": fee,
            "cogs": self.cogs,
            "losses": self.losses,
            "gross_profit": gross,
            "margin": round(gross / net_revenue * 100, 1) if net_revenue else None,
            "refunds": self.refunds,
            "refunds_amount": self.refunds_amount,
            "cost_missing": self.cost_missing,
            "free": self.free,
            "free_cost": self.free_cost,
        }


def vat_of(revenue: int, f: FinanceSettings) -> int:
    if not f.vat_enabled or f.vat_rate <= 0:
        return 0
    return round(revenue * f.vat_rate / (100 + f.vat_rate))


def tax_of(net_revenue: int, profit_before_tax: int, f: FinanceSettings) -> int:
    if f.tax_mode == "revenue":
        return round(max(net_revenue, 0) * f.tax_rate / 100)
    if f.tax_mode == "profit":
        return round(max(profit_before_tax, 0) * f.tax_rate / 100)
    return 0


def compute(db: Session, d_from: date, d_to: date, machine_id: int | None = None) -> dict:
    f = finance(db)
    orders = orders_in_period(db, d_from, d_to, machine_id)
    machines = {m.id: m for m in db.scalars(select(Machine)).all()}

    total = Bucket()
    by_day: dict[date, Bucket] = defaultdict(Bucket)
    by_machine: dict[int, Bucket] = defaultdict(Bucket)
    by_product: dict[str, Bucket] = defaultdict(Bucket)
    product_names: dict[str, str] = {}
    by_hour = [[0, 0] for _ in range(24)]  # продажи, выручка
    qr_created = paid = unresolved = unresolved_amount = 0

    for o in orders:
        if o.kaspi_op_id:  # бесплатные заказы QR не показывают
            qr_created += 1
            if o.paid_at:
                paid += 1
        if o.status in UNRESOLVED:
            unresolved += 1
            unresolved_amount += o.amount
        t = local(order_moment(o))
        total.add(o)
        by_day[t.date()].add(o)
        by_machine[o.machine_id].add(o)
        key = (o.title or f"Ячейка {o.cell_number}").strip().lower()
        product_names.setdefault(key, (o.title or f"Ячейка {o.cell_number}").strip())
        by_product[key].add(o)
        if o.status == svc.DONE and not svc.is_free(o):
            by_hour[t.hour][0] += 1
            by_hour[t.hour][1] += o.amount

    tv = total.view(f)

    # Постоянные расходы: только прошедшие дни периода (будущие ещё не наступили).
    last_day = min(d_to, today_kz())
    days = max((last_day - d_from).days + 1, 0)
    scope = [machines[machine_id]] if machine_id in machines else list(machines.values())
    fixed = round(sum((m.monthly_cost or 0) for m in scope) * days / DAYS_PER_MONTH)

    profit_before_tax = tv["gross_profit"] - fixed
    tax = tax_of(tv["revenue"] - tv["vat"], profit_before_tax, f)
    tv.update(
        qr_created=qr_created,
        paid=paid,
        conversion=round(paid / qr_created * 100, 1) if qr_created else None,
        unresolved=unresolved,
        unresolved_amount=unresolved_amount,
        fixed_costs=fixed,
        profit_before_tax=profit_before_tax,
        tax=tax,
        net_profit=profit_before_tax - tax,
    )

    day_list = []
    d = d_from
    while d <= d_to and len(day_list) < 400:
        day_list.append({"date": d.isoformat(), **by_day[d].view(f)})
        d += timedelta(days=1)

    machine_list = []
    for mid in sorted(set(by_machine) | {m.id for m in scope}):
        m = machines.get(mid)
        machine_list.append({"machine_id": mid, "name": (m.name or m.code) if m else f"#{mid}", **by_machine[mid].view(f)})

    product_list = [{"title": product_names[k], **b.view(f)} for k, b in by_product.items() if b.sales or b.refunds or b.free]
    product_list.sort(key=lambda p: (-p["revenue"], p["title"]))

    return {
        "from": d_from.isoformat(),
        "to": d_to.isoformat(),
        "machine_id": machine_id,
        "settings": finance_view(f),
        "totals": tv,
        "by_day": day_list,
        "by_machine": machine_list,
        "by_product": product_list,
        "by_hour": [{"hour": h, "sales": s, "revenue": r} for h, (s, r) in enumerate(by_hour)],
    }


def finance_view(f: FinanceSettings) -> dict:
    return {
        "tax_mode": f.tax_mode, "tax_rate": f.tax_rate, "vat_enabled": f.vat_enabled,
        "vat_rate": f.vat_rate, "kaspi_fee_rate": f.kaspi_fee_rate,
    }


def low_stock(db: Session, threshold: int) -> list[dict]:
    machines = {m.id: m for m in db.scalars(select(Machine)).all()}
    cells = db.scalars(
        select(Cell).where(Cell.enabled.is_(True), Cell.stock <= threshold).order_by(Cell.machine_id, Cell.number)
    ).all()
    return [
        {
            "machine_id": c.machine_id,
            "machine": (machines[c.machine_id].name or machines[c.machine_id].code) if c.machine_id in machines else "",
            "number": c.number, "title": c.title, "stock": c.stock,
        }
        for c in cells
    ]


STATUS_RU = {
    svc.AWAITING: "ждёт оплату", svc.PAID: "оплачен", svc.DISPENSING: "выдаётся", svc.DONE: "выдан",
    svc.CANCELLED: "отменён", svc.EXPIRED: "время вышло", svc.PAYMENT_FAILED: "оплата не прошла",
    svc.REFUND_PENDING: "возврат идёт", svc.REFUNDED: "деньги возвращены", svc.REFUND_FAILED: "возврат не прошёл",
    svc.NEEDS_REVIEW: "нужна проверка",
}


def orders_csv(db: Session, d_from: date, d_to: date, machine_id: int | None) -> str:
    """CSV для Excel: разделитель «;», UTF-8 с BOM, время Казахстана."""
    machines = {m.id: m for m in db.scalars(select(Machine)).all()}
    rows = sorted(orders_in_period(db, d_from, d_to, machine_id), key=order_moment)
    fmt = lambda d: local(d).strftime("%d.%m.%Y %H:%M:%S") if d else ""  # noqa: E731
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow([
        "Дата", "Номер заказа", "Автомат", "Ячейка", "Товар", "Сумма", "Себестоимость", "Статус",
        "Операция Kaspi", "Оплачен", "Выдан", "Деньги возвращены", "Примечание",
    ])
    for o in rows:
        m = machines.get(o.machine_id)
        w.writerow([
            fmt(order_moment(o)), o.id[:8].upper(), (m.name or m.code) if m else o.machine_id, o.cell_number,
            o.title, o.amount, "" if o.cost is None else o.cost, STATUS_RU.get(o.status, o.status),
            o.kaspi_op_id or "", fmt(o.paid_at), fmt(o.dispensed_at), fmt(o.refunded_at), o.note or "",
        ])
    return buf.getvalue()
