from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Numeric, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.item import Item

DEFAULT_WAREHOUSE_NAME = "Склад по умолчанию"


class Warehouse(Base):
    __tablename__ = "warehouses"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    stocks: Mapped[list[WarehouseStock]] = relationship(
        back_populates="warehouse", cascade="all, delete-orphan"
    )


class WarehouseStock(Base):
    __tablename__ = "warehouse_stock"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id", ondelete="CASCADE"))
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal(0), server_default="0")
    warehouse: Mapped[Warehouse] = relationship(back_populates="stocks")
    item: Mapped["Item"] = relationship()
    reservations: Mapped[list[Reservation]] = relationship(
        back_populates="stock", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("warehouse_id", "item_id", name="uq_warehouse_stock_item"),
        CheckConstraint("quantity >= 0", name="ck_warehouse_stock_quantity_non_negative"),
    )


class Reservation(Base):
    __tablename__ = "reservations"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    stock_id: Mapped[int] = mapped_column(
        ForeignKey("warehouse_stock.id", ondelete="CASCADE"), index=True
    )
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    task_id: Mapped[int | None] = mapped_column(
        ForeignKey("tasks.id", ondelete="SET NULL"), index=True
    )
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    stock: Mapped[WarehouseStock] = relationship(back_populates="reservations")

    __table_args__ = (CheckConstraint("quantity > 0", name="ck_reservations_quantity_positive"),)


class StockMovement(Base):
    __tablename__ = "stock_movements"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    operation_id: Mapped[UUID] = mapped_column(index=True)
    stock_id: Mapped[int] = mapped_column(ForeignKey("warehouse_stock.id"), index=True)
    stock: Mapped[WarehouseStock] = relationship()
    action: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # Keep historical identifiers even after the order and its tasks are deleted.
    order_id: Mapped[int | None] = mapped_column(BigInteger)
    task_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (CheckConstraint("quantity > 0", name="ck_stock_movements_positive"),)
