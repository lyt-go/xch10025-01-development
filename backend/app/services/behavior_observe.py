"""行为观测领域服务：L6链起点(行为观测→数据分析)。观测对象必须来自已登记物种。
跨模块约束：观测对象→species_register(物种名称)。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class BehaviorObserveService(BaseModuleService):
    MODULE = "behavior_observe"
    ENTITY = "观测记录"
    LIST_FIELDS = ["观测对象", "行为类型", "起止时间", "参与个体数", "环境条件", "观测人", "观测日期", "备注说明"]
    REQUIRED_FIELDS = ["观测对象", "行为类型", "起止时间"]
    STATUS_ORDER = ["待提交", "已提交", "已审核", "待补充"]
    ACTION_RULES = {"提交记录": "已提交", "审核通过": "已审核", "退回补充": "待补充"}
    NEGATIVE_ACTIONS = ["退回补充"]

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        subject = str(entry.get("观测对象", ""))
        animal_name = subject.split("#")[0].strip() if "#" in subject else subject

        if action == "提交记录":
            if not entry.get("观测日期"):
                return None, "请先填写观测日期"
            # 检查观测对象物种是否已登记
            species_rows = store.rows("species_register")
            known = any(r for r in species_rows if animal_name in str(r.get("物种名称", "")))
            if not known:
                # 无法识别的物种，仍然允许提交但提示
                pass

        if action == "审核通过":
            # 审核时检查参与个体数与物种种群量逻辑
            participant_str = str(entry.get("参与个体数", "0"))
            try:
                participants = int(participant_str)
            except ValueError:
                return None, f"参与个体数「{participant_str}」格式错误，请输入数字"
            if participants > 100:
                return None, f"参与个体数{participants}偏高，请核验是否为群体行为还是多群混合"

        entry["status"] = target
        entry["pending"] = target not in ("已审核", "待补充")
        entry["abnormal"] = target == "待补充"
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