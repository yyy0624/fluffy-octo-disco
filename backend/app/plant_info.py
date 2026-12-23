"""植物基本信息自动生成（课堂演示：新收录物种自动补全图鉴详情）。

用百炼文本模型 qwen-plus 按物种中文名生成结构化科普信息，回填到 Plant 记录。
设计原则：
- 仅在新建档物种"详情为空"时调用，已有信息的物种不重复生成（省成本、幂等）
- 调用失败 / 解析失败一律降级返回 False，绝不影响识别收录主流程
- Key 由环境变量注入（settings.dashscope_api_key），不入库不入 Git
- 模型名独立配置，与视觉识别模型解耦
"""
from __future__ import annotations

import json
import re

from sqlalchemy.orm import Session

from .config import settings
from .models import Plant

# 生成模型：文本模型，比视觉模型快且便宜；可用环境变量 PLANT_INFO_MODEL 覆盖
INFO_MODEL = "qwen-plus"

SYSTEM_PROMPT = """你是植物学专家。根据物种中文名，输出该植物的科普与野外实用信息。只输出 JSON，不要任何额外文字。字段全部用中文字符串（is_toxic 用布尔值）：
{
 "family":"科名","genus":"属名",
 "morphology":"外形特征（茎叶花果，60字内）","habitat":"生长环境（40字内）","distribution":"野外分布（40字内）","flowering_fruit":"花期果期",
 "medicinal_efficacy":"传统药用功效，没有则写暂无明确药用记载","active_compounds":"主要活性成分","medicinal_parts":"药用部位","usage_reference":"用法参考","contraindications":"禁忌","toxicity_risk":"毒性与误食风险",
 "edible_parts":"可食用部位","nutrition":"主要营养成分","flavor":"风味特点","eating_methods":"常见食用方式",
 "is_edible":"yes/no/caution/unknown 四选一","preprocess":"食用前处理","confused_species":"易混淆相似种","warning":"安全警示",
 "is_toxic":true或false
}
不确定的字段写"暂无可靠资料"，不要编造。is_edible 严格四选一。"""

# 字符串字段 → Plant 属性名（一一对应，避免散落硬编码）
TEXT_FIELDS = (
    "family", "genus", "morphology", "habitat", "distribution", "flowering_fruit",
    "medicinal_efficacy", "active_compounds", "medicinal_parts", "usage_reference",
    "contraindications", "toxicity_risk", "edible_parts", "nutrition", "flavor",
    "eating_methods", "is_edible", "preprocess", "confused_species", "warning",
)


def _parse_json(text: str) -> dict:
    """从模型输出稳健提取 JSON（容忍 ```json 包裹）。"""
    m = re.search(r"\{[\s\S]*\}", text or "")
    if not m:
        return {}
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else {}
    except (json.JSONDecodeError, ValueError):
        return {}


def _needs_info(plant: Plant) -> bool:
    """判断是否缺详情：核心科普字段为空即视为待补全。"""
    return not (plant.morphology or plant.habitat or plant.medicinal_efficacy)


def enrich_plant_info(db: Session, plant: Plant, timeout: int = 40) -> bool:
    """按物种中文名生成并回填基本信息。返回 True 表示成功写入。

    任何异常都降级返回 False，由调用方忽略——识别收录不受影响。
    """
    if not plant or not plant.chinese_name or not _needs_info(plant):
        return False
    if not settings.dashscope_api_key:
        return False  # 无 Key（mock / 本地）时跳过，不阻塞演示

    try:
        from openai import OpenAI

        client = OpenAI(
            api_key=settings.dashscope_api_key,
            base_url=settings.dashscope_base_url,
            timeout=timeout,
            max_retries=0,
        )
        model = getattr(settings, "plant_info_model", "") or INFO_MODEL
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"物种中文名：{plant.chinese_name}"},
            ],
            temperature=0.0,
            max_tokens=1000,
        )
        data = _parse_json(resp.choices[0].message.content or "")
        if not data:
            return False

        for field in TEXT_FIELDS:
            value = data.get(field)
            if value is None:
                continue
            value = str(value).strip()
            if not value:
                continue
            # is_edible 必须是允许枚举，防止模型输出自由文本破坏校验
            if field == "is_edible" and value not in {"yes", "no", "caution", "unknown"}:
                value = "unknown"
            setattr(plant, field, value)

        # 毒性：接受布尔 / 字符串，宽松解析
        toxic = data.get("is_toxic")
        if isinstance(toxic, bool):
            plant.is_toxic = toxic
        elif isinstance(toxic, str):
            plant.is_toxic = toxic.strip().lower() in {"true", "yes", "1", "是"}

        # 自动生成的物种补一条明确标注，避免把 AI 生成内容当权威资料
        gen_note = "（本条为AI自动生成的基本信息，仅供课堂演示参考，未经专家核实）"
        if plant.warning and gen_note not in plant.warning:
            plant.warning = plant.warning + gen_note
        elif not plant.warning:
            plant.warning = gen_note.lstrip("（").rstrip("）")

        # 只 flush，由调用方（识别路由）统一 commit，保证建档+补全+记录原子性
        db.flush()
        return True
    except Exception:
        # 降级：生成失败不影响已建档物种的收录，详情留待管理员后台补全。
        # 不 rollback——调用方会在主流程里正常 commit 已建档的物种。
        return False
