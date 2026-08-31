import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agent_backend import store
from agent_backend.api import api_router
from agent_backend.core.exceptions import register_exception_handlers

# 应用日志走 root logger
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

_BACKEND_DIR = Path(__file__).resolve().parents[2]


def run_db_migrations() -> None:
    command.upgrade(Config(str(_BACKEND_DIR / "alembic.ini")), "head")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await asyncio.to_thread(run_db_migrations)
    # sidecar 握手信号:src-tauri 的 sidecar.rs 靠 stdout 探测这行输出判断后端就绪,
    # 不能改成 logging(默认走 stderr)或删除
    print("AGENT_BACKEND_READY", flush=True)
    yield
    await store.close_db()


app = FastAPI(title="agent-backend", lifespan=lifespan)

register_exception_handlers(app)

app.include_router(api_router, prefix="/api")

app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)
