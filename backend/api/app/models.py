"""Таблицы: автоматы, ячейки, заказы, сессия кассира Kaspi."""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, utcnow

CELLS_PER_MACHINE = 8


class Machine(Base):
    __tablename__ = "machines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # Постоянные расходы точки в месяц (аренда места, интернет, электричество), тенге.
    monthly_cost: Mapped[int | None] = mapped_column(Integer, nullable=True, default=0)
    # Телефон помощи в подвале витрины.
    support_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # PIN сервисного режима, заданный в админке. Автомат получает только соль и хэш.
    pin_salt: Mapped[str | None] = mapped_column(String(32), nullable=True)
    pin_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Cell(Base):
    __tablename__ = "cells"
    __table_args__ = (UniqueConstraint("machine_id", "number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id"), index=True)
    number: Mapped[int] = mapped_column(Integer)  # номер наклейки 1..8
    title: Mapped[str] = mapped_column(String(200), default="")
    price: Mapped[int] = mapped_column(Integer, default=0)  # тенге
    cost: Mapped[int | None] = mapped_column(Integer, nullable=True, default=0)  # себестоимость штуки, тенге
    sku: Mapped[str | None] = mapped_column(String(64), nullable=True)  # код номенклатуры в 1С
    stock: Mapped[int] = mapped_column(Integer, default=0)
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id"), index=True)
    cell_number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200), default="")
    amount: Mapped[int] = mapped_column(Integer)
    # Себестоимость на момент покупки. None — не была указана в ячейке.
    cost: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sku: Mapped[str | None] = mapped_column(String(64), nullable=True)  # код 1С на момент покупки
    status: Mapped[str] = mapped_column(String(32), index=True)
    status_changed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    # Kaspi
    kaspi_op_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    kaspi_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    kaspi_closed: Mapped[bool] = mapped_column(Boolean, default=False)  # Kaspi дал финальный статус
    qr_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    qr_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_check_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_check_ok_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Выдача
    dispense_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dispense_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    dispensed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # товар выпал
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class KaspiSession(Base):
    """Одна строка (id=1): сессия кассира, общая для всех автоматов."""

    __tablename__ = "kaspi_session"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_sn: Mapped[str] = mapped_column(Text)
    vtoken_secret: Mapped[str] = mapped_column(Text)
    profile_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    org_name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class FinanceSettings(Base):
    """Одна строка (id=1): как считать налоги и комиссии в статистике.
    Ставки — в процентах. Налоговый режим компании задаёт бухгалтер."""

    __tablename__ = "finance_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # revenue — % от дохода (упрощённая декларация), profit — % от прибыли (КПН), none — не считать
    tax_mode: Mapped[str] = mapped_column(String(16), default="revenue")
    tax_rate: Mapped[float] = mapped_column(Float, default=4.0)
    vat_enabled: Mapped[bool] = mapped_column(Boolean, default=False)  # цены включают НДС
    vat_rate: Mapped[float] = mapped_column(Float, default=16.0)
    kaspi_fee_rate: Mapped[float] = mapped_column(Float, default=0.95)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class OneCSettings(Base):
    """Одна строка (id=1): обмен с 1С."""

    __tablename__ = "onec_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # push — сервер сам отправляет события в HTTP-сервис 1С; pull — 1С забирает их по расписанию
    mode: Mapped[str] = mapped_column(String(8), default="push")
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    username: Mapped[str | None] = mapped_column(String(200), nullable=True)
    password: Mapped[str | None] = mapped_column(String(200), nullable=True)
    pull_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class OneCEvent(Base):
    """Очередь событий для 1С: продажа, возврат, изменение остатка. id — порядковый номер (курсор для 1С)."""

    __tablename__ = "onec_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(80), unique=True)
    type: Mapped[str] = mapped_column(String(32))
    payload: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    next_try_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
