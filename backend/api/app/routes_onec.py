"""Режим pull: 1С сама забирает события. Заголовок X-OneC-Token — токен из админки (вкладка «1С»)."""
import hmac

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from . import onec
from .db import get_db

router = APIRouter(prefix="/api/onec", tags=["1c"])


@router.get("/events")
def events(after: int = 0, limit: int = 100, x_onec_token: str = Header(...), db: Session = Depends(get_db)):
    """События с номером больше after, по порядку. Передавайте в after номер (seq) последнего
    обработанного события: всё до него сервер считает доставленным."""
    s = onec.settings(db)
    if not s.enabled or s.mode != "pull" or not s.pull_token or not hmac.compare_digest(s.pull_token, x_onec_token):
        raise HTTPException(401, "Неверный токен 1С или обмен выключен")
    return {"events": onec.pull(db, max(after, 0), min(max(limit, 1), 500))}
