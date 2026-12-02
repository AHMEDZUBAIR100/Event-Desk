import asyncio
from collections.abc import AsyncIterator, Coroutine
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings


def run_async[T](coro: Coroutine[Any, Any, T]) -> T:
    """Execute an async coroutine from synchronous Celery task code.

    When called inside an already-running event loop (e.g. Celery eager mode
    during ``pytest-asyncio`` or an async FastAPI handler), runs ``asyncio.run``
    on a dedicated worker thread so the caller's loop is never blocked or nested.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(asyncio.run, coro)
        return future.result()


@asynccontextmanager
async def async_task_session() -> AsyncIterator[AsyncSession]:
    """Provide an isolated async SQLAlchemy session bound to the current event loop."""
    engine = create_async_engine(settings.ASYNC_DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    try:
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise
    finally:
        await engine.dispose()
