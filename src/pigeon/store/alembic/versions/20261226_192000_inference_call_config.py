"""Add remote inference overrides to organization model bindings.

Revision ID: 20261226_192000
Revises: 20261213_120000
"""

import sqlalchemy as sa
from alembic import op

revision = "20261226_192000"
down_revision = "20261213_120000"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "org_model_bindings",
        sa.Column("call_config", sa.JSON(none_as_null=True), nullable=True),
    )


def downgrade() -> None:
    with op.batch_alter_table("org_model_bindings") as batch_op:
        batch_op.drop_column("call_config")
