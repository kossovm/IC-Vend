import json
from datetime import timedelta

import httpx

from app import onec
from app.db import SessionLocal, utcnow
from app.models import OneCEvent

from .conftest import ADMIN
from .test_flow import new_order, op_id_of, webhook
from .test_free_pin import dispense
from .test_stats import sell, set_cell


class Fake1C:
    """HTTP-сервис 1С: запоминает принятые события, может отвечать ошибкой."""

    def __init__(self):
        self.received: list[dict] = []
        self.status = 200
        self.auth: list[str | None] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.auth.append(request.headers.get("authorization"))
        if self.status != 200:
            return httpx.Response(self.status, text="ошибка 1С")
        body = json.loads(request.content)
        assert request.headers["x-event-id"] == body["event_id"]
        self.received.append(body)
        return httpx.Response(200, json={"ok": True})

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handler))


def enable(client, **extra):
    body = {"enabled": True, "mode": "push", "url": "https://1c.example.kz/base/hs/icvend/event",
            "username": "vending", "password": "pw", **extra}
    r = client.put("/api/admin/onec", json=body, headers=ADMIN)
    assert r.status_code == 200, r.text
    return r.json()


def push(fake: Fake1C) -> int:
    with SessionLocal() as db:
        return onec.send_pending(db, fake.client())


def events():
    with SessionLocal() as db:
        return [json.loads(e.payload) for e in db.query(OneCEvent).order_by(OneCEvent.id).all()]


def test_nothing_is_queued_while_disabled(client, machine, fake):
    sell(client, machine)
    assert events() == []


def test_enabling_sends_stock_snapshot_then_each_sale(client, machine, fake):
    set_cell(client, machine, cost=200, stock=5, sku="00-0001")
    st = enable(client)
    assert st["password_set"] is True and "pw" not in json.dumps(st)
    ev = events()
    assert [e["type"] for e in ev] == ["stock_snapshot"]
    assert next(c for c in ev[0]["cells"] if c["cell"] == 3)["sku"] == "00-0001"

    oid = sell(client, machine)
    sale = events()[-1]
    assert sale["type"] == "sale" and sale["event_id"] == f"sale-{oid}"
    assert sale["item"] == {"cell": 3, "title": "Вода", "sku": "00-0001", "quantity": 1, "price": 500, "cost": 200}
    assert sale["order"]["payment"] == "kaspi_qr" and sale["order"]["kaspi_operation"] == op_id_of(oid)
    assert sale["order"]["dispensed_at"].endswith("+05:00")
    assert sale["stock_after"] == 4
    assert sale["machine"]["code"] == "ZX1"

    f = Fake1C()
    assert push(f) == 2
    assert [e["type"] for e in f.received] == ["stock_snapshot", "sale"]
    assert f.auth[0].startswith("Basic ")
    assert push(f) == 0  # всё уже доставлено


def test_failure_keeps_order_and_backs_off(client, machine, fake):
    enable(client)
    set_cell(client, machine, stock=7)  # событие stock
    sell(client, machine)
    f = Fake1C()
    f.status = 500
    assert push(f) == 0
    with SessionLocal() as db:
        head = db.query(OneCEvent).order_by(OneCEvent.id).first()
        assert head.attempts == 1 and "500" in head.last_error and head.next_try_at > utcnow()
    st = client.get("/api/admin/onec", headers=ADMIN).json()
    assert st["pending"] == 3 and "500" in st["error"]

    f.status = 200
    assert push(f) == 0  # пауза после ошибки ещё не прошла
    with SessionLocal() as db:
        for e in db.query(OneCEvent).all():
            e.next_try_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert push(f) == 3
    assert [e["type"] for e in f.received] == ["stock_snapshot", "stock", "sale"]


def test_conflict_means_already_delivered(client, machine, fake):
    enable(client)
    f = Fake1C()
    f.status = 409
    assert push(f) == 1


def test_stock_changes_from_admin_and_machine(client, machine, fake):
    enable(client)
    set_cell(client, machine, stock=10)
    client.put("/api/machine/cells/3", json={"stock": 8}, headers=machine["headers"])
    set_cell(client, machine, title="Вода 0,5")  # остаток не менялся — события нет
    stock = [e for e in events() if e["type"] == "stock"]
    assert [(e["stock_before"], e["stock_after"], e["delta"], e["source"]) for e in stock] == [
        (2, 10, 8, "admin"), (10, 8, -2, "machine"),
    ]


def test_refund_after_sale_but_not_motor_error(client, machine, fake):
    set_cell(client, machine, stock=10)
    enable(client)
    sell(client, machine, result="motor_error")  # товар не выпал: в 1С ничего
    assert [e["type"] for e in events()] == ["stock_snapshot"]

    oid = sell(client, machine)
    r = client.post(f"/api/admin/orders/{oid}/refund", json={"password": "admin-secret", "reason": "жалоба"}, headers=ADMIN)
    assert r.json()["refunded"] is True
    refund = events()[-1]
    assert refund["type"] == "refund" and refund["event_id"] == f"refund-{oid}"
    assert refund["order"]["reason"].endswith("жалоба") and refund["order"]["refunded_at"]


def test_free_sale_is_marked_free(client, machine, fake):
    enable(client)
    set_cell(client, machine, number=8, title="Салфетки", price=0, cost=40, stock=3, enabled=True)
    o = new_order(client, machine, cell=8)
    dispense(client, machine, o["id"], "ok")
    sale = events()[-1]
    assert sale["order"]["payment"] == "free" and sale["item"]["price"] == 0 and sale["item"]["cost"] == 40


def test_export_history_is_idempotent(client, machine, fake):
    set_cell(client, machine, stock=10)
    a = sell(client, machine)
    b = sell(client, machine)
    client.post(f"/api/admin/orders/{b}/refund", json={"password": "admin-secret"}, headers=ADMIN)
    enable(client)
    from app import stats

    today = stats.today_kz()
    period = {"date_from": (today - timedelta(days=30)).isoformat(), "date_to": today.isoformat()}
    r = client.post("/api/admin/onec/export", json=period, headers=ADMIN)
    assert r.json()["added"] == 3
    ids = [e["event_id"] for e in events()]
    assert {f"sale-{a}", f"sale-{b}", f"refund-{b}"} <= set(ids)
    r = client.post("/api/admin/onec/export", json=period, headers=ADMIN)
    assert r.json()["added"] == 0


def test_pull_mode(client, machine, fake):
    st = enable(client, mode="pull")
    token = st["pull_token"]
    assert token
    sell(client, machine)
    url = "/api/onec/events"
    assert client.get(url, headers={"X-OneC-Token": "nope"}).status_code == 401
    first = client.get(url, params={"after": 0}, headers={"X-OneC-Token": token}).json()["events"]
    assert [e["type"] for e in first] == ["stock_snapshot", "sale"]
    assert first[0]["seq"] < first[1]["seq"]
    assert client.get("/api/admin/onec", headers=ADMIN).json()["pending"] == 2
    last = first[-1]["seq"]
    again = client.get(url, params={"after": last}, headers={"X-OneC-Token": token}).json()["events"]
    assert again == []
    assert client.get("/api/admin/onec", headers=ADMIN).json()["pending"] == 0
    # в pull-режиме сервер сам ничего не отправляет
    assert push(Fake1C()) == 0


def test_ping_and_validation(client, machine, fake):
    assert client.put("/api/admin/onec", json={"url": "ftp://x"}, headers=ADMIN).status_code == 400
    enable(client)
    with SessionLocal() as db:
        assert onec.ping(db, Fake1C().client())["ok"] is True
        bad = Fake1C()
        bad.status = 401
        r = onec.ping(db, bad.client())
        assert r["ok"] is False and "401" in r["detail"]
    assert events()[-1]["type"] == "stock_snapshot"  # ping в очередь не попадает


def test_spec_is_served(client):
    r = client.get("/admin/1c.md")
    assert r.status_code == 200 and "event_id" in r.text
