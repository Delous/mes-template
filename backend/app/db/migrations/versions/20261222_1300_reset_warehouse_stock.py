"""Reset stock balances and reservations in every warehouse once."""

from alembic import op

revision = "20261222_1300"
down_revision = "20261222_1200"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("DELETE FROM reservations")
    op.execute("UPDATE warehouse_stock SET quantity = 0 WHERE quantity <> 0")


def downgrade():
    raise RuntimeError("Restoring stock balances and reservations requires a database backup")
