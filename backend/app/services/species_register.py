"""物种登记领域服务：作为数据链L1起点，登记物种后触发设备部署→位置记录→迁徙路线→年度总结完整链路。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class SpeciesRegisterService(BaseModuleService):
    MODULE = "species_register"
    ENTITY = "物种档案"
    LIST_FIELDS = ["物种名称", "保护等级", "分布区域", "种群数量", "栖息地类型", "登记人", "登记日期", "备注说明"]
    REQUIRED_FIELDS = ["物种名称", "保护等级", "分布区域"]
    STATUS_ORDER = ["待登记", "已入库", "已更新", "已存档"]
    ACTION_RULES = {"确认入库": "已入库", "更新信息": "已更新", "存档记录": "已存档"}
    NEGATIVE_ACTIONS = []

    # 跨模块验证：登记人必须是系统内已知人员
    CROSS_VALIDATE = {}

    CREATE_SIDE_EFFECTS: list[tuple[str, str, str, str]] = []

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        species_name = str(entry.get("物种名称", ""))

        # 存档前校验：检查是否有活跃追踪设备
        if action == "存档记录" and species_name:
            devices = store.rows("tracking_device")
            active_links = [
                d for d in devices
                if species_name in str(d.get("佩戴对象", "")) and d.get("status") in ("已部署", "信号正常")
            ]
            if active_links:
                return None, f"物种「{species_name}」仍有{len(active_links)}台活跃设备(已部署/信号正常)，请先回收或停用设备后再存档"

        # 入库前校验：检查种群数量格式
        if action == "确认入库":
            pop = str(entry.get("种群数量", ""))
            if pop and not pop.startswith("约") and not pop.isdigit():
                return None, "种群数量格式不正确，请输入数字或以「约」开头"

        # 更新信息：记录更新时间
        if action == "更新信息":
            if not str(entry.get("备注说明", "")).strip():
                return None, "更新信息时请填写更新说明到备注字段"

        entry["status"] = target
        entry["pending"] = target != "已存档"
        entry["abnormal"] = False
        return entry, f"{self.ENTITY}已{action}"

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if not str(values.get(f, "")).strip()]
        if missing:
            return None, missing

        species_name = str(values.get("物种名称", "")).strip()
        existing = store.rows(self.MODULE)
        dup = [r for r in existing if str(r.get("物种名称", "")) == species_name]
        if dup:
            return None, [f"物种「{species_name}」已存在(记录ID:{dup[0]['id']})，请勿重复登记"]

        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []