from fastapi import APIRouter

from agent_backend.core.response import ApiResponse

router = APIRouter()


@router.get("/health")
def health():
    return ApiResponse.ok()
