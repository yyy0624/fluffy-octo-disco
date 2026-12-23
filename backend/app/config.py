"""集中配置：单一事实来源，所有模块从这里读取，禁止散落硬编码。

支持两种来源：环境变量优先，其次 backend/.env 文件。
本机无 MySQL 时，将 DATABASE_URL 设为 sqlite 即可降级冒烟测试。
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ 目录（本文件的上级的上级）
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # 应用
    app_name: str = "植物识别图鉴系统"
    app_env: str = "local"
    app_debug: bool = True
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    public_base_url: str = "http://127.0.0.1:8000"

    # 数据库
    database_url: str = (
        "mysql+pymysql://plant:change-me@127.0.0.1:3306/plant_atlas?charset=utf8mb4"
    )

    # 鉴权
    secret_key: str = "dev-only-change-me"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440

    # 管理员
    admin_username: str = "admin"
    admin_password: str = "change-me"

    # 图片上传
    upload_dir: str = "uploads"
    max_upload_mb: int = 8
    allowed_image_exts: str = "png,jpg,jpeg,webp"

    # AI 识别
    recognizer: str = "mock"  # mock | dashscope
    dashscope_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    dashscope_api_key: str = ""
    # 视觉模型名：2026-12 实测 sk-ws- 工作空间 Key 可用 qwen3-vl-plus；
    # 旧名 qwen-vl-max 已下线（调用返回 404），勿再使用。
    dashscope_model: str = "qwen3-vl-plus"
    # 新收录物种的基本信息生成模型（文本模型，与视觉识别解耦）
    plant_info_model: str = "qwen-plus"
    # 低于该置信度视为不可靠，触发风险提示 + 手动校正。
    # 实测 qwen3-vl-plus 对常见物种给 0.6 左右，0.55 既能自动放行正确识别，
    # 又保留对真正低置信度结果的拦截，符合"宁可提示不可误判"的安全原则。
    confidence_threshold: float = 0.55

    # 日志
    log_level: str = "INFO"
    log_dir: str = "logs"

    @property
    def upload_abs_dir(self) -> Path:
        p = Path(self.upload_dir)
        return p if p.is_absolute() else PROJECT_DIR / p

    @property
    def log_abs_dir(self) -> Path:
        p = Path(self.log_dir)
        return p if p.is_absolute() else PROJECT_DIR / p

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    def upload_url(self, rel_path: str) -> str:
        """上传图片的同源相对地址。

        统一返回 /uploads/...，不拼 public_base_url：HTTPS 站点用 HTTP 绝对地址
        会被浏览器当作混合内容拦截，导致识别记录里的实拍图显示不出来。
        """
        return "/uploads/" + str(rel_path or "").lstrip("/")


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
