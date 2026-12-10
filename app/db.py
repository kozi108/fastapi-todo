"""数据库连接与会话管理（SQLAlchemy 2.0 同步写法）。"""

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import DATA_DIR, settings

# SQLite 不会自动创建文件的父目录，父目录不存在时会报 "unable to open database file"。
# 放到这里而不是放 main.py，是为了让脚本、测试直接 import 也能用。
if settings.database_url.startswith("sqlite"):
    DATA_DIR.mkdir(parents=True, exist_ok=True)

# SQLite 默认禁止跨线程复用连接，FastAPI 的线程池会用到不同线程，必须关掉这个检查。
# 换成 PostgreSQL 时这些 connect_args 自然失效，不需要改别处。
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    echo=False,
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    """所有 ORM 模型的基类。"""


def get_db() -> Iterator[Session]:
    """FastAPI 依赖：每个请求一个 Session，请求结束自动关闭。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
