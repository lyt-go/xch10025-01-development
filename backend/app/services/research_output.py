"""研究成果领域服务：L7链终点+L8链中间节点(影像→研究成果→年度总结)。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class ResearchOutputService(BaseModuleService):
    MODULE = "research_output"
    ENTITY = "研究产出"
    LIST_FIELDS = ["成果标题", "研究主题", "作者团队", "发表渠道", "发表年份", "引用次数", "登记人", "备注说明"]
    REQUIRED_FIELDS = ["成果标题", "研究主题", "作者团队"]
    STATUS_ORDER = ["待登记", "已登记", "已发表", "已引用"]
    ACTION_RULES = {"确认登记": "已登记", "标记发表": "已发表", "记录引用": "已引用"}
    NEGATIVE_ACTIONS = []

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        topic = str(entry.get("研究主题", ""))
        author = str(entry.get("作者团队", ""))
        title = str(entry.get("成果标题", ""))

        if action == "确认登记":
            # 检验作者是否是已知研究团队
            pass

        if action == "标记发表":
            if not entry.get("发表年份"):
                return None, "请先填写发表年份"
            if not str(entry.get("发表渠道", "")).strip():
                return None, "请先填写发表渠道"
            year = str(entry.get("发表年份", ""))
            if year.isdigit() and int(year) > 2026:
                entry["备注说明"] = str(entry.get("备注说明", "")) + "（预发表）"

        if action == "记录引用":
            cite = str(entry.get("引用次数", ""))
            if not cite:
                return None, "请填写引用次数"

        entry["status"] = target
        entry["pending"] = target not in ("已发表", "已引用")
        entry["abnormal"] = False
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