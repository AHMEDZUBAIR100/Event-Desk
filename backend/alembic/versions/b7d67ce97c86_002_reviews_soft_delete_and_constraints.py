"""002_reviews_soft_delete_and_constraints

Revision ID: b7d67ce97c86
Revises: 3b5621043735
Create Date: 2026-12-02 18:07:51.313185

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7d67ce97c86"
down_revision: str | Sequence[str] | None = "3b5621043735"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("reviews", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f("ix_reviews_deleted_at"), "reviews", ["deleted_at"], unique=False)
    op.alter_column("reviews", "rating", existing_type=sa.Integer(), nullable=True)
    op.drop_constraint("ck_reviews_rating_range", "reviews", type_="check")
    op.create_check_constraint(
        "ck_reviews_rating_range",
        "reviews",
        "(parent_id IS NULL AND rating IS NOT NULL AND rating >= 1 AND rating <= 5) "
        "OR (parent_id IS NOT NULL AND rating IS NULL)",
    )
    op.create_index(
        "uq_reviews_user_event_active",
        "reviews",
        ["event_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("parent_id IS NULL AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(
        "uq_reviews_user_event_active",
        table_name="reviews",
        postgresql_where=sa.text("parent_id IS NULL AND deleted_at IS NULL"),
    )
    op.execute("DELETE FROM reviews WHERE parent_id IS NOT NULL OR rating IS NULL")
    op.drop_constraint("ck_reviews_rating_range", "reviews", type_="check")
    op.create_check_constraint(
        "ck_reviews_rating_range",
        "reviews",
        "rating >= 1 AND rating <= 5",
    )
    op.alter_column("reviews", "rating", existing_type=sa.Integer(), nullable=False)
    op.drop_index(op.f("ix_reviews_deleted_at"), table_name="reviews")
    op.drop_column("reviews", "deleted_at")
