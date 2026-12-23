"""API 请求/响应模型：定义前后端契约，含输入校验（防注入第一道闸）。"""
import json
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, Field, computed_field, field_validator


# ---------- 鉴权 ----------
class UserRegisterIn(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)
    email: Optional[EmailStr] = None


class UserLoginIn(BaseModel):
    username: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str


class UserOut(BaseModel):
    id: int
    username: str
    role: str
    model_config = {"from_attributes": True}


# ---------- 植物图鉴 ----------
class PlantBase(BaseModel):
    chinese_name: str
    latin_name: Optional[str] = None
    family: Optional[str] = None
    genus: Optional[str] = None
    morphology: Optional[str] = None
    habitat: Optional[str] = None
    distribution: Optional[str] = None
    flowering_fruit: Optional[str] = None
    medicinal_efficacy: Optional[str] = None
    active_compounds: Optional[str] = None
    medicinal_parts: Optional[str] = None
    usage_reference: Optional[str] = None
    contraindications: Optional[str] = None
    toxicity_risk: Optional[str] = None
    edible_parts: Optional[str] = None
    nutrition: Optional[str] = None
    flavor: Optional[str] = None
    eating_methods: Optional[str] = None
    is_edible: str = "unknown"
    is_toxic: bool = False
    preprocess: Optional[str] = None
    confused_species: Optional[str] = None
    warning: Optional[str] = None
    cover_image: Optional[str] = None
    gallery_images: Optional[str] = None
    review_status: str = "published"

    @field_validator("is_edible")
    @classmethod
    def _check_edible(cls, v: str) -> str:
        if v not in {"yes", "no", "caution", "unknown"}:
            raise ValueError("is_edible 必须是 yes/no/caution/unknown")
        return v

    @field_validator("review_status")
    @classmethod
    def _check_status(cls, v: str) -> str:
        if v not in {"draft", "published"}:
            raise ValueError("review_status 必须是 draft/published")
        return v


class PlantCreateIn(PlantBase):
    pass


class PlantUpdateIn(BaseModel):
    """管理员更新：全部可选，只更新传入字段。"""

    chinese_name: Optional[str] = None
    latin_name: Optional[str] = None
    family: Optional[str] = None
    genus: Optional[str] = None
    morphology: Optional[str] = None
    habitat: Optional[str] = None
    distribution: Optional[str] = None
    flowering_fruit: Optional[str] = None
    medicinal_efficacy: Optional[str] = None
    active_compounds: Optional[str] = None
    medicinal_parts: Optional[str] = None
    usage_reference: Optional[str] = None
    contraindications: Optional[str] = None
    toxicity_risk: Optional[str] = None
    edible_parts: Optional[str] = None
    nutrition: Optional[str] = None
    flavor: Optional[str] = None
    eating_methods: Optional[str] = None
    is_edible: Optional[str] = None
    is_toxic: Optional[bool] = None
    preprocess: Optional[str] = None
    confused_species: Optional[str] = None
    warning: Optional[str] = None
    cover_image: Optional[str] = None
    gallery_images: Optional[str] = None
    review_status: Optional[str] = None

    @field_validator("is_edible")
    @classmethod
    def _check_edible(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in {"yes", "no", "caution", "unknown"}:
            raise ValueError("is_edible 必须是 yes/no/caution/unknown")
        return v


class PlantOut(PlantBase):
    id: int
    model_config = {"from_attributes": True}

    @computed_field
    @property
    def gallery(self) -> list[str]:
        """多角度图集路径数组：由 gallery_images(JSON 字符串) 解析，非法值降级为空数组。"""
        raw = self.gallery_images
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
            return [str(x) for x in parsed] if isinstance(parsed, list) else []
        except (ValueError, TypeError):
            return []


# ---------- 图鉴集（列表项，含解锁信息） ----------
class CollectionItemOut(BaseModel):
    plant: PlantOut
    first_seen_at: datetime
    note_count: int = 0
    model_config = {"from_attributes": True}


# ---------- 识别 ----------
class CandidateOut(BaseModel):
    """低置信度时供用户选择的候选物种。"""
    id: int
    chinese_name: str
    latin_name: Optional[str] = None
    family: Optional[str] = None


class IdentifyOut(BaseModel):
    record_id: int
    plant_id: Optional[int]
    raw_species: Optional[str]
    raw_confidence: Optional[float]
    final_species: Optional[str]
    low_confidence: bool
    need_correction: bool
    just_unlocked: bool
    image_url: str
    risk_message: Optional[str] = None
    message: str
    # 低置信度时：候选物种列表（用户可自行确认是否加入图鉴）
    candidates: list[CandidateOut] = []
    suggest_plant_id: Optional[int] = None


class CorrectIn(BaseModel):
    record_id: int = Field(..., gt=0, description="要校正的识别记录 ID")
    plant_id: int = Field(..., gt=0, description="用户手动校正选择的物种 ID")


class CorrectOut(BaseModel):
    record_id: int
    plant_id: int
    final_species: str
    just_unlocked: bool
    message: str


# ---------- 发现记录 / 笔记 ----------
class DiscoveryNoteIn(BaseModel):
    record_id: int = Field(..., gt=0)
    location_granted: bool = False
    latitude: Optional[float] = Field(None, ge=-90, le=90)
    longitude: Optional[float] = Field(None, ge=-180, le=180)
    place_name: Optional[str] = None
    note: Optional[str] = Field(None, max_length=5000)


class DiscoveryNoteOut(BaseModel):
    id: int
    record_id: int
    plant_id: int
    location_granted: bool
    latitude: Optional[float]
    longitude: Optional[float]
    place_name: Optional[str]
    note: Optional[str]
    created_at: datetime
    updated_at: datetime
    image_path: Optional[str] = None
    model_config = {"from_attributes": True}


class RecordOut(BaseModel):
    id: int
    plant_id: Optional[int]
    raw_species: Optional[str] = None
    raw_confidence: Optional[float] = None
    final_species: Optional[str]
    image_path: str
    was_corrected: bool
    low_confidence: bool
    status: str
    created_at: datetime
    image_url: Optional[str] = None
    model_config = {"from_attributes": True}
