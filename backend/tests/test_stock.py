"""Exercise the application services in an isolated database."""
import os
from decimal import Decimal
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import BigInteger, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

for key in ("DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD", "JWT_SECRET_KEY"):
    os.environ.setdefault(key, "test")

from app.catalogs.item.schema import ItemUpdate
from app.catalogs.item.service import update_item
from app.core import create_admin
from app.core.schema import UserPublic
from app.db.base import Base
from app.db.models import Item, OperationType, Unit, User, Warehouse, Workstation
from app.db.models.warehouse import DEFAULT_WAREHOUSE_NAME
from app.orders.schema import CreateOrderRequest, OrderDetailResponse
from app.orders.service import create_order, delete_order, reserve_order
from app.tasks.schema import TaskResponse, UpdateTaskRequest
from app.tasks.service import update_task
from app.warehouses import (
    Adjustment, WarehouseCreate, adjust_stock, create_warehouse, list_history, list_stock,
)


@compiles(BigInteger, "sqlite")
def compile_integer(*args, **kwargs):
    return "INTEGER"


def route(*inputs):
    return [dict(key="main", name="Main", output_quantity="1", steps=[
        dict(operation_type_id=1, workstation_id=1, materials=[
            dict(input_item_id=item, quantity="2") for item in materials
        ]) for materials in inputs
    ])]


class StockTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        engine = create_async_engine("sqlite+aiosqlite://")
        self.addAsyncCleanup(engine.dispose)
        async with engine.begin() as conn:
            await conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            tables = [t for t in Base.metadata.sorted_tables if "sensor" not in t.name]
            await conn.run_sync(Base.metadata.create_all, tables=tables)
        self.factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
        self.db = self.factory()
        self.addAsyncCleanup(self.db.close)
        self.admin = UserPublic(id=1, role="admin", full_name="A", username="admin", workstation_ids=[])
        self.operator = UserPublic(id=2, role="operator", full_name="B", username="bob", workstation_ids=[1])
        for actor in [self.admin, self.operator]:
            self.db.add(User(**actor.model_dump(exclude={"workstation_ids"}), hashed_password="x"))
        self.db.add_all([Unit(id=1, name="Piece", symbol="pc"), OperationType(id=1, name="Cut"),
                         Workstation(id=1, name="A")])
        for name in ["Raw", DEFAULT_WAREHOUSE_NAME, "Results"]:
            await create_warehouse(WarehouseCreate(name=name), self.db)
        self.db.add_all([
            Item(id=1, name="Wire", unit_id=1, input_warehouse_id=1),
            Item(id=2, name="Tape", unit_id=1),
            Item(id=3, name="Part", unit_id=1, routes=route([1, 2])),
            Item(id=4, name="Product", unit_id=1, output_warehouse_id=3, routes=route([3], [])),
        ])
        await self.db.commit()
        await self.adjust(1, "add", (1, 10))
        await self.adjust(2, "add", (1, 30), (2, 10))

    async def adjust(self, warehouse, action, *lines):
        payload = Adjustment(action=action, lines=[dict(item_id=i, quantity=q) for i, q in lines])
        await adjust_stock(warehouse, payload, self.db, self.admin)

    async def balance(self, warehouse, item):
        rows = await list_stock(warehouse, self.db)
        return next(((r.quantity, r.reserved_quantity) for r in rows if r.item_id == item), (0, 0))

    async def history(self, warehouse):
        return (await list_history(warehouse, 1, 20, self.db)).items

    async def order(self, item=3, quantity=1):
        order = await create_order(self.db, CreateOrderRequest(
            number="1", lines=[dict(item_id=item, quantity=quantity)],
        ))
        self.assertTrue(all(t.status == "waiting_reservation" for t in order.tasks))
        reserved = await reserve_order(self.db, order.id, self.admin)
        return OrderDetailResponse.model_validate(reserved)

    async def change(self, task, status, quantity=None, actor=None):
        updated = await update_task(self.db, task.id, UpdateTaskRequest(
            status=status, actual_quantity_delta=quantity,
        ), actor or self.operator)
        return TaskResponse.model_validate(updated)

    async def test_cancel_after_start_returns_to_original_warehouses(self):
        task, = (await self.order()).tasks
        self.assertEqual(await self.balance(1, 1), (10, 2))
        self.assertEqual(await self.balance(2, 1), (30, 0))
        self.assertEqual(await self.balance(2, 2), (10, 2))
        with self.assertRaises(HTTPException):
            await self.adjust(1, "remove", (1, 9))
        await self.change(task, "in_progress")
        self.assertEqual(await self.balance(1, 1), (8, 0))
        await self.change(task, "blocked", actor=self.admin)
        await self.change(task, "in_progress", actor=self.admin)
        self.assertEqual(await self.balance(1, 1), (8, 0))
        await update_item(self.db, 1, ItemUpdate(input_warehouse_id=None))
        await self.change(task, "cancelled", actor=self.admin)
        self.assertEqual(await self.balance(1, 1), (10, 0))
        self.assertEqual(await self.balance(2, 2), (10, 0))
        entries = await self.history(1)
        self.assertEqual([(e.action, e.user_id) for e in entries],
                         [("return", 1), ("remove", 2), ("reserve", 1), ("add", 1)])
        self.assertEqual(entries[1].lines[0].task_id, task.id)
        self.assertEqual(len((await self.history(2))[-1].lines), 2)

    async def test_cancel_before_start_only_releases(self):
        task, = (await self.order()).tasks
        await self.change(task, "cancelled", actor=self.admin)
        self.assertEqual(await self.balance(1, 1), (10, 0))
        self.assertEqual([e.action for e in await self.history(1)], ["release", "reserve", "add"])

    async def test_shortage_does_not_draw_from_another_warehouse(self):
        await self.adjust(1, "remove", (1, 10))
        with self.assertRaises(HTTPException) as error:
            await self.order()
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(await self.balance(2, 2), (10, 0))
        self.assertEqual(await self.balance(2, 1), (30, 0))

    async def test_partial_stock_and_multistep_output(self):
        await self.adjust(2, "add", (3, 1))
        order = await self.order(4)
        part, first, last = sorted(order.tasks, key=lambda t: (t.item_id, t.step_number))
        self.assertEqual(await self.balance(2, 3), (1, 1))
        await self.change(part, "in_progress")
        await self.change(part, "done", 1)
        self.assertEqual(await self.balance(2, 3), (2, 2))
        self.assertEqual((await self.history(2))[0].user_id, self.admin.id)
        await self.change(first, "in_progress")
        self.assertEqual(await self.balance(2, 3), (0, 0))
        await self.change(first, "done", 1)
        self.assertEqual(await self.history(3), [])
        await self.change(last, "in_progress")
        await self.change(last, "done", "0.75")
        self.assertEqual(await self.balance(3, 4), (Decimal("0.75"), 0))
        with self.assertRaises(HTTPException):
            await self.change(last, "done", 1, actor=self.admin)
        self.assertEqual(len(await self.history(3)), 1)

    async def test_short_output_can_be_reserved_after_replenishment(self):
        order = await self.order(4)
        part = next(t for t in order.tasks if t.item_id == 3)
        await self.change(part, "in_progress")
        await self.change(part, "done", 1)
        await self.adjust(2, "add", (3, 1))
        await reserve_order(self.db, order.id, self.admin)
        self.assertEqual(await self.balance(2, 3), (2, 2))
        with self.assertRaises(HTTPException):
            await reserve_order(self.db, order.id, self.admin)

    async def test_delete_order_retains_movement_history(self):
        order = await self.order()
        await self.change(order.tasks[0], "in_progress")
        await delete_order(self.db, order.id, self.admin)
        self.assertEqual(await self.balance(1, 1), (10, 0))
        self.assertEqual((await self.history(1))[0].lines[0].task_id, order.tasks[0].id)

    async def test_existing_admin_still_ensures_default_warehouse(self):
        warehouse = await self.db.get(Warehouse, 2)
        warehouse.name = "Extra"
        await self.db.commit()
        with patch.object(create_admin, "SessionMaker", self.factory), patch.dict(
            os.environ, ADMIN_PASSWORD="test", ADMIN_USERNAME="admin",
        ):
            await create_admin.main()
            await create_admin.main()
        ids = await self.db.scalars(select(Warehouse.id).where(Warehouse.name == DEFAULT_WAREHOUSE_NAME))
        self.assertEqual(ids.all(), [4])

    async def test_operator_cancel_restores_only_consumed_materials(self):
        task, = (await self.order()).tasks
        await self.change(task, "in_progress")
        await self.change(task, "cancelled")
        self.assertEqual(await self.balance(1, 1), (10, 0))
        self.assertEqual(await self.balance(2, 2), (10, 0))
        self.assertEqual(await self.balance(2, 3), (0, 0))
        self.assertEqual((await self.history(1))[0].user_id, self.operator.id)
        with self.assertRaises(HTTPException):
            await self.change(task, "cancelled", actor=self.admin)

    async def test_direct_delivery_does_not_create_output(self):
        await self.adjust(2, "add", (3, 5))
        order = await self.order(3, 2)
        self.assertEqual(order.tasks[0].status, "done")
        self.assertEqual(await self.balance(2, 3), (3, 0))
        self.assertEqual(await self.balance(1, 1), (10, 0))
        entry = (await self.history(2))[0]
        self.assertEqual((entry.action, entry.order_id), ("remove", order.id))

    async def test_invalid_warehouse_is_rejected(self):
        with self.assertRaises(HTTPException) as error:
            await update_item(self.db, 1, ItemUpdate(output_warehouse_id=777))
        self.assertEqual(error.exception.status_code, 404)
