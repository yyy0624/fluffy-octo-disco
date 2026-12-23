"""FastAPI 应用入口：装配路由、静态资源、访问日志中间件、安全响应头、启动初始化。"""
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import security
from .config import PROJECT_DIR, settings
from .database import SessionLocal, engine
from .deps import write_audit
from .logging_conf import audit, setup_logging
from .models import Base, User
from .routers import admin, auth, identify, notes, plants

setup_logging()
logger = logging.getLogger("access")

# 固定安全提示（全局，供前端与接口引用）
SAFETY_WARNING = (
    "不能仅凭本系统识别结果直接采食野生植物，野外食用存在中毒风险，"
    "需要专业人员现场确认。"
)


def _bootstrap() -> None:
    """启动初始化：建表（SQLite 场景）+ 创建初始管理员。

    生产 MySQL 表结构以 sql/schema.sql 为准；此处 create_all 对已存在表无副作用。
    """
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.username == settings.admin_username).first()
        if not admin:
            db.add(User(
                username=settings.admin_username,
                password_hash=security.hash_password(settings.admin_password),
                role="admin",
                is_active=True,
            ))
            db.commit()
            audit("bootstrap", "初始管理员已创建")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _bootstrap()
    yield


app = FastAPI(
    title=settings.app_name,
    description="野外食药学习版植物识别图鉴系统（含固定野外采食安全提示）",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS：本地开发放行；生产由 nginx 同源反代，可收紧 allow_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.app_env == "local" else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def access_log_and_security(request: Request, call_next):
    """访问日志 + 基础安全响应头。"""
    start = time.time()
    try:
        response = await call_next(request)
    except Exception as exc:  # 错误日志留痕，不泄露内部细节到响应
        logging.getLogger("audit").exception("未处理异常: %s", exc)
        response = JSONResponse(status_code=500, content={"detail": "服务器内部错误"})
    duration_ms = (time.time() - start) * 1000
    client_ip = request.client.host if request.client else "-"
    logger.info(
        '%s "%s %s" %s %.1fms ip=%s',
        client_ip, request.method, request.url.path,
        response.status_code, duration_ms, client_ip,
    )
    # 安全响应头
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if settings.public_base_url.startswith("https"):
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


# ---------- API 路由 ----------
app.include_router(auth.router)
app.include_router(identify.router)
app.include_router(plants.router)
app.include_router(notes.router)
app.include_router(admin.router)


@app.get("/api/health", tags=["系统"], summary="健康检查")
def health():
    return {"status": "ok", "app": settings.app_name, "recognizer": settings.recognizer}


@app.get("/api/safety-notice", tags=["系统"], summary="固定野外采食安全提示")
def safety_notice():
    return {"message": SAFETY_WARNING}


# ---------- 上传图片静态服务 ----------
uploads_dir = settings.upload_abs_dir
uploads_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(uploads_dir)), name="uploads")


# ---------- 前端静态托管（零构建原生 HTML/JS） ----------
FRONTEND_DIR = PROJECT_DIR / "frontend"


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(str(FRONTEND_DIR / "index.html"))


app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")
