"""年度总结领域服务：L1链终点+L8链终点(迁徙+研究成果→年度总结)。汇总多模块数据生成年度报告。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class AnnualSummaryService(BaseModuleService):
    MODULE = "annual_summary"
    ENTITY = "总结报告"
    LIST_FIELDS = ["报告年份", "覆盖物种", "主要发现", "数据总量", "保护建议", "编制人", "报告状态", "备注说明"]
    REQUIRED_FIELDS = ["报告年份", "覆盖物种", "主要发现"]
    STATUS_ORDER = ["编制中", "已提交", "已审核", "已发布"]
    ACTION_RULES = {"提交报告": "已提交", "审核通过": "已审核", "发布报告": "已发布"}
    NEGATIVE_ACTIONS = []

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        year = str(entry.get("报告年份", ""))
        species_covered = str(entry.get("覆盖物种", ""))
        compiler = str(entry.get("编制人", ""))

        if action == "提交报告":
            if not str(entry.get("数据总量", "")).strip():
                return None, "请先填写数据总量"
            if not str(entry.get("保护建议", "")).strip():
                return None, "请先填写保护建议"

        if action == "审核通过":
            # 验证年度总结覆盖的物种数量与实际数据一致
            species_list = [s.strip() for s in species_covered.split("/") if s.strip()]
            if not species_list:
                return None, "覆盖物种为空，请填写至少一个物种"
            # 确保每个覆盖物种都有种群普查数据
            missing_census = []
            for sp in species_list:
                census_rows = store.rows("population_census")
                if not any(r for r in census_rows if sp in str(r.get("目标物种", ""))):
                    missing_census.append(sp)
            if missing_census:
                return None, f"以下物种缺少种群普查数据：{'、'.join(missing_census)}"

        if action == "发布报告":
            # 检查跨模块数据完整性
            data_issues = []
            species_list = [s.strip() for s in species_covered.split("/") if s.strip()]
            for sp in species_list:
                devices = store.rows("tracking_device")
                if not any(d for d in devices if sp in str(d.get("备注说明", ""))):
                    data_issues.append(f"物种「{sp}」无追踪设备数据")
            if data_issues and len(data_issues) > len(species_list) / 2:
                return None, f"数据不完整：{'；'.join(data_issues[:3])}（共{len(data_issues)}项）"

        entry["status"] = target
        entry["pending"] = target not in ("已发布", "已审核")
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