from datetime import date, datetime, timedelta

from sqlalchemy import text

from app import stats
from app.db import SessionLocal, engine, utcnow
from app.migrate import migrate
from app.models import Order

from .conftest import ADMIN
from .test_flow import new_order, op_id_of, stock_of, webhook


def sell(client, machine, result="ok", cell=3, n=[0]):
    """Полный путь покупки: QR → оплата → выдача с указанным результатом."""
    n[0] += 1
    token = f"attempt-{n[0]:04d}"
    o = new_order(client, machine, cell)
    webhook(client, op_id_of(o["id"]))
    h = machine["headers"]
    client.post(f"/api/machine/orders/{o['id']}/dispense-start", json={"token": token}, headers=h)
    client.post(f"/api/machine/orders/{o['id']}/dispense-result", json={"token": token, "result": result}, headers=h)
    return o["id"]


def set_cell(client, machine, number=3, **values):
    r = client.put(f"/api/admin/machines/{machine['id']}/cells/{number}", json=values, headers=ADMIN)
    assert r.status_code == 200, r.text


def get_stats(client, **params):
    r = client.get("/api/admin/stats", params=params, headers=ADMIN)
    assert r.status_code == 200, r.text
    return r.json()


def test_profit_with_simplified_tax(client, machine, fake):
    set_cell(client, machine, cost=200, stock=10)
    sell(client, machine)
    sell(client, machine)
    sell(client, machine, result="motor_error")  # деньги вернулись автоматически, товар не ушёл
    new_order(client, machine)  # QR показали, но не оплатили

    t = get_stats(client)["totals"]
    assert t["sales"] == 2 and t["revenue"] == 1000 and t["avg_check"] == 500
    assert t["cogs"] == 400 and t["losses"] == 0
    assert t["kaspi_fee"] == 10  # 0,95% от 1000 = 9,5 → 10
    assert t["vat"] == 0
    assert t["gross_profit"] == 1000 - 10 - 400
    assert t["tax"] == 40  # 4% от дохода
    assert t["net_profit"] == 590 - 40
    assert t["refunds"] == 1 and t["refunds_amount"] == 500
    assert t["qr_created"] == 4 and t["paid"] == 3 and t["conversion"] == 75.0
    assert t["cost_missing"] == 0


def test_cost_is_snapshotted_at_purchase(client, machine, fake):
    set_cell(client, machine, cost=200, stock=10)
    sell(client, machine)
    set_cell(client, machine, cost=300)  # подорожала закупка — старая продажа не меняется
    sell(client, machine)
    assert get_stats(client)["totals"]["cogs"] == 500


def test_missing_cost_is_reported(client, machine, fake):
    sell(client, machine)
    t = get_stats(client)["totals"]
    assert t["cost_missing"] == 1 and t["cogs"] == 0


def test_vat_and_profit_tax_modes(client, machine, fake):
    set_cell(client, machine, price=1160, cost=500, stock=10)
    sell(client, machine)
    r = client.put(
        "/api/admin/finance",
        json={"tax_mode": "profit", "tax_rate": 20, "vat_enabled": True, "vat_rate": 16, "kaspi_fee_rate": 0},
        headers=ADMIN,
    )
    assert r.status_code == 200 and r.json()["tax_mode"] == "profit"
    t = get_stats(client)["totals"]
    assert t["vat"] == 160  # 1160 × 16/116
    assert t["gross_profit"] == 1160 - 160 - 500
    assert t["tax"] == 100  # 20% от 500
    assert t["net_profit"] == 400

    client.put("/api/admin/finance", json={"tax_mode": "none"}, headers=ADMIN)
    assert get_stats(client)["totals"]["tax"] == 0
    assert client.put("/api/admin/finance", json={"tax_mode": "magic"}, headers=ADMIN).status_code == 422


def test_fixed_costs_are_prorated(client, machine, fake):
    r = client.put(f"/api/admin/machines/{machine['id']}", json={"monthly_cost": 30438, "name": "Офис"}, headers=ADMIN)
    assert r.json()["monthly_cost"] == 30438 and r.json()["name"] == "Офис"
    today = stats.today_kz()
    t = get_stats(client, date_from=(today - timedelta(days=9)).isoformat(), date_to=today.isoformat())["totals"]
    assert t["fixed_costs"] == round(30438 * 10 / (365.25 / 12))  # ≈ 10 000
    # будущие дни расходами не считаются
    t = get_stats(client, date_from=today.isoformat(), date_to=(today + timedelta(days=5)).isoformat())["totals"]
    assert t["fixed_costs"] == round(30438 / (365.25 / 12))


def test_breakdowns_by_day_product_hour_machine(client, machine, fake):
    set_cell(client, machine, cost=200, stock=10)
    set_cell(client, machine, number=4, title="Сок", price=700, cost=300, stock=5, enabled=True)
    sell(client, machine)
    sell(client, machine, cell=4)
    s = get_stats(client)
    assert len(s["by_day"]) == 7
    today = [d for d in s["by_day"] if d["date"] == stats.today_kz().isoformat()][0]
    assert today["sales"] == 2 and today["revenue"] == 1200
    assert [p["title"] for p in s["by_product"]] == ["Сок", "Вода"]
    assert s["by_product"][0]["gross_profit"] == 700 - 7 - 300
    assert sum(h["sales"] for h in s["by_hour"]) == 2
    assert s["by_machine"][0]["sales"] == 2 and s["by_machine"][0]["name"] == "Тест"
    assert get_stats(client, machine_id=999)["totals"]["sales"] == 0


def test_day_boundary_is_kazakhstan_time(client, machine, fake):
    set_cell(client, machine, cost=200, stock=10)
    oid = sell(client, machine)
    # 19:30 UTC = 00:30 следующего дня по Казахстану (UTC+5)
    with SessionLocal() as db:
        o = db.get(Order, oid)
        o.paid_at = o.created_at = datetime(2026, 11, 2, 19, 30)
        db.commit()
    assert get_stats(client, date_from="2026-11-02", date_to="2026-11-02")["totals"]["sales"] == 0
    s = get_stats(client, date_from="2026-11-03", date_to="2026-11-03")
    assert s["totals"]["sales"] == 1
    assert s["by_hour"][0]["sales"] == 1


def test_manual_refund_of_delivered_order(client, machine, fake):
    set_cell(client, machine, cost=200, stock=10)
    oid = sell(client, machine)
    assert stock_of(machine["id"], 3) == 9
    r = client.post(f"/api/admin/orders/{oid}/refund", json={"reason": "товар просрочен", "password": "admin-secret"}, headers=ADMIN)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["refunded"] is True and body["order"]["status"] == "refunded"
    assert body["order"]["refunded_at"] and body["order"]["dispensed_at"]
    assert "товар просрочен" in body["order"]["note"]
    assert fake.refunds == [(op_id_of(oid), 500)]
    assert stock_of(machine["id"], 3) == 9  # товар ушёл, остаток не возвращается

    t = get_stats(client)["totals"]
    assert t["sales"] == 0 and t["revenue"] == 0
    assert t["losses"] == 200 and t["gross_profit"] == -200

    again = client.post(f"/api/admin/orders/{oid}/refund", json={"reason": "ещё раз", "password": "admin-secret"}, headers=ADMIN)
    assert again.status_code == 409 and len(fake.refunds) == 1


def test_unpaid_order_cannot_be_refunded(client, machine, fake):
    o = new_order(client, machine)
    r = client.post(f"/api/admin/orders/{o['id']}/refund", json={"reason": "x", "password": "admin-secret"}, headers=ADMIN)
    assert r.status_code == 409 and fake.refunds == []


def test_auto_paths_never_refund_delivered_orders(client, machine, fake):
    from app import orders as svc

    oid = sell(client, machine)
    with SessionLocal() as db:
        o = db.get(Order, oid)
        assert svc.refund_order(db, fake, o, "авто") is False
    assert fake.refunds == []


def test_resolve_done_takes_item_from_stock(client, machine, fake):
    set_cell(client, machine, stock=5)
    oid = sell(client, machine, result="no_reply")
    assert stock_of(machine["id"], 3) == 5
    r = client.post(f"/api/admin/orders/{oid}/resolve", json={"status": "done", "note": "проверил, выпал"}, headers=ADMIN)
    assert r.json()["status"] == "done" and r.json()["dispensed_at"]
    assert stock_of(machine["id"], 3) == 4
    assert get_stats(client)["totals"]["sales"] == 1


def test_search_by_number_and_kaspi_operation(client, machine, fake):
    a = sell(client, machine)
    b = sell(client, machine)
    by_number = client.get("/api/admin/orders", params={"q": a[:8].upper()}, headers=ADMIN).json()
    assert [o["id"] for o in by_number] == [a] and by_number[0]["number"] == a[:8].upper()
    by_op = client.get("/api/admin/orders", params={"q": op_id_of(b)}, headers=ADMIN).json()
    assert [o["id"] for o in by_op] == [b]
    assert by_op[0]["refundable"] is True
    assert client.get("/api/admin/orders", params={"q": "zzzz"}, headers=ADMIN).json() == []
    today = stats.today_kz().isoformat()
    assert len(client.get("/api/admin/orders", params={"date_from": today}, headers=ADMIN).json()) == 2
    assert client.get("/api/admin/orders", params={"date_to": "2020-01-01"}, headers=ADMIN).json() == []


def test_csv_export(client, machine, fake):
    set_cell(client, machine, cost=200, stock=10)
    oid = sell(client, machine)
    r = client.get("/api/admin/orders.csv", headers=ADMIN)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    text_ = r.content.decode("utf-8")
    assert text_.startswith("﻿Дата;Номер заказа")
    line = text_.splitlines()[1].split(";")
    assert line[1] == oid[:8].upper() and line[4] == "Вода" and line[5] == "500" and line[6] == "200" and line[7] == "выдан"
    assert client.get("/api/admin/orders.csv", params={"date_from": "2026-02-01", "date_to": "2026-01-01"}, headers=ADMIN).status_code == 400


def test_low_stock(client, machine, fake):
    set_cell(client, machine, stock=1)
    set_cell(client, machine, number=5, title="Чипсы", price=600, stock=0, enabled=True)
    set_cell(client, machine, number=6, title="Жвачка", price=200, stock=9, enabled=True)
    low = client.get("/api/admin/low-stock", headers=ADMIN).json()
    assert [(c["number"], c["stock"]) for c in low] == [(3, 1), (5, 0)]


def test_stats_need_admin(client):
    assert client.get("/api/admin/stats", headers={"X-Admin-Token": "nope"}).status_code == 401


def test_migration_adds_columns_to_old_database(tmp_path):
    from sqlalchemy import create_engine, inspect

    old = create_engine(f"sqlite:///{tmp_path}/old.db")
    with old.begin() as c:
        c.execute(text("CREATE TABLE machines (id INTEGER PRIMARY KEY, code TEXT)"))
        c.execute(text("CREATE TABLE cells (id INTEGER PRIMARY KEY, machine_id INTEGER, number INTEGER)"))
        c.execute(text(
            "CREATE TABLE orders (id TEXT PRIMARY KEY, status TEXT, finished_at TIMESTAMP)"
        ))
        c.execute(text("INSERT INTO orders VALUES ('a', 'done', '2026-11-01 10:00:00')"))
        c.execute(text("INSERT INTO orders VALUES ('b', 'refunded', '2026-11-01 11:00:00')"))
    added = migrate(old)
    assert set(added) == {
        "machines.monthly_cost", "machines.support_phone", "machines.pin_salt", "machines.pin_hash",
        "cells.cost", "cells.sku", "orders.cost", "orders.dispensed_at", "orders.refunded_at", "orders.sku",
    }
    cols = {c["name"] for c in inspect(old).get_columns("orders")}
    assert {"cost", "dispensed_at", "refunded_at"} <= cols
    with old.begin() as c:
        rows = dict(c.execute(text("SELECT id, dispensed_at FROM orders")).all())
    assert rows["a"] is not None and rows["b"] is None
    assert migrate(old) == []  # повторный запуск ничего не делает
    assert migrate(engine) == []  # свежая база уже со всеми колонками


def test_utc_bounds():
    start, end = stats.utc_bounds(date(2026, 11, 3), date(2026, 11, 3))
    assert start == datetime(2026, 11, 2, 19, 0) and end == datetime(2026, 11, 3, 19, 0)
    assert stats.local(utcnow()).utcoffset() == timedelta(hours=5)
