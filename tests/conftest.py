"""测试脚手架：每个测试用独立的临时 SQLite，互不干扰。"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db import Base, get_db
from app.main import app


@pytest.fixture()
def engine(tmp_path):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    eng = create_engine(url, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def client_factory(engine) -> Iterator:
    """返回一个工厂，可以造多个客户端共用同一个库（用来测数据隔离）。

    注意这里用 TestClient(app) 而不是 with TestClient(app)：
    带 with 会触发 lifespan，在项目目录里建出生产用的 todo.db，测试不该有副作用。
    """
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db() -> Iterator[Session]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield lambda: TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def client(client_factory):
    return client_factory()
