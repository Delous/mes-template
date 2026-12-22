"""Run with python -m unittest discover -s tests (requires aiosqlite)."""
import os
from decimal import Decimal
from importlib import import_module
from unittest import IsolatedAsyncioTestCase

from fastapi import HTTPException
from sqlalchemy import BigInteger, delete, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.ext.compiler import compiles

for key in ("DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD", "JWT_SECRET_KEY"):
    os.environ.setdefault(key, "test")

from app.core.schema import UserPublic
from app.db.base import Base
from app.db.models import Item, Reservation, Unit, Warehouse, WarehouseStock
from app.orders.schema import CreateOrderRequest, OrderDetailResponse
from app.orders.service import create_order, reserve_order
from app.tasks.schema import TaskResponse, UpdateTaskRequest
from app.tasks.service import update_task
from app.warehouses import Adjustment, StockRow, adjust_stock, list_stock


@compiles(BigInteger, "sqlite")
def sqlite_primary_key(element, compiler, **kwargs):
    return "INTEGER"


ADMIN = UserPublic(id=1, username="admin", full_name="Admin", role="admin", workstation_ids=[])


def material(item_id, quantity):
    return {"input_item_id": item_id, "quantity": str(quantity)}


def route(*steps, output=1, key="main"):
    return {
        "key": key, "name": key, "output_quantity": str(output),
        "steps": [
            {"operation_type_id": 1, "workstation_id": 1, "materials": inputs}
            for inputs in steps
        ],
    }


class StockTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite://")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as conn:
            tables = [t for t in Base.metadata.sorted_tables if "sensor" not in t.name]
            await conn.run_sync(Base.metadata.create_all, tables=tables)
        self.db = AsyncSession(engine, expire_on_commit=False, autoflush=False)
        self.addAsyncCleanup(self.db.close)
        self.db.add_all([
            Warehouse(id=1, name="Main"),
            Unit(id=1, name="kg", symbol="kg"),
            Item(id=1, unit_id=1, name="Raw", routes=[]),
            Item(id=2, unit_id=1, name="Part", routes=[
                route([material(1, 2), material(1, 1)], [material(1, 4)])
            ]),
            Item(id=3, unit_id=1, name="Product", routes=[route([material(2, 2)])]),
            WarehouseStock(warehouse_id=1, item_id=1, quantity=100),
        ])
        await self.db.commit()

    async def order(self, *lines, number="A"):
        request = CreateOrderRequest(
            number=number, lines=[dict(item_id=i, quantity=q) for i, q in lines]
        )
        created = await create_order(self.db, request)
        reserved = await reserve_order(self.db, created.id, ADMIN)
        return OrderDetailResponse.model_validate(reserved)

    async def transition(self, task, status, actual=None):
        payload = UpdateTaskRequest(status=status, actual_quantity_delta=actual)
        updated = await update_task(self.db, task.id, payload, ADMIN)
        return TaskResponse.model_validate(updated)

    async def balance(self, item_id=1):
        rows = await list_stock(1, self.db)
        row = StockRow.model_validate(next(row for row in rows if row.item_id == item_id))
        return row.quantity, row.reserved_quantity

    async def test_step_consumption_uses_plan_and_keeps_other_orders(self):
        order = await self.order((2, 3))
        await self.order((2, 1), number="B")
        first, second = sorted(order.tasks, key=lambda t: t.step_number)
        self.assertEqual(await self.balance(), (100, 28))
        await self.transition(first, "in_progress")
        self.assertEqual(await self.balance(), (100, 28))
        await self.transition(first, "done", actual=1)
        self.assertEqual(await self.balance(), (91, 19))
        with self.assertRaises(HTTPException):
            await self.transition(first, "done", actual=1)
        await self.transition(second, "cancelled")
        self.assertEqual(await self.balance(), (79, 7))

    async def test_partial_stock_is_consumed_by_parent(self):
        self.db.add(WarehouseStock(warehouse_id=1, item_id=2, quantity=3))
        await self.db.flush()
        order = await self.order((3, 2), (2, 1))
        self.assertEqual(await self.balance(2), (2, 2))
        self.assertEqual(await self.balance(), (100, 14))
        steps = sorted((t for t in order.tasks if t.item_id == 2), key=lambda t: t.step_number)
        self.assertEqual(steps[0].planned_quantity, 2)
        for task in steps:
            await self.transition(task, "in_progress")
            await self.transition(task, "done", actual=5)
        self.assertEqual(await self.balance(2), (2, 2))
        await self.transition(next(t for t in order.tasks if t.item_id == 3), "cancelled")
        self.assertEqual(await self.balance(2), (0, 0))

    async def test_direct_delivery_and_fully_stocked_product(self):
        self.db.add(WarehouseStock(warehouse_id=1, item_id=3, quantity=5))
        await self.db.flush()
        order = await self.order((3, 2), (1, 5))
        self.assertTrue(all(t.status == "done" for t in order.tasks))
        self.assertEqual(await self.balance(3), (3, 0))
        self.assertEqual(await self.balance(), (95, 0))
        with self.assertRaises(HTTPException):
            await reserve_order(self.db, order.id, ADMIN)
        self.assertEqual(await self.balance(), (95, 0))

    async def test_shortage_is_atomic_and_manual_removal_respects_reserve(self):
        await self.order((2, 10))
        with self.assertRaises(HTTPException) as error:
            await self.order((2, 4), (1, 3), number="B")
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(await self.balance(), (100, 70))
        with self.assertRaises(HTTPException):
            await adjust_stock(1, Adjustment(action="remove", lines=[
                {"item_id": 1, "quantity": 20}, {"item_id": 1, "quantity": 11},
            ]), self.db)
        self.assertEqual(await self.balance(), (100, 70))

    async def test_route_yield_and_rounding(self):
        part = await self.db.get(Item, 2)
        part.routes = [
            route([material(1, 1)], output=3, key="sub"),
            route([{"source_route_key": "sub", "quantity": "2"}]),
        ]
        await self.db.flush()
        order = await self.order((2, 1))
        task = next(t for t in order.tasks if t.route_key == "sub")
        self.assertEqual(task.planned_quantity, 2)
        self.assertEqual(await self.balance(), (100, Decimal("0.67")))
        await self.transition(task, "cancelled")
        self.assertEqual(await self.balance(), (Decimal("99.33"), 0))

    async def test_cancel_rolls_back_with_task_and_can_be_retried(self):
        order = await self.order((2, 1))
        await self.db.commit()
        second = next(t for t in order.tasks if t.step_number == 2)
        await self.transition(second, "cancelled")
        self.assertEqual(await self.balance(), (96, 3))
        await self.db.rollback()
        self.assertEqual(await self.balance(), (100, 7))
        await self.transition(second, "cancelled")
        await self.db.commit()
        self.assertEqual(await self.balance(), (96, 3))

    async def test_stocked_component_waits_for_its_consumer(self):
        await adjust_stock(1, Adjustment(action="add", lines=[
            {"item_id": 2, "quantity": 5},
        ]), self.db)
        order = await self.order((3, 2))
        self.assertEqual(await self.balance(2), (5, 4))
        self.assertEqual(await self.balance(), (100, 0))
        parent = next(t for t in order.tasks if t.item_id == 3)
        await self.transition(parent, "in_progress")
        await self.transition(parent, "done", actual=1)
        self.assertEqual(await self.balance(2), (1, 0))

    async def test_migrate_order_reserve_without_changing_stock(self):
        order = await self.order((2, 2))
        stock_id = await self.db.scalar(select(WarehouseStock.id))
        await self.db.execute(delete(Reservation))
        self.db.add(Reservation(order_id=order.id, stock_id=stock_id, quantity=14))
        await self.db.flush()
        migration = import_module("app.db.migrations.versions.20261222_1200_task_reservations")
        connection = await self.db.connection()
        await connection.run_sync(migration.split_reservations)
        self.assertEqual(await self.balance(), (100, 14))
        first = next(t for t in order.tasks if t.step_number == 1)
        await self.transition(first, "cancelled")
        self.assertEqual(await self.balance(), (94, 8))
