"""公共依赖：当前用户、管理员校验、审计写入。"""
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from .database import get_db
from .models import OperationLog, User
from .security import decode_access_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def get_current_user(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> User:
    """从 Bearer Token 解析当前用户；失败返回 401。"""
    username = decode_access_token(token)
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录凭证无效或已过期",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = db.query(User).filter(User.username == username).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在或已禁用")
    return user


def require_admin(current: User = Depends(get_current_user)) -> User:
    if current.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员权限")
    return current


def write_audit(
    db: Session,
    action: str,
    detail: str,
    user_id: int | None = None,
    request: Request | None = None,
) -> None:
    """写应用关键操作审计日志（参数化绑定，内容不含密码/密钥）。"""
    ip = request.client.host if request and request.client else ""
    row = OperationLog(user_id=user_id, action=action, detail=detail, ip=ip)
    db.add(row)
    # 不在此处 commit，交由调用方在业务事务中统一提交
