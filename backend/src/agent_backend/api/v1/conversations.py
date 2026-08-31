"""对话管理端点:供前端对话列表与历史时间线恢复。"""

from fastapi import APIRouter

from agent_backend import store
from agent_backend.core.exceptions import NotFoundException
from agent_backend.core.response import ApiResponse

router = APIRouter()


@router.post("/conversations")
async def create_conversation() -> ApiResponse:
    return ApiResponse.ok(await store.create_conversation())


@router.get("/conversations")
async def list_conversations() -> ApiResponse:
    return ApiResponse.ok(await store.list_conversations())


@router.get("/conversations/{conversation_id}/messages")
async def get_messages(conversation_id: str) -> ApiResponse:
    """供前端恢复时间线:协议消息数组,原样还原(多余存储列不带出)。"""
    if await store.get_conversation(conversation_id) is None:
        raise NotFoundException("对话不存在")
    return ApiResponse.ok(await store.load_messages(conversation_id))


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str) -> ApiResponse:
    if await store.get_conversation(conversation_id) is None:
        raise NotFoundException("对话不存在")
    await store.delete_conversation(conversation_id)  # CASCADE 带走它的消息与审批
    return ApiResponse.ok()
