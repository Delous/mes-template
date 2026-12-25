"""Stock operations share the caller's transaction and lock balances in item order."""
from collections import defaultdict
from collections.abc import Collection
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.item import Item
from app.db.models.task import Task
from app.db.models.warehouse import (
    DEFAULT_WAREHOUSE_NAME, Reservation, StockMovement, Warehouse, WarehouseStock,
)


async def default_warehouse_id(session: AsyncSession) -> int:
    warehouse_id = await session.scalar(
        select(Warehouse.id).where(Warehouse.name == DEFAULT_WAREHOUSE_NAME)
    )
    if warehouse_id is None:
        raise HTTPException(409, "Склад по умолчанию не настроен")
    return warehouse_id


async def lock_input_stock(
    session: AsyncSession, item_ids: Collection[int],
) -> dict[int, WarehouseStock]:
    default_id = await default_warehouse_id(session)
    stocks = await session.scalars(
        select(WarehouseStock).join(Item)
        .where(
            WarehouseStock.item_id.in_(item_ids),
            WarehouseStock.warehouse_id == func.coalesce(Item.input_warehouse_id, default_id),
        )
        .order_by(WarehouseStock.warehouse_id, WarehouseStock.item_id)
        .with_for_update(of=WarehouseStock)
        .execution_options(populate_existing=True)
    )
    return {stock.item_id: stock for stock in stocks}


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


def reserve_stock(
    session: AsyncSession, stock: WarehouseStock, amount: Decimal,
    order_id: int, task_id: int, user_id: int, operation_id: UUID,
) -> None:
    session.add(Reservation(
        stock_id=stock.id, order_id=order_id, task_id=task_id, quantity=amount,
    ))
    session.add(StockMovement(
        stock=stock, action="reserve", quantity=amount, user_id=user_id,
        operation_id=operation_id, order_id=order_id, task_id=task_id,
    ))


async def missing_inputs(session: AsyncSession, task: Task) -> dict[int, Decimal]:
    """Only physical inputs of this step, net of any stock already held for it."""
    if task.task_type != "operation" or not task.route_key or not task.step_number:
        return {}
    route = next(r for r in task.routes if r["key"] == task.route_key)
    required = defaultdict(Decimal)
    for material in route["steps"][task.step_number - 1]["materials"]:
        if item_id := material.get("input_item_id"):
            required[item_id] += Decimal(material["quantity"])
    if required:
        rows = await session.execute(
            select(WarehouseStock.item_id, Reservation.quantity)
            .join(Reservation).where(Reservation.task_id == task.id)
        )
        for item_id, amount in rows:
            required[item_id] -= amount
    return {key: value for key, value in required.items() if value > 0}


async def reserve_missing_inputs(session: AsyncSession, task: Task, user_id: int) -> bool:
    missing = await missing_inputs(session, task)
    if not missing:
        return True
    stocks = await lock_input_stock(session, missing.keys())
    available = await available_quantities(session, stocks)
    if any(amount > available.get(key, 0) for key, amount in missing.items()):
        return False
    operation_id = uuid4()
    for item_id, amount in missing.items():
        reserve_stock(session, stocks[item_id], amount, task.order_id, task.id, user_id, operation_id)
    await session.flush()
    return True


async def close_reservations(
    session: AsyncSession, task_id: int, user_id: int, *, consume: bool,
) -> None:
    rows = await session.execute(
        select(WarehouseStock, Reservation)
        .join(Reservation, Reservation.stock_id == WarehouseStock.id)
        .where(Reservation.task_id == task_id)
        .order_by(WarehouseStock.warehouse_id, WarehouseStock.item_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    operation_id = uuid4()
    for stock, reservation in rows.all():
        if consume:
            if stock.quantity < reservation.quantity:
                raise HTTPException(409, "Остаток на складе меньше резерва задания")
            stock.quantity -= reservation.quantity
        session.add(StockMovement(
            stock=stock, action="remove" if consume else "release", quantity=reservation.quantity,
            operation_id=operation_id, user_id=user_id, task_id=task_id, order_id=reservation.order_id,
        ))
        await session.delete(reservation)


async def cancel_task_stock(session: AsyncSession, task: Task, user_id: int) -> None:
    await close_reservations(session, task.id, user_id, consume=False)
    # Use the actual debits, independent of subsequent changes to item settings.
    rows = await session.execute(
        select(WarehouseStock, StockMovement.quantity)
        .join(StockMovement)
        .where(StockMovement.task_id == task.id, StockMovement.action == "remove")
        .order_by(WarehouseStock.warehouse_id, WarehouseStock.item_id)
        .with_for_update(of=WarehouseStock)
        .execution_options(populate_existing=True)
    )
    operation_id = uuid4()
    for stock, quantity in rows:
        stock.quantity += quantity
        session.add(StockMovement(
            stock=stock, action="return", quantity=quantity, user_id=user_id,
            operation_id=operation_id, task_id=task.id, order_id=task.order_id,
        ))


async def receive_output(session: AsyncSession, task: Task, user_id: int) -> None:
    if task.task_type != "operation":
        return
    # Internal route outputs and intermediate steps are work in progress.
    internal = {
        m.get("source_route_key") for route in task.routes
        for step in route["steps"] for m in step["materials"]
    }
    terminals = {
        (route["key"], len(route["steps"])) for route in task.routes
        if route["key"] not in internal
    }
    if task.routes and (task.route_key, task.step_number) not in terminals:
        return
    quantity = task.actual_quantity
    if len(terminals) > 1:
        # Parallel final routes together produce one item, only once.
        others = await session.scalars(select(Task).where(
            Task.order_id == task.order_id, Task.item_id == task.item_id,
            Task.task_type == "operation", Task.id != task.id,
        ))
        for other in others:
            if (other.route_key, other.step_number) in terminals:
                if other.status != "done":
                    return
                quantity = min(quantity, other.actual_quantity)
    item = await session.scalar(
        select(Item).where(Item.id == task.item_id)
        .with_for_update().execution_options(populate_existing=True)
    )
    warehouse_id = item.output_warehouse_id or await default_warehouse_id(session)
    stocks = await lock_stock(session, warehouse_id, [item.id])
    stock = stocks.get(item.id)
    if stock is None:
        stock = WarehouseStock(warehouse_id=warehouse_id, item_id=item.id, quantity=Decimal(0))
        session.add(stock)
    stock.quantity += quantity
    session.add(StockMovement(
        stock=stock, action="add", quantity=quantity, user_id=user_id,
        operation_id=uuid4(), order_id=task.order_id, task_id=task.id,
    ))
