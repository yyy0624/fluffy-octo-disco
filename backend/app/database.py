"""数据库会话与 ORM 基类。

- 生产：由 DATABASE_URL 指向 MySQL（PyMySQL 驱动，SQLAlchemy 参数化绑定）
- 本机冒烟测试：指向 SQLite，建表用 create_all
"""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

connect_args = {"check_same_thread": False} if settings.is_sqlite else {}
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    connect_args=connect_args,
    echo=False,
)

# SQLite 下启用外键约束（默认关闭），保证与 MySQL 行为一致
if settings.is_sqlite:

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI 依赖注入：每个请求一个会话，结束后归还连接。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
