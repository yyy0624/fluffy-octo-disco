"""发现记录路由：用户笔记编辑、位置授权采集（可拒绝，不影响识别/解锁）。"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, write_audit
from ..logging_conf import audit
from ..models import DiscoveryNote, RecognitionRecord, User
from ..schemas import DiscoveryNoteIn, DiscoveryNoteOut

router = APIRouter(prefix="/api/discoveries", tags=["发现记录"])

# 与识别接口共用的固定安全提示
SAFETY_WARNING = (
    "不能仅凭本系统识别结果直接采食野生植物，野外食用存在中毒风险，"
    "需要专业人员现场确认。"
)


@router.post("", response_model=DiscoveryNoteOut, status_code=201, summary="新增发现记录（笔记+位置）")
def create_note(
    payload: DiscoveryNoteIn,
    request: Request,
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    record = db.query(RecognitionRecord).filter(
        RecognitionRecord.id == payload.record_id,
        RecognitionRecord.user_id == current.id,
    ).first()
    if not record:
        raise HTTPException(status_code=404, detail="识别记录不存在")
    if not record.plant_id:
        raise HTTPException(status_code=400, detail="该记录尚未确定物种，请先校正")

    # 未授权位置时，强制清空坐标（防止伪造/误传），体现授权机制
    lat = payload.latitude if payload.location_granted else None
    lon = payload.longitude if payload.location_granted else None
    place = payload.place_name if payload.location_granted else None

    note = DiscoveryNote(
        record_id=record.id,
        user_id=current.id,
        plant_id=record.plant_id,
        location_granted=bool(payload.location_granted),
        latitude=lat,
        longitude=lon,
        place_name=place,
        note=payload.note,
    )
    db.add(note)
    write_audit(
        db, "note_create",
        f"记录 {record.id} 新增发现笔记 location_granted={payload.location_granted}",
        user_id=current.id, request=request,
    )
    db.commit()
    db.refresh(note)
    audit("note_create", f"note={note.id}", user_id=current.id)

    out = DiscoveryNoteOut.model_validate(note)
    out.image_path = record.image_path
    return out


@router.put("/{note_id}", response_model=DiscoveryNoteOut, summary="编辑发现记录（笔记/位置）")
def update_note(
    note_id: int,
    payload: DiscoveryNoteIn,
    request: Request,
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    note = db.query(DiscoveryNote).filter(
        DiscoveryNote.id == note_id, DiscoveryNote.user_id == current.id
    ).first()
    if not note:
        raise HTTPException(status_code=404, detail="发现记录不存在")

    note.note = payload.note if payload.note is not None else note.note
    note.location_granted = bool(payload.location_granted)
    if payload.location_granted:
        note.latitude = payload.latitude
        note.longitude = payload.longitude
        note.place_name = payload.place_name
    else:
        note.latitude = None
        note.longitude = None
        note.place_name = None

    write_audit(db, "note_update", f"编辑发现记录 {note_id}", user_id=current.id, request=request)
    db.commit()
    db.refresh(note)

    record = db.query(RecognitionRecord).filter(RecognitionRecord.id == note.record_id).first()
    out = DiscoveryNoteOut.model_validate(note)
    out.image_path = record.image_path if record else None
    return out


@router.delete("/{note_id}", status_code=204, summary="删除发现记录")
def delete_note(
    note_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    note = db.query(DiscoveryNote).filter(
        DiscoveryNote.id == note_id, DiscoveryNote.user_id == current.id
    ).first()
    if not note:
        raise HTTPException(status_code=404, detail="发现记录不存在")
    write_audit(db, "note_delete", f"删除发现记录 {note_id}", user_id=current.id, request=request)
    db.delete(note)
    db.commit()
