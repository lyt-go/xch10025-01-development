"""数据分析领域服务：L5链终点+L6链终点(栖息地+行为→数据分析)。分析结论汇聚多模块数据。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class DataAnalysisService(BaseModuleService):
    MODULE = "data_analysis"
    ENTITY = "分析记录"
    LIST_FIELDS = ["分析主题", "数据来源", "分析方法", "分析结论", "可视化产出", "分析人", "分析日期", "备注说明"]
    REQUIRED_FIELDS = ["分析主题", "数据来源", "分析方法"]
    STATUS_ORDER = ["待分析", "分析中", "已报告", "待复核"]
    ACTION_RULES = {"开始分析": "分析中", "提交报告": "已报告", "申请复核": "待复核"}
    NEGATIVE_ACTIONS = []

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        data_source = str(entry.get("数据来源", ""))

        if action == "开始分析":
            if not entry.get("分析日期"):
                return None, "请先填写分析日期"
            # 检查引用的数据源模块是否有数据
            source_modules = data_source.replace("+", " ").replace("_", " ").split(" ")
            source_keys = [s.strip() for s in source_modules if s.strip() and not s.strip().isdigit()]
            for sk in source_keys:
                if sk in store.module_names():
                    src_rows = store.rows(sk)
                    if len(src_rows) < 3:
                        return None, f"数据源「{sk}」仅有{len(src_rows)}条数据，不满足最小分析样本量(3)"

        if action == "提交报告":
            if not str(entry.get("分析结论", "")).strip():
                return None, "请先填写分析结论"
            if not str(entry.get("可视化产出", "")).strip():
                return None, "请先产出可视化结果"

        entry["status"] = target
        entry["pending"] = target not in ("已报告", "待复核")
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