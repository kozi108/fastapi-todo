"""请求 / 响应模型。输入校验放在这里，比在视图里手写 if 更可靠。"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RegisterIn(BaseModel):
    username: str = Field(min_length=3, max_length=20, pattern=r"^[A-Za-z0-9_\u4e00-\u9fa5]+$")
    password: str = Field(min_length=6, max_length=64)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        # 统一小写存库，避免 Zhang 和 zhang 被当成两个账号
        return value.strip().lower()


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=64)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.strip().lower()


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str


class TodoIn(BaseModel):
    content: str = Field(min_length=1, max_length=500)

    @field_validator("content")
    @classmethod
    def strip_and_check(cls, value: str) -> str:
        # 前端已 trim 过，这里再兜一层：只有空白字符的内容直接拒绝
        text = value.strip()
        if not text:
            raise ValueError("内容不能为空")
        return text


class TodoPatch(BaseModel):
    done: bool


class TodoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    content: str
    done: bool
    created_at: datetime
