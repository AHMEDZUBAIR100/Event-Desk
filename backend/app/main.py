import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

import redis.asyncio as aioredis
from fastapi import Depends, FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.router import router as audit_router
from app.auth.router import router as auth_router
from app.bookings.router import router as bookings_router
from app.core.config import settings
from app.core.redis import close_redis, get_redis
from app.db.session import engine, get_db
from app.events.router import router as events_router
from app.notifications.router import router as notifications_router
from app.realtime.manager import manager as realtime_manager
from app.realtime.router import router as realtime_router
from app.reviews.router import router as reviews_router
from app.schemas.health import HealthResponse, ReadinessResponse
from app.users.router import router as users_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Lifespan context manager for application startup and shutdown."""
    get_redis()
    yield
    await realtime_manager.shutdown()
    await close_redis()
    await engine.dispose()


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="0.1.0",
    description="Concurrency-safe Event Management & Ticket Booking API",
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS Middleware setup
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API v1 routers
app.include_router(auth_router, prefix=settings.API_V1_STR)
app.include_router(users_router, prefix=settings.API_V1_STR)
app.include_router(events_router, prefix=settings.API_V1_STR)
app.include_router(bookings_router, prefix=settings.API_V1_STR)
app.include_router(reviews_router, prefix=settings.API_V1_STR)
app.include_router(notifications_router, prefix=settings.API_V1_STR)
app.include_router(audit_router, prefix=settings.API_V1_STR)
app.include_router(realtime_router)


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["Health"],
    summary="Liveness check",
)
async def health_check() -> HealthResponse:
    """Liveness probe to verify that the application server is responding."""
    return HealthResponse(
        status="ok",
        service=settings.PROJECT_NAME,
        version="0.1.0",
    )


@app.get(
    "/health/ready",
    response_model=ReadinessResponse,
    tags=["Health"],
    summary="Readiness check",
)
async def readiness_check(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JSONResponse:
    """Readiness probe checking PostgreSQL and Redis connectivity."""
    db_status = "ok"
    redis_status = "ok"

    # Check Database connection
    try:
        await db.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        logger.warning("Readiness database probe failed: %s", exc)
        db_status = "unhealthy"

    # Check Redis connection
    redis_client: aioredis.Redis | None = None
    try:
        redis_client = aioredis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        await redis_client.ping()
    except (aioredis.RedisError, OSError, TimeoutError) as exc:
        logger.warning("Readiness Redis probe failed: %s", exc)
        redis_status = "unhealthy"
    finally:
        if redis_client is not None:
            await redis_client.aclose()

    is_ready = db_status == "ok" and redis_status == "ok"
    content = {
        "status": "ready" if is_ready else "not_ready",
        "database": db_status,
        "redis": redis_status,
        "service": settings.PROJECT_NAME,
    }

    status_code = status.HTTP_200_OK if is_ready else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=status_code, content=content)
