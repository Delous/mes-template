"""Assign old order reservations to their consuming operations without changing balances."""
from collections import defaultdict
from decimal import Decimal

from alembic import op
import sqlalchemy as sa

revision = "20261222_1200"
down_revision = "20261221_1200"
branch_labels = None
depends_on = None


def planned_inputs(task):
    # The previous version stored the full routes before reservation, but set
    # every task's planned_quantity to the remaining output of the whole item.
    routes = {route["key"]: route for route in task.routes}
    internal = {
        material.get("source_route_key")
        for route in routes.values()
        for step in route["steps"]
        for material in step["materials"]
    }
    output = next((r for key, r in routes.items() if key not in internal), None)
    if not output or task.route_key not in routes or not task.step_number:
        return
    scale = task.planned_quantity / Decimal(output["planned_quantity"])
    step = routes[task.route_key]["steps"][task.step_number - 1]
    for material in step["materials"]:
        if material.get("input_item_id"):
            quantity = Decimal(material["quantity"]) * scale
            yield material["input_item_id"], quantity.quantize(Decimal("0.01"))


def split_reservations(connection):
    metadata = sa.MetaData()
    reservations = sa.Table("reservations", metadata, autoload_with=connection)
    stock = metadata.tables["warehouse_stock"]
    tasks = metadata.tables["tasks"]
    lines = sa.Table("order_lines", metadata, autoload_with=connection)
    orders = connection.scalars(sa.select(reservations.c.order_id).distinct()).all()
    for order_id in orders:
        direct = defaultdict(Decimal)
        for line in connection.execute(sa.select(lines).where(lines.c.order_id == order_id)):
            direct[line.item_id] += line.quantity

        inputs = defaultdict(lambda: defaultdict(Decimal))
        active = sa.select(tasks).where(
            tasks.c.order_id == order_id,
            tasks.c.task_type == "operation",
            tasks.c.status.in_(["waiting", "to_do", "in_progress", "blocked"]),
        ).order_by(tasks.c.id)
        for task in connection.execute(active):
            for item_id, amount in planned_inputs(task):
                inputs[item_id][task.id] += amount

        existing = (
            sa.select(reservations, stock.c.item_id)
            .join(stock, reservations.c.stock_id == stock.c.id)
            .outerjoin(tasks, reservations.c.task_id == tasks.c.id)
            .where(reservations.c.order_id == order_id)
            .where(sa.or_(reservations.c.task_id.is_(None), tasks.c.item_id == stock.c.item_id))
        )
        for row in connection.execute(existing).all():
            # Never spend old balances retroactively. Keep direct deliveries and
            # any unmatched quantity on the order for explicit reconciliation.
            remaining = row.quantity
            for task_id, need in inputs[row.item_id].items():
                amount = min(need, remaining - direct[row.item_id])
                if amount <= 0:
                    continue
                connection.execute(reservations.insert().values(
                    order_id=order_id, stock_id=row.stock_id, task_id=task_id, quantity=amount
                ))
                remaining -= amount
            if remaining:
                connection.execute(reservations.update().where(reservations.c.id == row.id)
                                   .values(task_id=None, quantity=remaining))
            else:
                connection.execute(reservations.delete().where(reservations.c.id == row.id))


def upgrade():
    split_reservations(op.get_bind())
    op.create_index("ix_reservations_task_id", "reservations", ["task_id"])
    op.create_index("ix_reservations_stock_id", "reservations", ["stock_id"])


def downgrade():
    op.drop_index("ix_reservations_stock_id", table_name="reservations")
    op.drop_index("ix_reservations_task_id", table_name="reservations")
