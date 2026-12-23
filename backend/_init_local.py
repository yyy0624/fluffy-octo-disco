"""本地初始化：SQLite 建表 + 灌种子数据 + 建演示用户。可重复执行（幂等）。"""
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent
os.environ["DATABASE_URL"] = "sqlite:///" + str(BACKEND / "local_dev.db")
os.environ["RECOGNIZER"] = "mock"
os.environ["SECRET_KEY"] = "local-dev-secret-key"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "admin123"
sys.path.insert(0, str(BACKEND))

from app.database import Base, engine, SessionLocal
from app.models import User
from app.security import hash_password

Base.metadata.create_all(bind=engine)

# 灌种子数据：读 seed.sql，去掉 USE 行
seed = (BACKEND / "sql" / "seed.sql").read_text(encoding="utf-8")
seed_sql = "\n".join(line for line in seed.splitlines()
                     if not line.strip().upper().startswith("USE "))
with engine.begin() as conn:
    from sqlalchemy import text
    # 幂等：仅在 plants 空时灌入
    count = conn.execute(text("SELECT COUNT(*) FROM plants")).scalar()
    if count == 0:
        for stmt in [s for s in seed_sql.split(";") if s.strip()]:
            conn.execute(text(stmt))
        print("种子数据已灌入")
    else:
        print(f"plants 已有 {count} 条，跳过灌入")

db = SessionLocal()
try:
    if not db.query(User).filter(User.username == "demo").first():
        db.add(User(username="demo", password_hash=hash_password("demo123"),
                    role="user", is_active=True))
        db.commit()
        print("演示用户 demo/demo123 已创建")
    else:
        print("演示用户已存在")
    from app.models import Plant
    print("植物总数:", db.query(Plant).count())
finally:
    db.close()
print("INIT_DONE")
