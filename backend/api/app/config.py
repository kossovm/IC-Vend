"""Настройки из переменных окружения."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    kaspi_url: str
    kaspi_webhook_secret: str
    admin_token: str
    run_reconciler: bool
    media_dir: str
    refund_password: str


def load() -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL", "sqlite:///./icvend.db"),
        kaspi_url=os.environ.get("KASPI_URL", "http://kaspi:3000"),
        kaspi_webhook_secret=os.environ.get("KASPI_WEBHOOK_SECRET", ""),
        admin_token=os.environ.get("ADMIN_TOKEN", ""),
        run_reconciler=os.environ.get("DISABLE_RECONCILER", "") != "1",
        media_dir=os.environ.get("MEDIA_DIR", "./media"),
        # Пароль, который спрашивают при каждом возврате. Пусто — тот же, что для входа (ADMIN_TOKEN).
        refund_password=os.environ.get("REFUND_PASSWORD", "") or os.environ.get("ADMIN_TOKEN", ""),
    )


settings = load()
