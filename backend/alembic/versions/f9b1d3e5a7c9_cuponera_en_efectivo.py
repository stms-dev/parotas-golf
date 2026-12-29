"""cuponeras: forma de pago (transferencia o efectivo) y turno de caja

Revision ID: f9b1d3e5a7c9
Revises: e7a9c1b3d5f8
"""
from alembic import op
import sqlalchemy as sa

revision = "f9b1d3e5a7c9"
down_revision = "e7a9c1b3d5f8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("cuponeras") as lote:
        lote.add_column(sa.Column("pago_metodo", sa.String(length=14), nullable=False, server_default="TRANSFERENCIA"))
        lote.add_column(sa.Column("cash_session_id", sa.Integer(), nullable=True))
        lote.create_index("ix_cuponeras_cash_session_id", ["cash_session_id"])


def downgrade() -> None:
    with op.batch_alter_table("cuponeras") as lote:
        lote.drop_index("ix_cuponeras_cash_session_id")
        lote.drop_column("cash_session_id")
        lote.drop_column("pago_metodo")
