import re
import uuid

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.booking import Booking
from app.models.event import Event
from app.models.review import Review
from app.models.user import User

MAX_MENTIONS_PER_COMMENT = 10
MAX_RESOLVED_MENTIONS = 10

#: Matches @email@domain.tld or @handle not preceded by an identifier/email character.
_MENTION_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])@("
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    r"|[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
    r")"
)


def parse_mentions(comment: str) -> list[str]:
    """Extract up to ``MAX_MENTIONS_PER_COMMENT`` normalized, deduplicated ``@mention`` tokens.

    Plain email addresses without a leading ``@`` (e.g. ``info@example.com``) are
    ignored because the character before ``@`` is part of the local-part.
    """
    seen: set[str] = set()
    mentions: list[str] = []
    for raw_match in _MENTION_RE.findall(comment):
        token = raw_match.rstrip("._-").lower()
        if not token or token in seen:
            continue
        seen.add(token)
        mentions.append(token)
        if len(mentions) >= MAX_MENTIONS_PER_COMMENT:
            break
    return mentions


async def resolve_mentioned_users(
    db: AsyncSession,
    tokens: list[str],
    *,
    exclude_user_id: uuid.UUID | None = None,
    event_id: uuid.UUID | None = None,
) -> list[User]:
    """Resolve parsed ``@mention`` tokens to active, non-deleted users (capped)."""
    capped_tokens = tokens[:MAX_MENTIONS_PER_COMMENT]
    if not capped_tokens:
        return []

    email_tokens = [token for token in capped_tokens if "@" in token]
    handle_tokens = [token for token in capped_tokens if "@" not in token]

    match_clauses = []
    if email_tokens:
        match_clauses.append(func.lower(User.email).in_(email_tokens))
    if handle_tokens:
        match_clauses.extend(
            [
                func.lower(func.split_part(User.email, "@", 1)).in_(handle_tokens),
                func.lower(func.replace(User.full_name, " ", "_")).in_(handle_tokens),
                func.lower(func.replace(User.full_name, " ", ".")).in_(handle_tokens),
                func.lower(User.full_name).in_(handle_tokens),
            ]
        )

    priority_clauses = []
    if email_tokens:
        priority_clauses.append((func.lower(User.email).in_(email_tokens), 0))
    if event_id is not None:
        event_user_cond = or_(
            User.id.in_(select(Event.organizer_id).where(Event.id == event_id)),
            User.id.in_(
                select(Booking.user_id).where(
                    Booking.event_id == event_id,
                    Booking.deleted_at.is_(None),
                )
            ),
            User.id.in_(
                select(Review.user_id).where(
                    Review.event_id == event_id,
                    Review.deleted_at.is_(None),
                )
            ),
        )
        priority_clauses.append((event_user_cond, 1))

    stmt = select(User).where(
        User.deleted_at.is_(None),
        User.is_active.is_(True),
        or_(*match_clauses),
    )
    if exclude_user_id is not None:
        stmt = stmt.where(User.id != exclude_user_id)

    if priority_clauses:
        stmt = stmt.order_by(case(*priority_clauses, else_=2), User.id.asc())
    else:
        stmt = stmt.order_by(User.id.asc())

    stmt = stmt.limit(MAX_RESOLVED_MENTIONS)

    users = list((await db.execute(stmt)).scalars().all())
    unique_users: list[User] = []
    seen_ids: set[uuid.UUID] = set()
    for user in users:
        if user.id not in seen_ids:
            seen_ids.add(user.id)
            unique_users.append(user)
    return unique_users
