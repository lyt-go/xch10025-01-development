"""装备管理领域服务：L4链起点(装备→追踪设备+巡护)。装备领用后可用于追踪设备部署和巡护。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class EquipmentMgmtService(BaseModuleService):
    MODULE = "equipment_mgmt"
    ENTITY = "装备档案"
    LIST_FIELDS = ["装备名称", "装备类型", "购入日期", "使用状态", "保管人", "存放位置", "上次维护", "备注说明"]
    REQUIRED_FIELDS = ["装备名称", "装备类型", "购入日期"]
    STATUS_ORDER = ["在库", "已领用", "使用中", "待维修"]
    ACTION_RULES = {"确认领用": "已领用", "归还登记": "使用中", "报修处理": "待维修"}
    NEGATIVE_ACTIONS = ["报修处理"]

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        equip_name = str(entry.get("装备名称", ""))
        equip_type = str(entry.get("装备类型", ""))

        if action == "确认领用":
            if not str(entry.get("保管人", "")).strip():
                return None, "请先指定保管人"

        if action == "归还登记":
            if not entry.get("上次维护"):
                return None, "请先填写上次维护日期"
            if entry.get("status") == "使用中":
                return None, "装备已是使用中状态，无需重复归还"

        if action == "报修处理":
            if str(entry.get("存放位置", "")) == "":
                return None, "请填写存放位置后再报修"

        entry["status"] = target
        entry["pending"] = target == "待维修"
        entry["abnormal"] = target == "待维修"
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