"""应用入口：装配路由、建表、托管前端静态文件。

启动：
    .venv/Scripts/python -m uvicorn app.main:app --reload --port 8000
"""

from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from .db import Base, engine
from .routers import auth, todos

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 演示项目直接建表。真实项目用 Alembic 迁移，否则改字段只能删库重建。
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="今日待办!! API",
    description="FastAPI + SQLAlchemy 版的今日待办后端，前端复用原生版本。",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(auth.router)
app.include_router(todos.router)


@app.get("/api/health", tags=["meta"])
def health() -> dict:
    return {"status": "ok"}


# 静态站点挂在最后：它会把 / 之下的所有路径都接走，
# 放前面会把 /api/* 一起吞掉（顺序很重要）。
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
