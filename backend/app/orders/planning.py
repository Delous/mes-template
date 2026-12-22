"""Build the same route snapshots for order creation and stock-aware planning."""
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.item import Item
from app.db.models.operation_type import OperationType
from app.db.models.order import OrderLine
from app.db.models.unit import Unit
from app.db.models.workstation import Workstation
from app.tasks.planning import plan_order, snapshot_routes


async def build_plan(
    session: AsyncSession,
    lines: list[OrderLine],
    available: dict[int, Decimal] | None = None,
):
    records = await session.execute(select(Item.id, Item.name, Item.unit_id, Item.routes))
    items = {row["id"]: row for row in records.mappings()}
    demand = [
        {"id": line.id, "item_id": line.item_id, "quantity": line.quantity}
        for line in lines
    ]
    try:
        plans = plan_order(items, demand, stock=available)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error

    operations = dict((await session.execute(select(OperationType.id, OperationType.name))).all())
    workstations = dict((await session.execute(select(Workstation.id, Workstation.name))).all())
    units = dict((await session.execute(select(Unit.id, Unit.symbol))).all())
    snapshots = {
        item_id: snapshot_routes(plan, items, operations, workstations, units)
        for item_id, plan in plans.items()
    }
    return items, plans, snapshots
