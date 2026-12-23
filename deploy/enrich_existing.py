"""一次性脚本：给知识库中详情为空的物种调用 AI 补全基本信息。

部署后在服务器运行：
    set -a; source /etc/plant-atlas/.env; set +a
    /opt/plant-atlas/.venv/bin/python /opt/plant-atlas/deploy/enrich_existing.py

幂等：只处理 morphology/habitat/medicinal_efficacy 全空的物种，有信息的跳过。
"""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))

from app.database import SessionLocal  # noqa: E402
from app.models import Plant  # noqa: E402
from app.plant_info import enrich_plant_info  # noqa: E402


def main() -> None:
    db = SessionLocal()
    try:
        plants = db.query(Plant).filter(Plant.review_status == "published").order_by(Plant.id).all()
        targets = [p for p in plants if not (p.morphology or p.habitat or p.medicinal_efficacy)]
        print(f"待补全物种 {len(targets)} 个: {[p.chinese_name for p in targets]}")
        ok_count = 0
        for p in targets:
            ok = enrich_plant_info(db, p, timeout=40)
            if ok:
                # enrich 只 flush 不 commit（为识别主流程原子性），此处一次性脚本需显式提交
                db.commit()
            print(f"  [{p.id}] {p.chinese_name}: {'OK' if ok else 'SKIP/FAIL'}")
            ok_count += int(ok)
        print(f"完成: {ok_count}/{len(targets)} 补全成功")
    finally:
        db.close()


if __name__ == "__main__":
    main()
