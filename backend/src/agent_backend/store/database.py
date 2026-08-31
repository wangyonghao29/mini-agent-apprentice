from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from agent_backend.core.config import settings

engine = create_async_engine(settings.database_url, echo=settings.database_echo)
async_session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
    engine, expire_on_commit=False
)


async def with_db[T](handler: Callable[[AsyncSession], Awaitable[T]]) -> T:

    db = async_session_factory()
    try:
        result = await handler(db)
        await db.commit()
        return result
    except Exception:
        await db.rollback()
        raise
    finally:
        await db.close()


async def close_db() -> None:
    await engine.dispose()
