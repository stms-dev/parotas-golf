"""cuponeras: correo opcional que recibe copia de lo que se le manda al titular

Revision ID: e7a9c1b3d5f8
Revises: d6f8b0a2c4e7
"""
from alembic import op
import sqlalchemy as sa

revision = "e7a9c1b3d5f8"
down_revision = "d6f8b0a2c4e7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("cuponeras") as lote:
        lote.add_column(sa.Column("correo_copia", sa.String(length=180), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("cuponeras") as lote:
        lote.drop_column("correo_copia")
