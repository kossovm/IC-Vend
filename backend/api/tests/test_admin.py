import io
import os

from PIL import Image

from app.config import settings

from .conftest import ADMIN


def make_image(fmt="JPEG", size=(2000, 1200), mode="RGB", exif_rotate=False) -> bytes:
    im = Image.new(mode, size, (200, 30, 30, 128) if mode == "RGBA" else (200, 30, 30))
    buf = io.BytesIO()
    if exif_rotate:
        exif = Image.Exif()
        exif[0x0112] = 6  # «повернуть на 90°»: так пишут телефоны
        im.save(buf, fmt, exif=exif)
    else:
        im.save(buf, fmt)
    return buf.getvalue()


def upload(client, machine, data, number=3, name="photo.jpg"):
    return client.post(
        f"/api/admin/machines/{machine['id']}/cells/{number}/image",
        files={"file": (name, data, "application/octet-stream")},
        headers=ADMIN,
    )


def cell_of(view, number):
    return next(c for c in view["cells"] if c["number"] == number)


def test_admin_page_and_logo_served(client):
    r = client.get("/admin")
    assert r.status_code == 200 and "IC Vending" in r.text
    assert r.headers["cache-control"] == "no-store"
    assert client.get("/admin/logo.png").headers["content-type"] == "image/png"
    assert client.get("/", follow_redirects=False).headers["location"] == "/admin"


def test_upload_resizes_rotates_and_serves(client, machine):
    r = upload(client, machine, make_image(exif_rotate=True))
    assert r.status_code == 200, r.text
    url = cell_of(r.json(), 3)["image_url"]
    assert url.startswith("/media/") and url.endswith(".jpg")

    served = client.get(url)
    assert served.status_code == 200
    im = Image.open(io.BytesIO(served.content))
    assert im.format == "JPEG"
    assert max(im.size) == 800
    assert im.size == (480, 800)  # был 2000×1200 с поворотом на 90° → стал вертикальным

    # автомат получает полный адрес, по которому сам ходит к серверу
    state = client.get("/api/machine/state", headers=machine["headers"]).json()
    assert cell_of(state, 3)["image_url"] == "http://testserver" + url


def test_png_with_transparency_becomes_white_jpeg(client, machine):
    r = upload(client, machine, make_image("PNG", (300, 300), "RGBA"), name="x.png")
    assert r.status_code == 200
    im = Image.open(io.BytesIO(client.get(cell_of(r.json(), 3)["image_url"]).content))
    assert im.mode == "RGB" and im.size == (300, 300)


def test_replacing_and_deleting_photo_removes_old_file(client, machine):
    first = cell_of(upload(client, machine, make_image()).json(), 3)["image_url"]
    second = cell_of(upload(client, machine, make_image()).json(), 3)["image_url"]
    assert first != second
    assert not os.path.exists(os.path.join(settings.media_dir, first.rsplit("/", 1)[1]))
    assert client.get(second).status_code == 200

    r = client.delete(f"/api/admin/machines/{machine['id']}/cells/3/image", headers=ADMIN)
    assert cell_of(r.json(), 3)["image_url"] is None
    assert client.get(second).status_code == 404


def test_rejects_non_images_and_needs_admin(client, machine):
    r = upload(client, machine, b"definitely not a picture")
    assert r.status_code == 400 and "картинка" in r.json()["detail"]
    r = client.post(
        f"/api/admin/machines/{machine['id']}/cells/3/image",
        files={"file": ("a.jpg", make_image(), "image/jpeg")},
        headers={"X-Admin-Token": "wrong"},
    )
    assert r.status_code == 401
    assert upload(client, machine, make_image(), number=9).status_code == 404


def test_external_image_link_is_kept_as_is(client, machine):
    r = client.put(
        f"/api/admin/machines/{machine['id']}/cells/3",
        json={"image_url": "https://example.com/water.jpg"},
        headers=ADMIN,
    )
    assert cell_of(r.json(), 3)["image_url"] == "https://example.com/water.jpg"
    state = client.get("/api/machine/state", headers=machine["headers"]).json()
    assert cell_of(state, 3)["image_url"] == "https://example.com/water.jpg"


def test_machine_online_flag(client, machine):
    machines = client.get("/api/admin/machines", headers=ADMIN).json()
    assert machines[0]["online"] is False
    client.get("/api/machine/state", headers=machine["headers"])
    machines = client.get("/api/admin/machines", headers=ADMIN).json()
    assert machines[0]["online"] is True


def test_problem_orders_filter(client, machine, fake):
    from .test_flow import new_order, op_id_of, webhook

    ok = new_order(client, machine)
    webhook(client, op_id_of(ok["id"]))
    h = machine["headers"]
    client.post(f"/api/machine/orders/{ok['id']}/dispense-start", json={"token": "attempt-0001"}, headers=h)
    client.post(f"/api/machine/orders/{ok['id']}/dispense-result", json={"token": "attempt-0001", "result": "ok"}, headers=h)

    bad = new_order(client, machine)
    webhook(client, op_id_of(bad["id"]))
    client.post(f"/api/machine/orders/{bad['id']}/dispense-start", json={"token": "attempt-0002"}, headers=h)
    client.post(f"/api/machine/orders/{bad['id']}/dispense-result", json={"token": "attempt-0002", "result": "no_reply"}, headers=h)

    all_orders = client.get("/api/admin/orders", headers=ADMIN).json()
    problems = client.get("/api/admin/orders?problems=true", headers=ADMIN).json()
    assert len(all_orders) == 2
    assert [o["id"] for o in problems] == [bad["id"]]
    other = client.get("/api/admin/orders?machine_id=999", headers=ADMIN).json()
    assert other == []
