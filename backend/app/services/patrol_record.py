"""巡护记录领域服务：L3链起点(巡护→威胁评估→公众宣教)。巡护发现的威胁类型触发威胁评估。
跨模块约束：巡护人员必须是已知人员。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class PatrolRecordService(BaseModuleService):
    MODULE = "patrol_record"
    ENTITY = "巡护日志"
    LIST_FIELDS = ["巡护路线", "巡护人员", "发现情况", "威胁类型", "处置措施", "巡护日期", "环境条件", "备注说明"]
    REQUIRED_FIELDS = ["巡护路线", "巡护人员", "发现情况"]
    STATUS_ORDER = ["待填写", "已填写", "已审阅", "需跟进"]
    ACTION_RULES = {"提交日志": "已填写", "审阅通过": "已审阅", "标记跟进": "需跟进"}
    NEGATIVE_ACTIONS = ["标记跟进"]

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        threat_type = str(entry.get("威胁类型", ""))

        if action == "提交日志":
            if not entry.get("巡护日期"):
                return None, "请先填写巡护日期"
            if not str(entry.get("处置措施", "")).strip():
                return None, "请填写处置措施后再提交日志"

        if action == "审阅通过":
            # 审阅时检查是否有对应的威胁评估
            if threat_type:
                threat_rows = store.rows("threat_assessment")
                region = str(entry.get("巡护路线", ""))
                related_threats = [t for t in threat_rows
                                   if threat_type in str(t.get("威胁类别", ""))
                                   or region.split("(")[0].strip() in str(t.get("影响范围", ""))]
                if not related_threats:
                    entry["备注说明"] = str(entry.get("备注说明", "")) + "（提醒：该威胁尚未生成评估报告）"

        if action == "标记跟进":
            if not str(entry.get("备注说明", "")).strip():
                return None, "标记跟进时请填写跟进事项到备注字段"

        entry["status"] = target
        entry["pending"] = target not in ("已审阅", "需跟进")
        entry["abnormal"] = target == "需跟进"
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