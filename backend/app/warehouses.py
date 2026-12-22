from collections import defaultdict
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_admin
from app.db.models.item import Item
from app.db.models.unit import Unit
from app.db.models.warehouse import Warehouse, WarehouseStock
from app.db.session import get_session
from app.stock import available_quantities, lock_stock, reserved_totals

router = APIRouter(
    prefix="/api/v1/warehouses", tags=["warehouses"], dependencies=[Depends(require_admin)]
)


class AdjustmentLine(BaseModel):
    item_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0, max_digits=18, decimal_places=2)


class Adjustment(BaseModel):
    action: Literal["add", "remove"]
    lines: list[AdjustmentLine] = Field(min_length=1)


class StockRow(BaseModel):
    id: int
    warehouse_id: int
    item_id: int
    item_name: str
    unit_id: int
    unit: str
    quantity: Decimal
    reserved_quantity: Decimal


async def require_warehouse(session: AsyncSession, warehouse_id: int) -> None:
    if await session.get(Warehouse, warehouse_id) is None:
        raise HTTPException(404, "Склад не найден")


@router.get("")
async def list_warehouses(session: AsyncSession = Depends(get_session)):
    return (await session.scalars(select(Warehouse).order_by(Warehouse.id))).all()


@router.get("/{warehouse_id}/stock", response_model=list[StockRow])
async def list_stock(warehouse_id: int, session: AsyncSession = Depends(get_session)):
    await require_warehouse(session, warehouse_id)
    totals = reserved_totals()
    rows = await session.execute(
        select(
            WarehouseStock.id,
            WarehouseStock.warehouse_id,
            WarehouseStock.item_id,
            Item.name.label("item_name"),
            Item.unit_id,
            Unit.symbol.label("unit"),
            WarehouseStock.quantity,
            func.coalesce(totals.c.reserved_quantity, 0).label("reserved_quantity"),
        )
        .join(Item, Item.id == WarehouseStock.item_id)
        .join(Unit, Unit.id == Item.unit_id)
        .outerjoin(totals, totals.c.stock_id == WarehouseStock.id)
        .where(WarehouseStock.warehouse_id == warehouse_id, Item.deleted_at.is_(None))
        .order_by(func.lower(Item.name))
    )
    return rows.mappings().all()


@router.post("/{warehouse_id}/adjustments")
async def adjust_stock(
    warehouse_id: int, payload: Adjustment, session: AsyncSession = Depends(get_session)
):
    await require_warehouse(session, warehouse_id)
    quantities: dict[int, Decimal] = defaultdict(Decimal)
    for line in payload.lines:
        quantities[line.item_id] += line.quantity

    active_ids = await session.scalars(
        select(Item.id)
        .where(Item.id.in_(quantities), Item.deleted_at.is_(None))
        .order_by(Item.id)
        .with_for_update()
    )
    if set(active_ids) != quantities.keys():
        raise HTTPException(404, "Номенклатура не найдена")

    stocks = await lock_stock(session, warehouse_id, quantities.keys())
    if payload.action == "remove":
        available = await available_quantities(session, stocks)
        if any(amount > available.get(item_id, 0) for item_id, amount in quantities.items()):
            raise HTTPException(409, "Недостаточно свободного остатка на складе")

    for item_id, amount in quantities.items():
        if item_id not in stocks:
            stocks[item_id] = WarehouseStock(
                warehouse_id=warehouse_id, item_id=item_id, quantity=Decimal(0)
            )
            session.add(stocks[item_id])
        stocks[item_id].quantity += amount if payload.action == "add" else -amount

    await session.flush()
    return [
        {"id": stock.id, "item_id": stock.item_id, "quantity": stock.quantity}
        for stock in stocks.values()
    ]
