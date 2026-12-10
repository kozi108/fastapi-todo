"""登录相关路由：注册、登录、登出、取当前用户。"""

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import get_current_user
from ..models import User
from ..schemas import LoginIn, RegisterIn, UserOut
from ..security import create_session_token
from ..services import authenticate, register_user

router = APIRouter(prefix="/auth", tags=["auth"])


def _is_https(request: Request) -> bool:
    """判断这次请求是不是走的 HTTPS。

    反向代理（发布平台、Nginx、Cloudflare）终结 TLS 后再转发给 uvicorn，
    此时 uvicorn 看到的 scheme 仍是 http，真实协议在 X-Forwarded-Proto 里。
    所以先看这个头，再看 request.url.scheme。
    """
    forwarded = request.headers.get("x-forwarded-proto")
    if forwarded:
        return forwarded.split(",")[0].strip().lower() == "https"
    return request.url.scheme == "https"


def _cookie_secure(request: Request) -> bool:
    """决定 Cookie 是否带 Secure 属性。

    带 Secure 的 Cookie 浏览器只在 https 下回传，本地 http 调试会直接登录不上；
    反过来线上 https 不带 Secure，Cookie 可能在明文请求里被带走。
    所以默认 auto，按协议自适应，两种环境都不用改代码。
    """
    mode = settings.cookie_secure_mode
    if mode in {"1", "true", "yes", "on"}:
        return True
    if mode in {"0", "false", "no", "off"}:
        return False
    return _is_https(request)


def _set_session_cookie(request: Request, response: Response, user: User) -> None:
    response.set_cookie(
        key=settings.cookie_name,
        value=create_session_token(user.id),
        max_age=settings.token_ttl_minutes * 60,
        httponly=True,                  # JS 读不到，降低 XSS 窃取风险
        samesite="lax",                 # 跨站请求不带这个 Cookie，降低 CSRF 风险
        secure=_cookie_secure(request), # 见上面 _cookie_secure 的说明
        path="/",
    )


@router.post("/register", response_model=UserOut, status_code=201)
def register(
    payload: RegisterIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> User:
    """注册并直接登录（注册完不用再输一遍密码）。"""
    user = register_user(db, payload.username, payload.password)
    _set_session_cookie(request, response, user)
    return user


@router.post("/login", response_model=UserOut)
def login(
    payload: LoginIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> User:
    user = authenticate(db, payload.username, payload.password)
    _set_session_cookie(request, response, user)
    return user


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    # 删除时也要对齐 secure/path/httponly 的属性，否则部分浏览器不认这条删除指令
    response.delete_cookie(
        settings.cookie_name,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(request),
    )
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    """前端启动时用它判断有没有登录态。未登录返回 401。"""
    return user
