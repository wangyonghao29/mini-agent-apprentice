from uuid import uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from agent_backend.store.database import with_db
from agent_backend.store.models import ConversationRow


def _to_dict(row: ConversationRow) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


async def create_conversation() -> dict:
    """新建对话"""

    async def op(db: AsyncSession) -> dict:
        row = ConversationRow(id=str(uuid4()))
        db.add(row)
        await db.flush()
        await db.refresh(row)
        return _to_dict(row)

    return await with_db(op)


async def ensure_conversation(conversation_id: str) -> None:
    """不存在则先建"""

    async def op(db: AsyncSession) -> None:
        if await db.get(ConversationRow, conversation_id) is None:
            db.add(ConversationRow(id=conversation_id))

    await with_db(op)


async def get_conversation(conversation_id: str) -> dict | None:
    async def op(db: AsyncSession) -> dict | None:
        row = await db.get(ConversationRow, conversation_id)
        return _to_dict(row) if row else None

    return await with_db(op)


async def list_conversations() -> list[dict]:
    async def op(db: AsyncSession) -> list[dict]:
        rows = (
            (
                await db.execute(
                    select(ConversationRow).order_by(ConversationRow.updated_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return [_to_dict(r) for r in rows]

    return await with_db(op)


async def update_conversation_title(conversation_id: str, title: str) -> None:
    async def op(db: AsyncSession) -> None:
        await db.execute(
            update(ConversationRow)
            .where(ConversationRow.id == conversation_id)
            .values(title=title)
        )

    await with_db(op)


async def touch_conversation(conversation_id: str) -> None:
    """刷新最近活跃时间(list_conversations 的排序键)。"""

    async def op(db: AsyncSession) -> None:
        await db.execute(
            update(ConversationRow)
            .where(ConversationRow.id == conversation_id)
            .values(updated_at=func.now())
        )

    await with_db(op)


async def delete_conversation(conversation_id: str) -> None:
    """DELETE;CASCADE 在外键上,由数据库带走它的消息与审批。"""

    async def op(db: AsyncSession) -> None:
        await db.execute(
            delete(ConversationRow).where(ConversationRow.id == conversation_id)
        )

    await with_db(op)
