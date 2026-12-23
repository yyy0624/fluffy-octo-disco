"""鉴权路由：注册、登录、当前用户信息。"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import security
from ..config import settings
from ..database import get_db
from ..deps import get_current_user, write_audit
from ..logging_conf import audit
from ..models import User
from ..schemas import TokenOut, UserLoginIn, UserOut, UserRegisterIn

router = APIRouter(prefix="/api/auth", tags=["鉴权"])


@router.post("/register", response_model=UserOut, status_code=201, summary="用户注册")
def register(payload: UserRegisterIn, request: Request, db: Session = Depends(get_db)):
    # 用户名唯一性校验（参数化查询）
    exists = db.query(User).filter(User.username == payload.username).first()
    if exists:
        raise HTTPException(status_code=400, detail="用户名已存在")
    if payload.email:
        email_exists = db.query(User).filter(User.email == payload.email).first()
        if email_exists:
            raise HTTPException(status_code=400, detail="邮箱已被使用")

    user = User(
        username=payload.username,
        email=payload.email,
        password_hash=security.hash_password(payload.password),  # 加盐哈希
        role="user",
        is_active=True,
    )
    db.add(user)
    write_audit(db, "register", f"用户 {payload.username} 注册", request=request)
    db.commit()
    db.refresh(user)
    audit("register", f"user={user.id}", user_id=user.id)
    return user


@router.post("/login", response_model=TokenOut, summary="登录获取 JWT")
def login(payload: UserLoginIn, request: Request, db: Session = Depends(get_db)):
    user = db.query(User).filter(
        or_(User.username == payload.username, User.email == payload.username)
    ).first()
    if not user or not security.verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误"
        )
    if not user.is_active:
        raise HTTPException(status_code=403, detail="账号已被禁用")

    token = security.create_access_token(subject=user.username)
    write_audit(db, "login", f"用户 {user.username} 登录", user_id=user.id, request=request)
    db.commit()
    audit("login", f"user={user.id}", user_id=user.id)
    return TokenOut(
        access_token=token, token_type="bearer", role=user.role, username=user.username
    )


@router.get("/me", response_model=UserOut, summary="当前用户信息")
def me(current: User = Depends(get_current_user)):
    return current
