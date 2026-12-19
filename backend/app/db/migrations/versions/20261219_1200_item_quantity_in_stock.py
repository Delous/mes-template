"""Add non-negative item stock balances.

Revision ID: 20261219_1200
Revises: 20261113_1200
"""
from alembic import op
import sqlalchemy as sa

revision = '20261219_1200'
down_revision = '20261113_1200'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('items', sa.Column('quantity_in_stock', sa.Numeric(18, 2),
                                   nullable=False, server_default=sa.text('0')))
    op.create_check_constraint('ck_items_quantity_in_stock_non_negative', 'items',
                               'quantity_in_stock >= 0')


def downgrade():
    op.drop_constraint('ck_items_quantity_in_stock_non_negative', 'items', type_='check')
    op.drop_column('items', 'quantity_in_stock')
