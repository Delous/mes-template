from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.schema import UserPublic
from app.db.models.order import Order
from app.db.models.task_history import TaskHistory
from app.db.models.warehouse import StockMovement
from app.orders.planning import build_plan
from app.stock import available_quantities, lock_input_stock, reserve_missing_inputs, reserve_stock
from app.tasks.planning import plan_step_tasks
from app.tasks.service import activate_ready_tasks


@dataclass
class Allocation:
    direct: dict[int, Decimal] = field(default_factory=lambda: defaultdict(Decimal))
    by_task: dict[tuple[int, int], Decimal] = field(default_factory=lambda: defaultdict(Decimal))
    production: dict[int, Decimal] = field(default_factory=dict)

    def totals(self) -> dict[int, Decimal]:
        required = defaultdict(Decimal, self.direct)
        for (_, item_id), amount in self.by_task.items():
            required[item_id] += amount
        return required


def stock_item_ids(order: Order) -> set[int]:
    ids = {line.item_id for line in order.lines}
    snapshots = {task.item_id: task.routes for task in order.tasks}
    for item_id, routes in snapshots.items():
        ids.add(item_id)
        for route in routes:
            for step in route["steps"]:
                ids.update(m["input_item_id"] for m in step["materials"] if m.get("input_item_id"))
    return ids


def allocate_stock(order: Order, plans, snapshots) -> Allocation:
    allocation = Allocation()
    remaining = {item_id: plan["stock_quantity"] for item_id, plan in plans.items()}

    def take_stock(item_id: int, demand: Decimal) -> Decimal:
        # Raw materials come entirely from stock. For manufactured inputs only
        # allocate the share that the planner deducted from production.
        if item_id not in remaining:
            return demand
        amount = min(demand, remaining[item_id])
        remaining[item_id] -= amount
        return amount

    # Give direct delivery priority if an item also appears in another product.
    for line in order.lines:
        amount = take_stock(line.item_id, line.quantity)
        if amount:
            allocation.direct[line.item_id] += amount

    tasks = {(task.item_id, task.route_key, task.step_number): task for task in order.tasks}
    for key, step in plan_step_tasks(snapshots).items():
        task = tasks.get(key)
        if task is None or task.workstation_id != step["workstation_id"]:
            raise HTTPException(409, "Маршрут изменился. Пересоздайте заказ.")
        allocation.production[task.id] = step["planned_quantity"]
        for material in step["materials"]:
            item_id = material.get("input_item_id")
            if not item_id:
                continue  # Internal route results never pass through the warehouse.
            amount = take_stock(item_id, Decimal(material["quantity"]))
            if amount:
                allocation.by_task[task.id, item_id] += amount
    return allocation


async def reserve_materials(session: AsyncSession, order: Order, user: UserPublic) -> None:
    if order.status == "reserved":
        pending = [task for task in order.tasks if task.status == "waiting_reservation"]
        if not pending:
            raise HTTPException(409, "Заказ уже зарезервирован")
        for task in pending:
            if not await reserve_missing_inputs(session, task, user.id):
                raise HTTPException(409, f"Недостаточно материалов для задачи №{task.id}")
            task.status = "to_do"
            session.add(TaskHistory(
                task_id=task.id, changed_by_id=user.id,
                old_status="waiting_reservation", new_status=task.status,
            ))
        await session.flush()
        return
    if order.status != "created" or any(t.status != "waiting_reservation" for t in order.tasks):
        raise HTTPException(409, "Заказ уже зарезервирован или статус заданий изменился")

    stocks = await lock_input_stock(session, stock_item_ids(order))
    available = await available_quantities(session, stocks)
    items, plans, snapshots = await build_plan(session, order.lines, available)
    allocation = allocate_stock(order, plans, snapshots)
    missing = [
        f"{items[item_id]['name']} — {amount - available.get(item_id, 0)}"
        for item_id, amount in allocation.totals().items()
        if amount > available.get(item_id, 0)
    ]
    if missing:
        raise HTTPException(409, "Недостаточно на складе: " + ", ".join(missing))

    delivery_id = uuid4()
    for item_id, amount in allocation.direct.items():
        stocks[item_id].quantity -= amount
        session.add(StockMovement(
            stock=stocks[item_id], action="remove", quantity=amount,
            operation_id=delivery_id, user_id=user.id, order_id=order.id,
        ))
    operation_id = uuid4()
    for (task_id, item_id), amount in allocation.by_task.items():
        reserve_stock(session, stocks[item_id], amount, order.id, task_id, user.id, operation_id)

    for task in order.tasks:
        if task.id in allocation.production:
            task.status = "waiting"
            task.planned_quantity = allocation.production[task.id]
            task.routes = snapshots[task.item_id]
        else:
            # Stock covers the whole branch, including its upstream steps.
            task.status = "done"
            task.actual_quantity = task.planned_quantity

    order.status = "reserved"
    await session.flush()
    await activate_ready_tasks(session, order.id, user.id, initial=True)
    for task in order.tasks:
        session.add(
            TaskHistory(
                task_id=task.id,
                changed_by_id=user.id,
                old_status="waiting_reservation",
                new_status=task.status,
                comment="Materials reserved for order",
            )
        )
    await session.flush()
