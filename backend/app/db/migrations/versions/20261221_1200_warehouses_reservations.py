"""Move item balances into warehouses and add reservations.

Revision ID: 20261221_1200
Revises: 20261219_1200
"""
from alembic import op
import sqlalchemy as sa

revision = '20261221_1200'
down_revision = '20261219_1200'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'warehouses',
        sa.Column('id', sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column('name', sa.Text(), nullable=False, unique=True),
    )
    op.create_table(
        'warehouse_stock',
        sa.Column('id', sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column('warehouse_id', sa.BigInteger(), sa.ForeignKey('warehouses.id', ondelete='CASCADE'), nullable=False),
        sa.Column('item_id', sa.BigInteger(), sa.ForeignKey('items.id'), nullable=False),
        sa.Column('quantity', sa.Numeric(18, 2), nullable=False, server_default='0'),
        sa.UniqueConstraint('warehouse_id', 'item_id', name='uq_warehouse_stock_item'),
        sa.CheckConstraint('quantity >= 0', name='ck_warehouse_stock_quantity_non_negative'),
    )
    op.create_table(
        'reservations',
        sa.Column('id', sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column('stock_id', sa.BigInteger(), sa.ForeignKey('warehouse_stock.id', ondelete='CASCADE'), nullable=False),
        sa.Column('order_id', sa.BigInteger(), sa.ForeignKey('orders.id', ondelete='CASCADE'), nullable=False),
        sa.Column('task_id', sa.BigInteger(), sa.ForeignKey('tasks.id', ondelete='SET NULL'), nullable=True),
        sa.Column('quantity', sa.Numeric(18, 2), nullable=False),
        sa.CheckConstraint('quantity > 0', name='ck_reservations_quantity_positive'),
    )
    connection = op.get_bind()
    connection.execute(sa.text("INSERT INTO warehouses (id, name) VALUES (1, 'Основной склад')"))
    connection.execute(sa.text("SELECT setval(pg_get_serial_sequence('warehouses', 'id'), 1, true)"))
    connection.execute(sa.text(
        'INSERT INTO warehouse_stock (warehouse_id, item_id, quantity) '
        'SELECT 1, id, quantity_in_stock FROM items WHERE quantity_in_stock > 0'
    ))
    connection.execute(sa.text(
        "UPDATE orders SET status = 'reserved' WHERE status = 'created' "
        'AND EXISTS (SELECT 1 FROM tasks WHERE tasks.order_id = orders.id)'
    ))
    op.drop_constraint('ck_items_quantity_in_stock_non_negative', 'items', type_='check')
    op.drop_column('items', 'quantity_in_stock')


def downgrade():
    op.add_column('items', sa.Column('quantity_in_stock', sa.Numeric(18, 2), nullable=False, server_default='0'))
    op.execute('UPDATE items SET quantity_in_stock = COALESCE((SELECT SUM(quantity) FROM warehouse_stock WHERE item_id = items.id), 0)')
    op.drop_table('reservations')
    op.drop_table('warehouse_stock')
    op.drop_table('warehouses')
    op.create_check_constraint('ck_items_quantity_in_stock_non_negative', 'items', 'quantity_in_stock >= 0')
