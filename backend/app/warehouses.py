from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_admin
from app.core.schema import UserPublic
from app.db.models.item import Item
from app.db.models.unit import Unit
from app.db.models.user import User
from app.db.models.warehouse import StockMovement, Warehouse, WarehouseStock
from app.db.session import get_session
from app.stock import available_quantities, lock_stock, reserved_totals

router = APIRouter(
    prefix="/api/v1/warehouses", tags=["warehouses"], dependencies=[Depends(require_admin)]
)


class WarehouseCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=256)


class WarehouseResponse(WarehouseCreate):
    id: int


class MovementLine(BaseModel):
    task_id: int | None
    item_id: int
    item_name: str
    quantity: Decimal
    unit: str


class Movement(BaseModel):
    operation_id: UUID
    created_at: datetime
    action: str
    user_id: int
    user_name: str
    order_id: int | None
    lines: list[MovementLine] = Field(default_factory=list)


class MovementPage(BaseModel):
    items: list[Movement]
    page: int
    size: int
    total: int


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


@router.post("", response_model=WarehouseResponse, status_code=201)
async def create_warehouse(payload: WarehouseCreate, session: AsyncSession = Depends(get_session)):
    warehouse = Warehouse(name=payload.name)
    session.add(warehouse)
    try:
        await session.flush()
    except IntegrityError as error:
        raise HTTPException(409, "Склад с таким названием уже существует") from error
    return warehouse


@router.get("", response_model=list[WarehouseResponse])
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
    warehouse_id: int, payload: Adjustment, session: AsyncSession = Depends(get_session),
    user: UserPublic = Depends(require_admin),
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

    operation_id = uuid4()
    for item_id, amount in quantities.items():
        if item_id not in stocks:
            stocks[item_id] = WarehouseStock(
                warehouse_id=warehouse_id, item_id=item_id, quantity=Decimal(0)
            )
            session.add(stocks[item_id])
        stocks[item_id].quantity += amount if payload.action == "add" else -amount
        session.add(StockMovement(
            stock=stocks[item_id], action=payload.action, quantity=amount,
            user_id=user.id, operation_id=operation_id,
        ))

    await session.flush()
    return [
        {"id": stock.id, "item_id": stock.item_id, "quantity": stock.quantity}
        for stock in stocks.values()
    ]


@router.get("/{warehouse_id}/history", response_model=MovementPage)
async def list_history(
    warehouse_id: int, page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_session),
):
    await require_warehouse(session, warehouse_id)
    # Page by operation, keeping all the lines of a single adjustment together.
    operations = (
        select(StockMovement.operation_id, func.max(StockMovement.id).label("last_id"))
        .join(WarehouseStock)
        .where(WarehouseStock.warehouse_id == warehouse_id)
        .group_by(StockMovement.operation_id)
        .subquery()
    )
    total = await session.scalar(select(func.count()).select_from(operations))
    recent = (
        select(operations).order_by(operations.c.last_id.desc())
        .offset((page - 1) * size).limit(size).subquery()
    )
    rows = await session.execute(
        select(StockMovement, User.full_name, Item.id, Item.name, Unit.symbol)
        .join(recent, recent.c.operation_id == StockMovement.operation_id)
        .join(User, User.id == StockMovement.user_id)
        .join(WarehouseStock, WarehouseStock.id == StockMovement.stock_id)
        .join(Item, Item.id == WarehouseStock.item_id)
        .join(Unit, Unit.id == Item.unit_id)
        .where(WarehouseStock.warehouse_id == warehouse_id)
        .order_by(recent.c.last_id.desc(), StockMovement.id)
    )
    grouped = {}
    for entry, user_name, item_id, name, unit in rows:
        if entry.operation_id not in grouped:
            grouped[entry.operation_id] = Movement(
                operation_id=entry.operation_id, created_at=entry.created_at, action=entry.action,
                user_id=entry.user_id, user_name=user_name, order_id=entry.order_id,
            )
        grouped[entry.operation_id].lines.append(MovementLine(
            task_id=entry.task_id, item_id=item_id, item_name=name, quantity=entry.quantity, unit=unit,
        ))
    return MovementPage(items=list(grouped.values()), total=total, page=page, size=size)
