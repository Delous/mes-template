"""Stock operations share the caller's transaction and lock balances in item order."""
from collections.abc import Collection
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.warehouse import Reservation, WarehouseStock


def reserved_totals():
    return (
        select(
            Reservation.stock_id,
            func.sum(Reservation.quantity).label("reserved_quantity"),
        )
        .group_by(Reservation.stock_id)
        .subquery()
    )


async def lock_stock(
    session: AsyncSession, warehouse_id: int, item_ids: Collection[int]
) -> dict[int, WarehouseStock]:
    stocks = await session.scalars(
        select(WarehouseStock)
        .where(
            WarehouseStock.warehouse_id == warehouse_id,
            WarehouseStock.item_id.in_(item_ids),
        )
        .order_by(WarehouseStock.item_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return {stock.item_id: stock for stock in stocks}


async def available_quantities(
    session: AsyncSession, stocks: dict[int, WarehouseStock]
) -> dict[int, Decimal]:
    # Read reservations after acquiring the locks to include concurrent commits.
    totals = reserved_totals()
    stock_ids = [stock.id for stock in stocks.values()]
    rows = await session.execute(select(totals).where(totals.c.stock_id.in_(stock_ids)))
    reserved = dict(rows.all())
    return {
        item_id: stock.quantity - reserved.get(stock.id, Decimal(0))
        for item_id, stock in stocks.items()
    }


async def consume_task_reservations(session: AsyncSession, task_id: int) -> None:
    """Each reservation stores the planned input for this step, including rounding."""
    rows = await session.execute(
        select(WarehouseStock, Reservation)
        .join(Reservation, Reservation.stock_id == WarehouseStock.id)
        .where(Reservation.task_id == task_id)
        .order_by(WarehouseStock.warehouse_id, WarehouseStock.item_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    for stock, reservation in rows.all():
        if stock.quantity < reservation.quantity:
            raise HTTPException(409, "Остаток на складе меньше резерва задания")
        stock.quantity -= reservation.quantity
        await session.delete(reservation)
