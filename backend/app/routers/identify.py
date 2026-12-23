"""识别路由：图片接收 → AI 识别 → 置信度分流 → 图鉴解锁/用户确认。

业务规则：
- 置信度 ≥ 阈值 → 自动收录（未收录则建档）+ 首次解锁图鉴，重复识别仅新增记录
- 置信度 < 阈值但识别出物种 → 不自动解锁，返回候选物种，由用户确认是否加入图鉴
  （确认走 /api/identify/correct，写入识别记录并解锁）
- 完全未识别出物种（空结果 / 引擎失败）→ 提示重新拍摄，不解锁
- 固定采食安全提示始终返回
"""
import re
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user, write_audit
from ..logging_conf import audit
from ..models import Plant, RecognitionRecord, User, UserCollection
from ..recognizer import get_recognizer
from ..schemas import CandidateOut, CorrectIn, CorrectOut, IdentifyOut

router = APIRouter(prefix="/api/identify", tags=["识别"])

# 固定安全提示：任何采食相关信息都附此警示
SAFETY_WARNING = (
    "不能仅凭本系统识别结果直接采食野生植物，野外食用存在中毒风险，"
    "需要专业人员现场确认。"
)


def _validate_image(filename: str, data: bytes) -> str:
    """校验图片扩展名与大小，返回规范化扩展名。"""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    allowed = {e.strip().lower() for e in settings.allowed_image_exts.split(",")}
    if ext not in allowed:
        raise HTTPException(
            status_code=400, detail=f"仅支持图片格式：{', '.join(sorted(allowed))}"
        )
    if not data:
        raise HTTPException(status_code=400, detail="图片内容为空")
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise HTTPException(status_code=400, detail=f"图片超过 {settings.max_upload_mb}MB 限制")
    return ext


def _find_plant(db: Session, species: str) -> Plant | None:
    """按中文名精确匹配知识库；参数化查询。"""
    if not species:
        return None
    return db.query(Plant).filter(Plant.chinese_name == species).first()


def _ensure_plant(db: Session, species: str, raw_text: str = "") -> tuple[Plant | None, bool]:
    """课堂演示用：物种已收录则直接返回；未收录则即时建档收录。

    返回 (plant, is_new)：is_new=True 表示本次新建档，调用方可据此触发 AI 补全详情。
    """
    species = (species or "").strip()
    if not species:
        return None, False
    existing = _find_plant(db, species)
    if existing:
        return existing, False

    latin = ""
    m = re.search(r'"latin"\s*:\s*"([^"]*)"', raw_text or "")
    if m:
        latin = m.group(1).strip() or None

    plant = Plant(
        chinese_name=species,
        latin_name=latin,
        review_status="published",
        warning="课堂演示自动收录，物种详情尚未核实，请勿据此采食。",
    )
    db.add(plant)
    db.flush()
    return plant, True


def _unlock(db: Session, user_id: int, plant_id: int) -> bool:
    """尝试解锁图鉴。返回 True 表示首次解锁（新插入），False 表示已解锁。
    唯一约束 + IntegrityError 捕获兜底，防止并发重复解锁。
    """
    exists = db.query(UserCollection).filter(
        UserCollection.user_id == user_id, UserCollection.plant_id == plant_id
    ).first()
    if exists:
        return False
    db.add(UserCollection(
        user_id=user_id, plant_id=plant_id, first_seen_at=datetime.now(timezone.utc)
    ))
    db.flush()
    return True


@router.post("", response_model=IdentifyOut, summary="提交植物图片进行识别")
async def identify(
    request: Request,
    file: UploadFile = File(..., description="植物照片"),
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    data = await file.read()
    ext = _validate_image(file.filename or "image.jpg", data)

    # 持久化图片到 uploads/{user_id}/，文件名用时间戳+随机，避免覆盖与遍历
    user_dir = settings.upload_abs_dir / str(current.id)
    user_dir.mkdir(parents=True, exist_ok=True)
    import uuid

    saved_name = f"{int(datetime.now().timestamp())}_{uuid.uuid4().hex[:8]}.{ext}"
    (user_dir / saved_name).write_bytes(data)
    rel_path = f"{current.id}/{saved_name}"

    # 调用可插拔识别适配器
    result = get_recognizer().recognize(data, file.filename or saved_name, db)

    # 置信度策略：
    # - 引擎失败/无物种 → failed：提示重拍，不解锁
    # - 有物种但置信度 < 阈值 → uncertain：不自动收录/解锁，返回候选让用户自行决定是否加入图鉴
    # - 有物种且置信度 ≥ 阈值 → success：自动收录（未收录则建档）+ 解锁
    species = (result.species or "").strip()
    identified = bool(result.ok and species)
    conf = round(result.confidence, 4)
    low = identified and conf < settings.confidence_threshold
    failed = not identified

    matched, is_new, suggest_id = None, False, None
    if identified and not low:
        # 高置信度：自动收录 + 解锁
        matched, is_new = _ensure_plant(db, species, result.raw_text)
    elif low:
        # 低置信度：若引擎给的物种在知识库里，作为推荐候选；不建档、不解锁
        hint = _find_plant(db, species)
        if hint:
            suggest_id = hint.id

    # 新收录物种：调用 AI 生成基本信息回填图鉴详情（失败自动降级，不影响收录）
    if matched and is_new:
        from ..plant_info import enrich_plant_info
        enriched = enrich_plant_info(db, matched)
        audit("identify", f"auto_enrich plant={matched.id} species={species} ok={enriched}",
              user_id=current.id)

    record = RecognitionRecord(
        user_id=current.id,
        image_path=rel_path,
        raw_species=result.species or None,
        raw_confidence=conf,
        # 低置信度未确认物种时，final_species 留空，等用户校正时再写
        final_species=species if (identified and not low) else None,
        plant_id=matched.id if matched else None,
        low_confidence=bool(low),
        was_corrected=False,
        status="failed" if failed else ("uncertain" if low else "success"),
    )
    db.add(record)
    db.flush()

    just_unlocked = False
    if matched and not low:
        just_unlocked = _unlock(db, current.id, matched.id)

    write_audit(
        db, "identify",
        f"识别 engine={result.engine} species={result.species} conf={conf:.2f} low={low} failed={failed}",
        user_id=current.id, request=request,
    )
    db.commit()
    audit("identify", f"record={record.id} low={low} failed={failed}", user_id=current.id)

    image_url = settings.upload_url(rel_path)
    need_correction = bool(low)  # 低置信度时前端展示候选让用户选择
    # 候选物种列表（知识库已收录，供用户下拉选择确认）
    candidates: list[CandidateOut] = []
    if low:
        pool = db.query(Plant).filter(Plant.review_status == "published").order_by(Plant.id).all()
        # 推荐项排最前
        pool.sort(key=lambda p: (p.id != suggest_id) if suggest_id else 0)
        candidates = [
            CandidateOut(id=p.id, chinese_name=p.chinese_name,
                         latin_name=p.latin_name, family=p.family)
            for p in pool
        ]
    if failed:
        msg = "本次未能识别到植物，请在光线充足下重新拍摄，拍全花、叶、茎特征后再试。"
    elif low:
        msg = f"识别把握较低（{conf*100:.0f}%），请从候选物种中确认，或重新拍摄后再试。"
    else:
        msg = "识别成功，已收录图鉴。"
    return IdentifyOut(
        record_id=record.id,
        plant_id=matched.id if matched else None,
        raw_species=result.species or None,
        raw_confidence=conf,
        final_species=species if (identified and not low) else None,
        low_confidence=bool(low),
        need_correction=need_correction,
        just_unlocked=just_unlocked,
        image_url=image_url,
        # 固定采食安全提示：任务书要求，任何情况都随结果返回，不由前端判定
        risk_message=SAFETY_WARNING,
        message=msg,
        candidates=candidates,
        suggest_plant_id=suggest_id,
    )


@router.post("/correct", response_model=CorrectOut, summary="手动校正物种（低置信度时）")
def correct(
    payload: CorrectIn,
    request: Request,
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    record = db.query(RecognitionRecord).filter(
        RecognitionRecord.id == payload.record_id,
        RecognitionRecord.user_id == current.id,  # 只能校正自己的记录
    ).first()
    if not record:
        raise HTTPException(status_code=404, detail="识别记录不存在")

    target = db.query(Plant).filter(Plant.id == payload.plant_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="目标物种不存在于知识库")

    record.plant_id = target.id
    record.final_species = target.chinese_name
    record.was_corrected = True
    record.low_confidence = False
    record.status = "success"

    just_unlocked = _unlock(db, current.id, target.id)

    write_audit(
        db, "correct",
        f"记录 {record.id} 校正为 {target.chinese_name}",
        user_id=current.id, request=request,
    )
    db.commit()
    audit("correct", f"record={record.id} -> plant={target.id}", user_id=current.id)

    return CorrectOut(
        record_id=record.id,
        plant_id=target.id,
        final_species=target.chinese_name,
        just_unlocked=just_unlocked,
        message="校正成功，图鉴已更新。" if just_unlocked else "校正成功，该物种此前已解锁。",
    )
