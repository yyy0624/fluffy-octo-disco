"""图鉴路由：个人图鉴集（多条件筛选）、植物详情、识别记录、发现记录。"""
import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user, write_audit
from ..models import DiscoveryNote, Plant, RecognitionRecord, User, UserCollection
from ..schemas import CollectionItemOut, DiscoveryNoteOut, PlantOut, RecordOut

router = APIRouter(prefix="/api", tags=["图鉴"])


def _note_out(db: Session, note: DiscoveryNote) -> DiscoveryNoteOut:
    """把发现记录组装为响应（附带本次实拍照片路径）。"""
    rec = db.query(RecognitionRecord).filter(RecognitionRecord.id == note.record_id).first()
    out = DiscoveryNoteOut.model_validate(note)
    out.image_path = rec.image_path if rec else None
    return out


@router.get("/collection", response_model=list[CollectionItemOut], summary="个人图鉴集（多条件筛选）")
def list_collection(
    sort_by: str = Query("unlock_time", description="unlock_time|chinese_name"),
    family: str | None = Query(None, description="科筛选"),
    is_edible: str | None = Query(None, description="yes|no|caution|unknown"),
    is_toxic: bool | None = Query(None, description="是否有毒"),
    place: str | None = Query(None, description="采集地点模糊匹配"),
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    q = (
        db.query(UserCollection, Plant)
        .join(Plant, UserCollection.plant_id == Plant.id)
        .filter(UserCollection.user_id == current.id)
    )
    if family:
        q = q.filter(Plant.family == family)
    if is_edible:
        q = q.filter(Plant.is_edible == is_edible)
    if is_toxic is not None:
        q = q.filter(Plant.is_toxic == is_toxic)
    if place:
        # 仅把"有该地点发现记录"的物种纳入：用 EXISTS 子查询，参数化
        sub = db.query(DiscoveryNote.plant_id).filter(
            DiscoveryNote.user_id == current.id,
            DiscoveryNote.place_name.like(f"%{place}%"),
        )
        q = q.filter(UserCollection.plant_id.in_(sub))

    if sort_by == "chinese_name":
        q = q.order_by(Plant.chinese_name.asc())
    else:
        q = q.order_by(UserCollection.first_seen_at.desc())

    result: list[CollectionItemOut] = []
    for uc, plant in q.all():
        note_count = db.query(func.count(DiscoveryNote.id)).filter(
            DiscoveryNote.user_id == current.id,
            DiscoveryNote.plant_id == plant.id,
        ).scalar() or 0
        result.append(CollectionItemOut(
            plant=PlantOut.model_validate(plant),
            first_seen_at=uc.first_seen_at,
            note_count=note_count,
        ))
    return result


@router.get("/plants/{plant_id}", response_model=PlantOut, summary="植物详情（标准科普资料）")
def plant_detail(
    plant_id: int, db: Session = Depends(get_db), current: User = Depends(get_current_user)
):
    plant = db.query(Plant).filter(Plant.id == plant_id).first()
    if not plant:
        raise HTTPException(status_code=404, detail="植物不存在")
    return plant


@router.get("/plants", response_model=list[PlantOut], summary="知识库植物列表（供校正选择）")
def list_plants(
    keyword: str | None = Query(None, description="中文名/学名模糊"),
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    q = db.query(Plant).filter(Plant.review_status == "published")
    if keyword:
        q = q.filter(
            (Plant.chinese_name.like(f"%{keyword}%")) | (Plant.latin_name.like(f"%{keyword}%"))
        )
    return [PlantOut.model_validate(p) for p in q.order_by(Plant.id).all()]


@router.get("/records", response_model=list[RecordOut], summary="我的识别记录")
def list_records(
    db: Session = Depends(get_db), current: User = Depends(get_current_user)
):
    rows = (
        db.query(RecognitionRecord)
        .filter(RecognitionRecord.user_id == current.id)
        .order_by(RecognitionRecord.id.desc())
        .all()
    )
    out = []
    for r in rows:
        item = RecordOut.model_validate(r)
        # 同源相对地址：HTTPS 下拼 http 绝对地址会被浏览器作为混合内容拦截
        item.image_url = settings.upload_url(r.image_path)
        item.raw_confidence = float(r.raw_confidence) if r.raw_confidence is not None else None
        out.append(item)
    return out


def _remove_uploaded_image(rel_path: str) -> None:
    """删除记录对应图片；只接受 uploads 下的相对路径，防目录穿越。"""
    name = (rel_path or "").replace("\\", "/").lstrip("/")
    # 形如 1/1797385441_85fe17be.jpg，禁止 .. 与绝对路径
    if not re.fullmatch(r"\d+/[A-Za-z0-9_.-]+", name) or ".." in name:
        return
    target = settings.upload_abs_dir.joinpath(*name.split("/"))
    try:
        target.unlink(missing_ok=True)
    except OSError:
        pass  # 文件已不存在或无权限删除：不影响业务记录已删除的结果


@router.delete("/records/{record_id}", summary="删除我的识别记录")
def delete_record(
    record_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    """删除本人识别记录；关联发现笔记一并清除，图片文件同步移除。

    图鉴解锁不受影响（用户可在「我的图鉴」单独移除），避免误删历史收藏。
    """
    rec = db.query(RecognitionRecord).filter(
        RecognitionRecord.id == record_id,
        RecognitionRecord.user_id == current.id,
    ).first()
    if not rec:
        raise HTTPException(status_code=404, detail="识别记录不存在")

    image_path = rec.image_path
    # 显式删除关联笔记，兼容外键未开启的 SQLite 环境
    db.query(DiscoveryNote).filter(
        DiscoveryNote.record_id == rec.id, DiscoveryNote.user_id == current.id
    ).delete(synchronize_session=False)
    write_audit(
        db, "record_delete", f"删除识别记录 {record_id}",
        user_id=current.id, request=request,
    )
    db.delete(rec)
    db.commit()
    _remove_uploaded_image(image_path)
    return {"ok": True, "message": "识别记录已删除"}


@router.delete("/collection/{plant_id}", summary="从我的图鉴移除植物")
def delete_collection(
    plant_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    """只移除当前用户对该物种的解锁，不删除知识库物种（管理员才可删）。

    该用户在该物种下的发现笔记一并清除；识别记录保留，仍可在记录页查看/单独删除。
    """
    item = db.query(UserCollection).filter(
        UserCollection.user_id == current.id,
        UserCollection.plant_id == plant_id,
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="该植物不在你的图鉴中")

    db.query(DiscoveryNote).filter(
        DiscoveryNote.user_id == current.id, DiscoveryNote.plant_id == plant_id
    ).delete(synchronize_session=False)
    write_audit(
        db, "collection_delete", f"从图鉴移除植物 {plant_id}",
        user_id=current.id, request=request,
    )
    db.delete(item)
    db.commit()
    return {"ok": True, "message": "已从我的图鉴移除"}


@router.get("/discoveries", response_model=list[DiscoveryNoteOut], summary="我的发现记录（含笔记与位置）")
def list_discoveries(
    plant_id: int | None = Query(None),
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    q = db.query(DiscoveryNote).filter(DiscoveryNote.user_id == current.id)
    if plant_id:
        q = q.filter(DiscoveryNote.plant_id == plant_id)
    rows = q.order_by(DiscoveryNote.id.desc()).all()
    return [_note_out(db, n) for n in rows]
