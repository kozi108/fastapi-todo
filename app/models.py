"""ORM 模型：用户、待办。

数据关系：User 1 ── N Todo（一条待办必然属于一个用户）。

对照原生版：那边用户表由云服务托管，业务表只有 todos；
这里用户表是自己建的，因为「账号密码登录」意味着密码哈希必须存在我们自己的库里。
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    # unique + index：既保证账号唯一，又让登录时按账号查人能走索引
    username: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    # 存的是 "算法$参数$盐$哈希"，绝不存明文，也绝不存不加盐的裸哈希
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    todos: Mapped[list["Todo"]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Todo(Base):
    __tablename__ = "todos"

    id: Mapped[int] = mapped_column(primary_key=True)
    # ondelete CASCADE：删用户时任务跟着走，靠数据库而不是应用层逐个删
    owner_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    done: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    owner: Mapped[User] = relationship(back_populates="todos")

    __table_args__ = (
        # 列表查询固定是「按人过滤 + 按时间倒序」，复合索引让过滤和排序共用一个索引。
        # 对应原生版里的 todos_owner_created_idx。
        Index("ix_todos_owner_created", "owner_id", "created_at"),
    )
