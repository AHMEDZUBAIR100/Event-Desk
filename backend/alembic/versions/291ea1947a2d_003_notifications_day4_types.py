"""003_notifications_day4_types

Revision ID: 291ea1947a2d
Revises: b7d67ce97c86
Create Date: 2026-12-02 18:11:33.295871

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "291ea1947a2d"
down_revision: str | Sequence[str] | None = "b7d67ce97c86"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    for value in ("booking_confirmed", "event_cancelled", "new_review", "mention"):
        op.execute(f"ALTER TYPE notification_type_enum ADD VALUE IF NOT EXISTS '{value}'")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute(
        "DELETE FROM notifications WHERE type IN "
        "('booking_confirmed', 'event_cancelled', 'new_review', 'mention')"
    )
    op.execute("ALTER TYPE notification_type_enum RENAME TO notification_type_enum_old")
    op.execute(
        "CREATE TYPE notification_type_enum AS ENUM ("
        "'booking_confirmation', 'booking_cancellation', 'event_reminder', 'event_update', 'system'"
        ")"
    )
    op.execute(
        "ALTER TABLE notifications ALTER COLUMN type TYPE notification_type_enum "
        "USING type::text::notification_type_enum"
    )
    op.execute("DROP TYPE notification_type_enum_old")
