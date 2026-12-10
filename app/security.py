"""密码哈希与会话令牌。

密码用 hashlib.scrypt（标准库，无需额外依赖）：
  - 每个用户独立随机盐，彩虹表无效
  - scrypt 是内存硬算法，比 sha256 抗 GPU 暴力破解
  - 参数和盐一起存进字符串，将来调强度也能兼容老数据

存储格式：scrypt$<n>$<r>$<p>$<salt_hex>$<hash_hex>
"""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import jwt

from .config import settings

# scrypt 参数：n 越大越慢越安全。2**14 约 30~60ms，是登录体验与安全性的平衡点。
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SALT_BYTES = 16


def utcnow() -> datetime:
    """统一用「无时区的 UTC」。

    SQLite 存的是不带时区的时间字符串，读回来也是 naive；
    如果这里返回 aware 时间，和库里读出来的值比较会抛 TypeError。
    换成 PostgreSQL 后可以改回 aware，注意全项目保持一致。
    """
    return datetime.now(UTC).replace(tzinfo=None)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.scrypt(
        password.encode(),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, n, r, p, salt_hex, hash_hex = stored.split("$")
    except ValueError:
        return False
    if algorithm != "scrypt":
        return False

    digest = hashlib.scrypt(
        password.encode(),
        salt=bytes.fromhex(salt_hex),
        n=int(n),
        r=int(r),
        p=int(p),
        dklen=len(bytes.fromhex(hash_hex)),
    )
    # 恒定时间比较：普通 == 会在第一个不同字节处返回，理论上可被计时推断
    return hmac.compare_digest(digest.hex(), hash_hex)


def dummy_verify() -> None:
    """账号不存在时也跑一次哈希，避免「响应快 = 账号不存在」被用来枚举用户。"""
    verify_password("dummy-password-for-timing", DUMMY_HASH)


def create_session_token(user_id: int) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "typ": "session",
        "iat": now,
        "exp": now + timedelta(minutes=settings.token_ttl_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def read_session_token(token: str) -> int | None:
    """解析会话令牌，任何异常（过期、签名错、类型不对）都返回 None。"""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None
    if payload.get("typ") != "session":
        return None
    sub = payload.get("sub")
    return int(sub) if sub is not None else None


# 启动时算一次，供 dummy_verify 使用，避免每次登录都现算一次哈希
DUMMY_HASH = hash_password("dummy-password-for-timing")
