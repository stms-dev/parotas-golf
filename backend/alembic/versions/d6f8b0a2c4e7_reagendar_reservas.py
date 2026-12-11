"""reagendar reservas pagadas: cuántas veces se ha movido cada una

Revision ID: d6f8b0a2c4e7
Revises: a2c4e6f8b0d3
"""
import sqlalchemy as sa
from alembic import op

revision = "d6f8b0a2c4e7"
down_revision = "a2c4e6f8b0d3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "reservations",
        sa.Column("reagendada_veces", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("reservations", "reagendada_veces")
