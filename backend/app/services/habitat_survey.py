"""栖息地调查领域服务：L5链起点(栖息地→种群普查→数据分析)。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class HabitatSurveyService(BaseModuleService):
    MODULE = "habitat_survey"
    ENTITY = "调查数据"
    LIST_FIELDS = ["调查区域", "植被类型", "水源距离", "人为干扰", "食物丰富度", "调查人", "调查日期", "备注说明"]
    REQUIRED_FIELDS = ["调查区域", "植被类型", "水源距离"]
    STATUS_ORDER = ["待调查", "调查中", "已报告", "需复查"]
    ACTION_RULES = {"开始调查": "调查中", "提交报告": "已报告", "申请复查": "需复查"}
    NEGATIVE_ACTIONS = []

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        region = str(entry.get("调查区域", ""))
        water_str = str(entry.get("水源距离", "")).replace("km", "").strip()

        if action == "开始调查":
            if not entry.get("调查日期"):
                return None, "请先填写调查日期"
            if str(entry.get("食物丰富度", "")) == "极低":
                entry["abnormal"] = True

        if action == "提交报告":
            try:
                water_km = float(water_str)
            except ValueError:
                return None, f"水源距离「{water_str}」格式错误"
            if water_km > 10:
                # 遥远水源为异常状态
                entry["abnormal"] = True
            # 检查是否有种群普查引用了该调查区域
            census_rows = store.rows("population_census")
            related_census = [r for r in census_rows if region in str(r.get("普查区域", ""))]
            if not related_census:
                entry["备注说明"] = str(entry.get("备注说明", "")) + "（警告：该区域尚未执行种群普查）"

        entry["status"] = target
        entry["pending"] = target not in ("已报告", "需复查")
        return entry, f"{self.ENTITY}已{action}"

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if not str(values.get(f, "")).strip()]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []