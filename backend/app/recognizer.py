"""植物识别适配器（可插拔）：统一接口，两种后端实现。

接口：recognize(image_bytes, filename) -> RecognitionResult
- MockRecognizer：不调用外部 API，基于文件名/知识库做确定性演示识别。
  用于无 Key 环境（本机/课程演示），保证识别→置信度→解锁全链路可跑。
- DashScopeRecognizer：调用阿里云百炼视觉大模型（OpenAI 兼容 chat completions），
  让模型返回 JSON {species, latin, confidence}。
  2026-12 实测：sk-ws- 工作空间 Key 走 dashscope.aliyuncs.com/compatible-mode/v1，
  模型 qwen3-vl-plus 可用（qwen-vl-max 已下线）。Key 由环境变量注入，不入库不入 Git。
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

from .config import settings
from .models import Plant


@dataclass
class RecognitionResult:
    species: Optional[str]        # 识别出的物种中文名
    confidence: float             # 置信度 0-1
    raw_text: str                 # 原始返回（便于审计）
    engine: str                   # mock | dashscope
    ok: bool                      # 是否成功解析出物种


class BaseRecognizer(ABC):
    @abstractmethod
    def recognize(self, image_bytes: bytes, filename: str, db: Session) -> RecognitionResult:
        ...


class MockRecognizer(BaseRecognizer):
    """确定性 mock：按图片内容哈希映射到知识库物种，结果稳定可复现。

    这样同一张图总是识别为同一物种，便于演示"重复识别不重复解锁"。
    若文件名含知识库中物种名，则优先匹配该文件名的物种（方便演示指定物种）。
    """

    def recognize(self, image_bytes: bytes, filename: str, db: Session) -> RecognitionResult:
        plants: list[Plant] = db.query(Plant).filter(
            Plant.review_status == "published"
        ).order_by(Plant.id).all()
        if not plants:
            return RecognitionResult(None, 0.0, "知识库为空", "mock", False)

        # 优先：文件名命中物种名
        stem = re.sub(r"\.[^.]+$", "", filename or "")
        for p in plants:
            if p.chinese_name and p.chinese_name in stem:
                return RecognitionResult(
                    p.chinese_name, 0.93,
                    f"mock: 文件名命中 {p.chinese_name}", "mock", True,
                )

        # 其次：内容哈希决定，稳定复现
        digest = hashlib.sha256(image_bytes).hexdigest()
        idx = int(digest[:8], 16) % len(plants)
        chosen = plants[idx]
        # 让约 1/4 的样本落在低置信度区（低于默认阈值 0.55），便于演示用户自主确认
        conf = 0.45 if (int(digest[8:10], 16) % 4 == 0) else 0.91
        return RecognitionResult(
            chosen.chinese_name, conf,
            f"mock: 内容哈希映射到 {chosen.chinese_name}", "mock", True,
        )


class DashScopeRecognizer(BaseRecognizer):
    """阿里云百炼视觉大模型识别（OpenAI 兼容接口）。"""

    SYSTEM_PROMPT = (
        "你是植物识别专家。请识别图片中的植物，只输出 JSON，格式："
        '{"species":"中文名","latin":"拉丁学名或空字符串","confidence":0-1之间的小数}。'
        "confidence 表示你对物种判断的把握程度。若无法判断，species 输出空字符串，confidence 给低值。"
        "不要输出 JSON 之外的任何文字。"
    )

    def __init__(self) -> None:
        # 延迟导入，mock 模式无需 openai 依赖也能启动
        from openai import OpenAI

        if not settings.dashscope_api_key:
            raise RuntimeError("dashscope 模式需要配置 DASHSCOPE_API_KEY")
        self.client = OpenAI(
            api_key=settings.dashscope_api_key,
            base_url=settings.dashscope_base_url,
        )

    def recognize(self, image_bytes: bytes, filename: str, db: Session) -> RecognitionResult:
        ext = (filename or "img.jpg").rsplit(".", 1)[-1].lower() or "jpg"
        mime = {"jpg": "jpeg", "jpeg": "jpeg", "png": "png", "webp": "webp"}.get(ext, "jpeg")
        b64 = base64.b64encode(image_bytes).decode("ascii")
        try:
            resp = self.client.chat.completions.create(
                model=settings.dashscope_model,
                messages=[
                    {"role": "system", "content": self.SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "请识别这张植物照片。"},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/{mime};base64,{b64}"
                                },
                            },
                        ],
                    },
                ],
                temperature=0.0,
                max_tokens=256,
            )
            content = resp.choices[0].message.content or ""
            raw = content.strip()
            data = self._parse_json(raw)
            species = str(data.get("species") or "").strip()
            try:
                conf = float(data.get("confidence", 0.0))
            except (TypeError, ValueError):
                conf = 0.0
            conf = max(0.0, min(1.0, conf))
            return RecognitionResult(
                species or None, conf, raw, "dashscope", bool(species)
            )
        except Exception as exc:  # 外部调用失败 → 降级为失败，由路由层给出提示
            return RecognitionResult(
                None, 0.0, f"dashscope 调用失败: {type(exc).__name__}: {exc}",
                "dashscope", False,
            )

    @staticmethod
    def _parse_json(text: str) -> dict:
        """从模型输出中稳健提取 JSON（容忍 ```json 包裹）。"""
        m = re.search(r"\{[\s\S]*\}", text)
        if not m:
            return {}
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            return {}


def get_recognizer() -> BaseRecognizer:
    """工厂：根据配置返回适配器；dashscope 初始化失败时自动降级 mock。"""
    mode = settings.recognizer.lower()
    if mode == "dashscope":
        try:
            return DashScopeRecognizer()
        except Exception:
            # 降级：保证系统在没有可用 Key 时仍可运行
            return MockRecognizer()
    return MockRecognizer()
