"""集中配置。所有可调项都走环境变量，默认值仅供本地开发。

上线相关的两处默认值在这里被特殊处理，原因见各自注释：
- JWT_SECRET：绝不允许用固定字符串上线，否则任何人都能伪造 token
- COOKIE_SECURE：本地 http 不能开，线上 https 必须开，所以交给请求协议判断
"""

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

# 数据目录：SQLite 文件和自动生成的密钥都放这里。
# 用绝对路径而不是 "./todo.db"，避免启动时的工作目录不同导致连到另一个空库。
DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _load_or_create_secret() -> str:
    """按优先级取 JWT 密钥：环境变量 > 本地密钥文件 > 新建随机密钥。

    为什么不能像本地开发那样用固定默认值：token 是用这个密钥签名的，
    密钥一旦暴露（源码公开、仓库泄露），任何人都能签出任意 user_id 的合法 token，
    直接绕过登录。所以没有环境变量时，生成一个随机密钥并存盘复用，
    而不是退回一个写死的字符串。
    """
    env_secret = os.getenv("JWT_SECRET")
    if env_secret:
        return env_secret

    secret_file = DATA_DIR / ".jwt_secret"
    if secret_file.exists():
        saved = secret_file.read_text(encoding="utf-8").strip()
        if len(saved) >= 32:
            return saved

    generated = secrets.token_urlsafe(48)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    secret_file.write_text(generated, encoding="utf-8")
    try:
        secret_file.chmod(0o600)  # 仅属主可读；Windows 上无效果，忽略即可
    except OSError:
        pass
    return generated


@dataclass(frozen=True)
class Settings:
    # 数据库：默认 SQLite（随项目走，发布沙箱可写）；换 PostgreSQL 只改这个变量
    database_url: str = field(
        default_factory=lambda: os.getenv("DATABASE_URL", f"sqlite:///{(DATA_DIR / 'todo.db').as_posix()}")
    )

    # 会话令牌。密钥长度必须 ≥ 32 字节，否则 HS256 的强度会被削掉（PyJWT 会告警）
    jwt_secret: str = field(default_factory=_load_or_create_secret)
    jwt_algorithm: str = "HS256"
    token_ttl_minutes: int = field(default_factory=lambda: int(os.getenv("TOKEN_TTL_MINUTES", "10080")))
    cookie_name: str = "todo_session"

    # Cookie 的 Secure 属性三态：
    #   auto（默认）—— 按当前请求的协议决定，https 才加 Secure
    #   1 —— 强制加（已知线上一定走 https 时）
    #   0 —— 强制不加（本地 http 调试）
    cookie_secure_mode: str = field(
        default_factory=lambda: os.getenv("COOKIE_SECURE", "auto").strip().lower()
    )

    # 账号与密码策略
    username_min_length: int = 3
    username_max_length: int = 20
    password_min_length: int = 6
    password_max_length: int = 64


settings = Settings()
