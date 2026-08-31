import json

from fastapi import APIRouter

from agent_backend.agent import extensions
from agent_backend.core.response import ApiResponse

router = APIRouter(tags=["extensions"])


@router.get("/extensions")
async def get_extensions() -> ApiResponse:
    """commands 供前端 / 菜单列出与发送前展开"""
    return ApiResponse.ok(
        {
            "commands": [
                {
                    "name": c.name,
                    "description": c.description,
                    "template": c.template,
                }
                for c in extensions.list_commands()
            ],
            "skills": [
                {"name": s.name, "description": s.description, "path": s.path}
                for s in extensions.list_skills()
            ],
        }
    )


@router.get("/extensions/agents-md")
async def get_agents_md() -> ApiResponse:
    """仅调试。各层指令原文（项目 AGENTS.md/CLAUDE.md + 全局 ~/.agents/AGENTS.md）
    按注入顺序拼接。全都不存在时 content 为空串——与注入行为一致：静默跳过。"""
    return ApiResponse.ok({"content": extensions.load_agents_md()})


@router.get("/extensions/system-suffix")
async def get_system_suffix() -> ApiResponse:
    suffix = extensions.build_system_suffix()
    return ApiResponse.ok({"chars": len(suffix), "suffix": suffix})


@router.get("/extensions/skills/{name}/render")
async def debug_render_skill(name: str) -> ApiResponse:
    raw = extensions.render_skill(name)
    return ApiResponse.ok({"raw": raw, "parsed": json.loads(raw)})
