"""业务逻辑层（service）。路由只负责收参数、抛 HTTP 异常，规则都在这里。

对照原生版：那边的「规则」写在数据库的 RLS 策略里（owner_id = auth.uid()）；
这里没有 RLS，所以**每条查询都必须自己带上 owner_id 条件**。
我把它收在这一个文件里，任何接口都不会绕过去自己拼查询。
"""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import settings
from .models import Todo, User
from .security import dummy_verify, hash_password, utcnow, verify_password


# ----------------------------------------------------------------------
# 注册 / 登录
# ----------------------------------------------------------------------
def register_user(db: Session, username: str, password: str) -> User:
    """注册。账号唯一性既在应用层查一遍（给出友好提示），也靠数据库唯一索引兜底。"""
    if len(password) < settings.password_min_length:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"密码至少 {settings.password_min_length} 位",
        )

    exists = db.scalar(select(User.id).where(User.username == username))
    if exists is not None:
        # 这里的提示确实会暴露「该账号已存在」，但注册接口本来就必须告诉用户
        # 换一个用户名。真正要避免的是「登录接口」泄漏账号是否存在，见 authenticate。
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该账号已被注册，换一个试试")

    user = User(username=username, password_hash=hash_password(password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        # 并发注册同名账号时，应用层检查可能同时通过，最终由唯一索引拦住
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="该账号已被注册，换一个试试") from exc
    db.refresh(user)
    return user


def authenticate(db: Session, username: str, password: str) -> User:
    """校验账号密码。

    两处刻意的设计：
    1. 账号不存在也走一次哈希运算，让「不存在」和「密码错」耗时相近，防止枚举账号
    2. 两种情况都返回同一句提示，不告诉对方到底是哪一半错了
    """
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        dummy_verify()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号或密码不正确")

    if not verify_password(password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号或密码不正确")

    return user


# ----------------------------------------------------------------------
# 待办
# ----------------------------------------------------------------------
def list_todos(db: Session, owner_id: int) -> list[Todo]:
    return list(
        db.scalars(
            select(Todo)
            .where(Todo.owner_id == owner_id)  # ← 这里就是原生版 RLS 做的事
            .order_by(Todo.created_at.desc(), Todo.id.desc())
        )
    )


def create_todo(db: Session, owner_id: int, content: str) -> Todo:
    todo = Todo(owner_id=owner_id, content=content, done=False)
    db.add(todo)
    db.commit()
    db.refresh(todo)
    return todo


def _get_own_todo(db: Session, owner_id: int, todo_id: int) -> Todo:
    todo = db.scalar(select(Todo).where(Todo.id == todo_id, Todo.owner_id == owner_id))
    if todo is None:
        # 注意：不是自己的任务也返回 404，而不是 403。
        # 403 会告诉对方「这条存在但不属于你」，等于泄漏了 id 是否存在。
        # 前端也正是靠这个 404 决定要不要回滚乐观更新。
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在")
    return todo


def set_todo_done(db: Session, owner_id: int, todo_id: int, done: bool) -> Todo:
    todo = _get_own_todo(db, owner_id, todo_id)
    todo.done = done
    todo.done_at = utcnow() if done else None
    db.commit()
    db.refresh(todo)
    return todo


def delete_todo(db: Session, owner_id: int, todo_id: int) -> None:
    todo = _get_own_todo(db, owner_id, todo_id)
    db.delete(todo)
    db.commit()
