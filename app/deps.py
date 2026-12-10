"""依赖注入：从 Cookie 里取出当前用户。

对照原生版：那边 auth.uid() 由数据库提供，前端不用管；
这里必须在每个需要身份的接口上显式声明 Depends(get_current_user)，
漏掉一个就等于把这个接口公开了 —— 这是自建后端最容易出的错。
"""

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import User
from .security import read_session_token

UNAUTHENTICATED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="登录状态已失效，请重新登录",
)


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(settings.cookie_name)
    if not token:
        raise UNAUTHENTICATED

    user_id = read_session_token(token)
    if user_id is None:
        raise UNAUTHENTICATED

    user = db.get(User, user_id)
    if user is None:
        # 令牌有效但用户已不存在（被删号），同样按未登录处理
        raise UNAUTHENTICATED
    return user
