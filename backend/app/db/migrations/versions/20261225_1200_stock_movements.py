"""Preserve existing balances and add warehouse routing and an audit log."""
from alembic import op
import sqlalchemy as sa

revision = "20261225_1200"
down_revision = "20261222_1300"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        UPDATE warehouses SET name = 'Склад по умолчанию'
        WHERE id = 1 AND name = 'Основной склад'
        AND NOT EXISTS (SELECT 1 FROM warehouses WHERE name = 'Склад по умолчанию')
    """)
    op.execute("""
        INSERT INTO warehouses (name) VALUES ('Склад по умолчанию')
        ON CONFLICT (name) DO NOTHING
    """)
    for field in ("input_warehouse_id", "output_warehouse_id"):
        op.add_column("items", sa.Column(field, sa.BigInteger(), sa.ForeignKey("warehouses.id")))
    op.create_table(
        "stock_movements",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("operation_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("stock_id", sa.BigInteger(), sa.ForeignKey("warehouse_stock.id"), nullable=False, index=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 2), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("order_id", sa.BigInteger()),
        sa.Column("task_id", sa.BigInteger(), index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_stock_movements_positive"),
    )


def downgrade():
    op.drop_table("stock_movements")
    op.drop_column("items", "output_warehouse_id")
    op.drop_column("items", "input_warehouse_id")
