"""IC Vending: сервер автоматов."""
import logging
import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import models  # noqa: F401  (регистрирует таблицы)
from .config import settings
from .db import Base, SessionLocal, engine
from .kaspi import get_kaspi
from .media import media_dir
from .migrate import migrate
from .orders import OrderError, reconcile_once
from .routes_admin import router as admin_router
from .routes_kaspi import router as kaspi_router
from .routes_machine import router as machine_router
from .routes_onec import router as onec_router
from . import onec

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("icvend")

RECONCILE_EVERY = 3.0  # секунд


def _reconciler(stop: threading.Event) -> None:
    while not stop.wait(RECONCILE_EVERY):
        try:
            with SessionLocal() as db:
                reconcile_once(db, get_kaspi())
        except Exception:
            log.exception("reconciler tick failed")


def _onec_sender(stop: threading.Event) -> None:
    """Отправляет очередь событий в 1С (режим push)."""
    while not stop.wait(5.0):
        try:
            with SessionLocal() as db:
                onec.send_pending(db)
        except Exception:
            log.exception("1С: отправка не удалась")


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    migrate(engine)
    stop = threading.Event()
    if settings.run_reconciler:
        threading.Thread(target=_reconciler, args=(stop,), daemon=True, name="reconciler").start()
        threading.Thread(target=_onec_sender, args=(stop,), daemon=True, name="onec").start()
    yield
    stop.set()


app = FastAPI(title="IC Vending", lifespan=lifespan)


@app.exception_handler(OrderError)
async def order_error_handler(request: Request, exc: OrderError):
    return JSONResponse(status_code=exc.http_status, content={"detail": exc.message})


ADMIN_DIR = os.path.join(os.path.dirname(__file__), "admin")
NO_CACHE = {"Cache-Control": "no-store"}

# Фото товаров. Имена файлов случайные, поэтому кэшировать их безопасно.
app.mount("/media", StaticFiles(directory=media_dir()), name="media")


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/admin")


@app.get("/admin", include_in_schema=False)
def admin_page():
    return FileResponse(os.path.join(ADMIN_DIR, "index.html"), headers=NO_CACHE)


@app.get("/admin/logo.png", include_in_schema=False)
def admin_logo():
    return FileResponse(os.path.join(ADMIN_DIR, "logo.png"))


@app.get("/admin/1c.md", include_in_schema=False)
def onec_spec():
    """Описание обмена для программиста 1С."""
    return FileResponse(os.path.join(ADMIN_DIR, "1c_integration.md"), media_type="text/markdown; charset=utf-8")


@app.get("/health")
def health():
    return {"status": "ok"}


app.include_router(machine_router)
app.include_router(kaspi_router)
app.include_router(admin_router)
app.include_router(onec_router)
