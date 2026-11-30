import hashlib

from app.db import SessionLocal
from app.models import Order

from .conftest import ADMIN
from .test_flow import new_order, op_id_of, stock_of, webhook
from .test_stats import get_stats, sell, set_cell


def dispense(client, machine, oid, result, token="free-0001"):
    h = machine["headers"]
    r = client.post(f"/api/machine/orders/{oid}/dispense-start", json={"token": token}, headers=h)
    assert r.json()["allowed"] is True
    return client.post(f"/api/machine/orders/{oid}/dispense-result", json={"token": token, "result": result}, headers=h).json()


# ── бесплатные товары (цена 0) ──


def test_free_cell_is_available_and_skips_kaspi(client, machine, fake):
    set_cell(client, machine, number=8, title="Салфетки", price=0, cost=40, stock=3, enabled=True)
    state = client.get("/api/machine/state", headers=machine["headers"]).json()
    cell = next(c for c in state["cells"] if c["number"] == 8)
    assert cell["available"] is True and cell["price"] == 0

    o = new_order(client, machine, cell=8)
    assert o["stage"] == "dispense" and o["amount"] == 0 and o["qr"] is None
    assert fake.next_id == 1000  # к Kaspi не ходили

    r = dispense(client, machine, o["id"], "ok")
    assert r["status"] == "done"
    assert stock_of(machine["id"], 8) == 2


def test_free_cell_works_without_kaspi_cashier(client, machine, fake):
    from app.models import KaspiSession

    with SessionLocal() as db:
        db.query(KaspiSession).delete()
        db.commit()
    set_cell(client, machine, number=8, title="Салфетки", price=0, stock=3, enabled=True)
    assert new_order(client, machine, cell=8)["stage"] == "dispense"


def test_free_motor_error_closes_without_refund(client, machine, fake):
    set_cell(client, machine, number=8, title="Салфетки", price=0, stock=3, enabled=True)
    o = new_order(client, machine, cell=8)
    r = dispense(client, machine, o["id"], "motor_error")
    assert r["status"] == "cancelled" and r["stage"] == "closed"
    assert fake.refunds == []
    assert stock_of(machine["id"], 8) == 3
    # машина свободна для следующего покупателя
    assert new_order(client, machine, cell=8)["stage"] == "dispense"


def test_free_order_cannot_be_refunded(client, machine, fake):
    set_cell(client, machine, number=8, title="Салфетки", price=0, stock=3, enabled=True)
    o = new_order(client, machine, cell=8)
    dispense(client, machine, o["id"], "ok")
    listed = client.get("/api/admin/orders", headers=ADMIN).json()[0]
    assert listed["refundable"] is False
    r = client.post(f"/api/admin/orders/{o['id']}/refund", json={"password": "admin-secret"}, headers=ADMIN)
    assert r.status_code == 409 and fake.refunds == []


def test_free_items_are_separate_in_stats(client, machine, fake):
    set_cell(client, machine, cost=200, stock=10)
    set_cell(client, machine, number=8, title="Салфетки", price=0, cost=40, stock=3, enabled=True)
    sell(client, machine)
    o = new_order(client, machine, cell=8)
    dispense(client, machine, o["id"], "ok", token="free-0009")
    t = get_stats(client)["totals"]
    assert t["sales"] == 1 and t["revenue"] == 500 and t["avg_check"] == 500
    assert t["free"] == 1 and t["free_cost"] == 40
    assert t["gross_profit"] == 500 - 5 - 200 - 40
    assert t["qr_created"] == 1 and t["paid"] == 1
    products = {p["title"]: p for p in get_stats(client)["by_product"]}
    assert products["Салфетки"]["free"] == 1 and products["Салфетки"]["sales"] == 0


def test_disabled_free_cell_is_not_available(client, machine, fake):
    set_cell(client, machine, number=8, title="Салфетки", price=0, stock=3, enabled=False)
    r = client.post("/api/machine/orders", json={"cell": 8}, headers=machine["headers"])
    assert r.status_code == 409


# ── PIN сервисного режима из админки ──


def test_service_pin_set_and_cleared_from_admin(client, machine):
    h = machine["headers"]
    assert client.get("/api/machine/state", headers=h).json()["service_pin"] is None

    r = client.put(f"/api/admin/machines/{machine['id']}", json={"service_pin": "4821"}, headers=ADMIN)
    assert r.status_code == 200 and r.json()["pin_set"] is True
    pin = client.get("/api/machine/state", headers=h).json()["service_pin"]
    assert pin["hash"] == hashlib.sha256((pin["salt"] + "4821").encode()).hexdigest()
    assert "4821" not in str(client.get("/api/machine/state", headers=h).json())

    r = client.put(f"/api/admin/machines/{machine['id']}", json={"service_pin": "4821"}, headers=ADMIN)
    pin2 = client.get("/api/machine/state", headers=h).json()["service_pin"]
    assert pin2["salt"] != pin["salt"]  # новая соль при каждой смене

    r = client.put(f"/api/admin/machines/{machine['id']}", json={"service_pin": ""}, headers=ADMIN)
    assert r.json()["pin_set"] is False
    assert client.get("/api/machine/state", headers=h).json()["service_pin"] is None


def test_service_pin_validation(client, machine):
    for bad in ["12", "abcd", "123456789"]:
        r = client.put(f"/api/admin/machines/{machine['id']}", json={"service_pin": bad}, headers=ADMIN)
        assert r.status_code == 422, bad


def test_support_phone_reaches_machine(client, machine):
    client.put(f"/api/admin/machines/{machine['id']}", json={"support_phone": " +7 701 111 22 33 "}, headers=ADMIN)
    state = client.get("/api/machine/state", headers=machine["headers"]).json()
    assert state["machine"]["support_phone"] == "+7 701 111 22 33"
    client.put(f"/api/admin/machines/{machine['id']}", json={"support_phone": ""}, headers=ADMIN)
    assert client.get("/api/machine/state", headers=machine["headers"]).json()["machine"]["support_phone"] == ""


# ── пароль при возврате ──


def test_refund_needs_password_every_time(client, machine, fake):
    oid = sell(client, machine)
    url = f"/api/admin/orders/{oid}/refund"
    assert client.post(url, json={"reason": "x"}, headers=ADMIN).status_code == 422
    r = client.post(url, json={"reason": "x", "password": "wrong"}, headers=ADMIN)
    assert r.status_code == 403 and "пароль" in r.json()["detail"]
    assert fake.refunds == []
    r = client.post(url, json={"reason": "x", "password": "admin-secret"}, headers=ADMIN)
    assert r.json()["refunded"] is True


def test_refund_password_lockout(client, machine, fake):
    oid = sell(client, machine)
    url = f"/api/admin/orders/{oid}/refund"
    for _ in range(5):
        assert client.post(url, json={"password": "guess"}, headers=ADMIN).status_code == 403
    r = client.post(url, json={"password": "admin-secret"}, headers=ADMIN)
    assert r.status_code == 429 and "закрыты" in r.json()["detail"]
    assert fake.refunds == []


def test_separate_refund_password(client, machine, fake, monkeypatch):
    from app import routes_admin

    monkeypatch.setattr(routes_admin, "settings", routes_admin.settings.__class__(
        **{**routes_admin.settings.__dict__, "refund_password": "boss-only"}
    ))
    oid = sell(client, machine)
    url = f"/api/admin/orders/{oid}/refund"
    assert client.post(url, json={"password": "admin-secret"}, headers=ADMIN).status_code == 403
    assert client.post(url, json={"password": "boss-only"}, headers=ADMIN).json()["refunded"] is True
