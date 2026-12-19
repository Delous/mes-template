from __future__ import annotations

from decimal import Decimal

from fastapi import HTTPException
from fastapi import status as http_status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.schema import UserPublic
from app.db.models.item import Item
from app.db.models.operation_type import OperationType
from app.db.models.workstation import Workstation
from app.db.models.unit import Unit
from app.tasks.planning import plan_order, plan_step_tasks, snapshot_routes
from app.db.models.order import Order, OrderLine
from app.db.models.task import Task, TaskDependency
from app.db.models.task_history import TaskHistory
from app.orders.schema import CreateOrderRequest, UpdateOrderRequest
from app.tasks.service import activate_ready_tasks


def order_options():
    return [selectinload(Order.lines)]


def order_detail_options():
    return [
        selectinload(Order.lines),
        selectinload(Order.tasks).selectinload(Task.item),
        selectinload(Order.tasks).selectinload(Task.order),
        selectinload(Order.tasks).selectinload(Task.dependencies).selectinload(TaskDependency.depends_on_task).selectinload(Task.item),
    ]


async def get_active_item(session: AsyncSession, item_id: int) -> Item:
    result = await session.execute(
        select(Item).where(Item.id == item_id, Item.deleted_at.is_(None))
    )
    item = result.scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=404, detail=f"Item not found: {item_id}")
    return item


async def create_order_tasks(session: AsyncSession, order: Order, lines: list[OrderLine]) -> None:
    records = (await session.scalars(select(Item))).all()
    items = {item.id: dict(id=item.id, name=item.name, unit_id=item.unit_id, routes=item.routes)
             for item in records}
    try:
        plans = plan_order(items, [dict(id=line.id, item_id=line.item_id, quantity=line.quantity)
                                   for line in lines])
        # Lock manufactured items in a stable order and reload balances after any
        # concurrent order commits. Stock and tasks are persisted atomically.
        locked_items = (await session.scalars(
            select(Item).where(Item.id.in_(plans)).order_by(Item.id)
            .with_for_update().execution_options(populate_existing=True)
        )).all()
        plans = plan_order(items, [dict(id=line.id, item_id=line.item_id, quantity=line.quantity)
                                   for line in lines],
                           stock={item.id: item.quantity_in_stock for item in locked_items
                                  if item.deleted_at is None})
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    operations = dict((await session.execute(select(OperationType.id, OperationType.name))).all())
    workstations = dict((await session.execute(select(Workstation.id, Workstation.name))).all())
    units = dict((await session.execute(select(Unit.id, Unit.symbol))).all())
    snapshots = {item_id: snapshot_routes(plan, items, operations, workstations, units)
                 for item_id, plan in plans.items()}
    stocked_items = {item_id for item_id, plan in plans.items() if plan['stock_quantity'] > 0}
    steps = plan_step_tasks(snapshots, stocked_items)
    tasks = {}
    for item in locked_items:
        if item.id not in stocked_items:
            continue
        quantity = plans[item.id]['stock_quantity']
        item.quantity_in_stock -= quantity
        task = Task(task_type='operation', status='done',
                    description=f"{order.number} | {item.name} | Со склада",
                    planned_quantity=quantity, actual_quantity=quantity,
                    defect_quantity=Decimal('0'), order_id=order.id,
                    order_line_id=plans[item.id]['line_id'], item_id=item.id,
                    routes=[], route_key=None, step_number=None, workstation_id=None)
        session.add(task)
        tasks[item.id, None, None] = task
    for key, step in steps.items():
        item_id, route_key, step_number = key
        task = Task(task_type='operation', status='waiting',
                    description=f"{order.number} | {items[item_id]['name']}",
                    planned_quantity=step['planned_quantity'], actual_quantity=Decimal('0'),
                    defect_quantity=Decimal('0'), order_id=order.id,
                    order_line_id=plans[item_id]['line_id'], item_id=item_id,
                    routes=snapshots[item_id], route_key=route_key, step_number=step_number,
                    workstation_id=step['workstation_id'])
        session.add(task)
        tasks[key] = task
    await session.flush()
    for key, step in steps.items():
        for dependency in sorted(step['dependencies'], key=str):
            session.add(TaskDependency(task_id=tasks[key].id,
                                       depends_on_task_id=tasks[dependency].id))


async def create_order(session: AsyncSession, payload: CreateOrderRequest) -> Order:
    existing_result = await session.execute(
        select(Order.id).where(Order.number == payload.number)
    )
    if existing_result.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="Order already exists")

    order = Order(number=payload.number, status="created", priority=payload.priority,
                  deadline=payload.deadline)
    session.add(order)
    await session.flush()

    lines = []
    for line_payload in payload.lines:
        await get_active_item(session, line_payload.item_id)
        line = OrderLine(
            order_id=order.id,
            item_id=line_payload.item_id,
            quantity=line_payload.quantity,
        )
        session.add(line)
        await session.flush()
        lines.append(line)
    await create_order_tasks(session, order, lines)
    # Autoflush is disabled: persist every dependency before checking readiness.
    # activate_ready_tasks eagerly loads dependencies, avoiding async lazy loads.
    await session.flush()
    await activate_ready_tasks(session)
    await session.flush()
    return await get_order_by_id(session, order.id)


async def get_order_by_id(session: AsyncSession, order_id: int) -> Order:
    result = await session.execute(
        select(Order)
        .options(*order_detail_options())
        .where(Order.id == order_id)
    )
    order = result.scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


async def update_order(session: AsyncSession, order_id: int, payload: UpdateOrderRequest) -> Order:
    order = await get_order_by_id(session, order_id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(order, field, value)
    await session.flush()
    # updated_at is generated by the database, so refresh it before serialization.
    await session.refresh(order, attribute_names=['updated_at'])
    return order


async def delete_order(session: AsyncSession, order_id: int, user: UserPublic) -> None:
    if user.role != "admin":
        raise HTTPException(
            status_code=http_status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )

    result = await session.execute(select(Order).where(Order.id == order_id))
    order = result.scalar_one_or_none()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    order_task_ids = select(Task.id).where(Task.order_id == order_id)
    await session.execute(
        delete(TaskDependency).where(
            TaskDependency.task_id.in_(order_task_ids)
            | TaskDependency.depends_on_task_id.in_(order_task_ids)
        ).execution_options(synchronize_session=False)
    )
    await session.execute(
        delete(TaskHistory)
        .where(TaskHistory.task_id.in_(order_task_ids))
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        delete(Task)
        .where(Task.order_id == order_id)
        .execution_options(synchronize_session=False)
    )
    await session.delete(order)
    await session.flush()


async def list_orders(
    session: AsyncSession,
    page: int,
    size: int,
) -> dict:
    total_result = await session.execute(select(func.count()).select_from(Order))
    total = total_result.scalar_one()

    result = await session.execute(
        select(Order)
        .options(*order_options())
        .order_by(Order.created_at.desc(), Order.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    return {
        "items": list(result.scalars().all()),
        "total": total,
        "page": page,
        "size": size,
    }
