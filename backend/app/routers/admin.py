"""管理员后台：植物知识库 CRUD，重点标注有毒/易误认，规避野外误食风险。"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_admin, write_audit
from ..logging_conf import audit
from ..models import Plant, User
from ..schemas import PlantCreateIn, PlantOut, PlantUpdateIn

router = APIRouter(prefix="/api/admin", tags=["管理员后台"])


@router.post("/plants", response_model=PlantOut, status_code=201, summary="新增植物")
def create_plant(
    payload: PlantCreateIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    if db.query(Plant).filter(Plant.chinese_name == payload.chinese_name).first():
        raise HTTPException(status_code=400, detail="该物种已存在")
    plant = Plant(**payload.model_dump())
    db.add(plant)
    write_audit(
        db, "admin_plant_create",
        f"新增物种 {payload.chinese_name} toxic={payload.is_toxic}",
        user_id=admin.id, request=request,
    )
    db.commit()
    db.refresh(plant)
    audit("admin_plant_create", f"plant={plant.id}", user_id=admin.id)
    return plant


@router.put("/plants/{plant_id}", response_model=PlantOut, summary="更新植物知识库")
def update_plant(
    plant_id: int,
    payload: PlantUpdateIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    plant = db.query(Plant).filter(Plant.id == plant_id).first()
    if not plant:
        raise HTTPException(status_code=404, detail="植物不存在")
    # 只更新显式传入的字段（exclude_unset），避免空值覆盖
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(plant, key, value)
    write_audit(
        db, "admin_plant_update",
        f"更新物种 {plant.chinese_name} 字段 {list(payload.model_fields_set)}",
        user_id=admin.id, request=request,
    )
    db.commit()
    db.refresh(plant)
    audit("admin_plant_update", f"plant={plant_id}", user_id=admin.id)
    return plant


@router.delete("/plants/{plant_id}", status_code=204, summary="删除植物")
def delete_plant(
    plant_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    plant = db.query(Plant).filter(Plant.id == plant_id).first()
    if not plant:
        raise HTTPException(status_code=404, detail="植物不存在")
    name = plant.chinese_name
    write_audit(db, "admin_plant_delete", f"删除物种 {name}", user_id=admin.id, request=request)
    db.delete(plant)
    db.commit()
    audit("admin_plant_delete", f"plant={plant_id} name={name}", user_id=admin.id)


@router.get("/stats", summary="知识库统计")
def stats(
    db: Session = Depends(get_db), admin: User = Depends(require_admin)
):
    total = db.query(Plant).count()
    toxic = db.query(Plant).filter(Plant.is_toxic == True).count()
    edible = db.query(Plant).filter(Plant.is_edible == "yes").count()
    draft = db.query(Plant).filter(Plant.review_status == "draft").count()
    return {"total": total, "toxic": toxic, "edible": edible, "draft": draft}
