"""ORM 模型：与 sql/schema.sql 一一对应。

所有字段类型兼顾 MySQL / SQLite；枚举用 String 存储以保证跨库兼容。
"""
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="user")  # user | admin
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Plant(Base):
    __tablename__ = "plants"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    chinese_name: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    latin_name: Mapped[str | None] = mapped_column(String(191), nullable=True)
    family: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    genus: Mapped[str | None] = mapped_column(String(128), nullable=True)

    morphology: Mapped[str | None] = mapped_column(Text, nullable=True)
    habitat: Mapped[str | None] = mapped_column(Text, nullable=True)
    distribution: Mapped[str | None] = mapped_column(Text, nullable=True)
    flowering_fruit: Mapped[str | None] = mapped_column(String(255), nullable=True)

    medicinal_efficacy: Mapped[str | None] = mapped_column(Text, nullable=True)
    active_compounds: Mapped[str | None] = mapped_column(Text, nullable=True)
    medicinal_parts: Mapped[str | None] = mapped_column(String(255), nullable=True)
    usage_reference: Mapped[str | None] = mapped_column(Text, nullable=True)
    contraindications: Mapped[str | None] = mapped_column(Text, nullable=True)
    toxicity_risk: Mapped[str | None] = mapped_column(Text, nullable=True)

    edible_parts: Mapped[str | None] = mapped_column(String(255), nullable=True)
    nutrition: Mapped[str | None] = mapped_column(Text, nullable=True)
    flavor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    eating_methods: Mapped[str | None] = mapped_column(Text, nullable=True)

    is_edible: Mapped[str] = mapped_column(String(16), default="unknown", index=True)
    is_toxic: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    preprocess: Mapped[str | None] = mapped_column(Text, nullable=True)
    confused_species: Mapped[str | None] = mapped_column(Text, nullable=True)
    warning: Mapped[str | None] = mapped_column(Text, nullable=True)

    cover_image: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # 多角度图集：JSON 数组字符串，元素为相对路径（/static/ 下或 /uploads/ 下）
    gallery_images: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(String(16), default="published")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class UserCollection(Base):
    """用户图鉴解锁：user_id + plant_id 唯一，保证首次解锁、去重。"""

    __tablename__ = "user_collection"
    __table_args__ = (
        UniqueConstraint("user_id", "plant_id", name="uq_collection_user_plant"),
        Index("idx_collection_user_time", "user_id", "first_seen_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id", ondelete="RESTRICT"))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class RecognitionRecord(Base):
    __tablename__ = "recognition_record"
    __table_args__ = (Index("idx_rec_user_time", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    plant_id: Mapped[int | None] = mapped_column(
        ForeignKey("plants.id", ondelete="SET NULL"), nullable=True
    )
    image_path: Mapped[str] = mapped_column(String(512))
    raw_species: Mapped[str | None] = mapped_column(String(128), nullable=True)
    raw_confidence: Mapped[float | None] = mapped_column(Numeric(5, 4), nullable=True)
    final_species: Mapped[str | None] = mapped_column(String(128), nullable=True)
    was_corrected: Mapped[bool] = mapped_column(Boolean, default=False)
    low_confidence: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="success")  # success/uncertain/failed
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DiscoveryNote(Base):
    __tablename__ = "discovery_note"
    __table_args__ = (Index("idx_note_user_plant", "user_id", "plant_id"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("recognition_record.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    plant_id: Mapped[int] = mapped_column(ForeignKey("plants.id", ondelete="CASCADE"))
    location_granted: Mapped[bool] = mapped_column(Boolean, default=False)
    latitude: Mapped[float | None] = mapped_column(Numeric(10, 7), nullable=True)
    longitude: Mapped[float | None] = mapped_column(Numeric(10, 7), nullable=True)
    place_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class OperationLog(Base):
    __tablename__ = "operation_log"
    __table_args__ = (Index("idx_oplog_time", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(nullable=True)
    action: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
