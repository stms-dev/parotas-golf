"""Tipo de tarjeta (débito, crédito o prepago) en cobros y pagos de Tienda

Revision ID: a2c4e6f8b0d3
Revises: d1f3a5c7e9b2
"""
import sqlalchemy as sa
from alembic import op

revision = "a2c4e6f8b0d3"
down_revision = "d1f3a5c7e9b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("payments") as lote:
        lote.add_column(sa.Column("tipo_tarjeta", sa.String(10), nullable=True))
    with op.batch_alter_table("tienda_pagos") as lote:
        lote.add_column(sa.Column("tipo_tarjeta", sa.String(10), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("tienda_pagos") as lote:
        lote.drop_column("tipo_tarjeta")
    with op.batch_alter_table("payments") as lote:
        lote.drop_column("tipo_tarjeta")
