"""公众宣教领域服务：L3链终点(巡护→威胁评估→公众宣教)。宣教内容需依托威胁评估数据。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class PublicEducationService(BaseModuleService):
    MODULE = "public_education"
    ENTITY = "宣教资料"
    LIST_FIELDS = ["资料名称", "宣教主题", "目标受众", "资料形式", "发布日期", "制作人", "使用次数", "备注说明"]
    REQUIRED_FIELDS = ["资料名称", "宣教主题", "目标受众"]
    STATUS_ORDER = ["制作中", "已发布", "已下架", "待更新"]
    ACTION_RULES = {"发布资料": "已发布", "下架资料": "已下架", "更新内容": "待更新"}
    NEGATIVE_ACTIONS = []

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        theme = str(entry.get("宣教主题", ""))
        audience = str(entry.get("目标受众", ""))

        if action == "发布资料":
            if not entry.get("发布日期"):
                return None, "请先填写发布日期"
            # 检查宣教主题是否有对应的威胁评估支撑
            threat_rows = store.rows("threat_assessment")
            theme_keywords = {
                "迁徙生态": "迁徙",
                "濒危物种": "物种",
                "濒危物种保护": "物种",
                "湿地保护": "湿地",
                "人兽冲突": "冲突",
                "人兽冲突缓解": "冲突",
                "非法贸易抵制": "盗猎",
            }
            kw = theme_keywords.get(theme, theme)
            related_threats = [t for t in threat_rows
                               if kw in str(t.get("威胁类别", ""))
                               and t.get("status") == "已签发"]
            if not related_threats:
                return None, f"宣教主题「{theme}」暂无已签发的威胁评估报告支撑，请等待评估完成"

        if action == "下架资料":
            usage = str(entry.get("使用次数", "0"))
            if usage.isdigit() and int(usage) > 10000:
                return None, f"该资料使用次数{usage}较高，下架前请确认对公众影响"

        entry["status"] = target
        entry["pending"] = target not in ("已发布", "已下架")
        entry["abnormal"] = target == "待更新"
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