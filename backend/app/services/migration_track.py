"""迁徙路线领域服务：位置记录→迁徙路线→年度总结，L1链关键节点。
跨模块约束：追踪个体→位置记录(设备编号关联)或→tracking_device(佩戴对象)。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class MigrationTrackService(BaseModuleService):
    MODULE = "migration_track"
    ENTITY = "迁徙路径"
    LIST_FIELDS = ["追踪个体", "起点区域", "途经区域", "终点区域", "迁徙距离", "记录人", "记录时段", "备注说明"]
    REQUIRED_FIELDS = ["追踪个体", "起点区域", "途经区域"]
    STATUS_ORDER = ["待绘制", "已绘制", "已验证", "待更新"]
    ACTION_RULES = {"绘制路线": "已绘制", "验证路线": "已验证", "更新路线": "待更新"}
    NEGATIVE_ACTIONS = []

    CROSS_VALIDATE = {}
    ACTION_HOLD = {
        "action": "验证路线",
        "source": "tracking_device",
        "match_field": "备注说明",
        "source_status": "已回收",
        "message": "关联追踪设备已回收，无法验证路线，请先检查设备状态",
    }

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        track_animal = str(entry.get("追踪个体", ""))

        # ACTION_HOLD 校验 (base已处理，此处补充)
        if action == "验证路线":
            # 验证有足够位置数据支撑
            animal_parts = track_animal.split("#")
            if len(animal_parts) >= 2:
                animal_code = animal_parts[1].strip()
                loc_rows = store.rows("location_record")
                position_count = sum(1 for r in loc_rows if animal_code in str(r.get("备注说明", "")))
                if position_count < 3:
                    return None, f"追踪个体{track_animal}仅有{position_count}条位置数据，需至少3条方可验证迁徙路线"

            dist = str(entry.get("迁徙距离", ""))
            if dist in ("—", "待计算", ""):
                return None, "请先填写迁徙距离再验证路线"

            # 检查关联设备状态
            devs = store.rows("tracking_device")
            animal_name = animal_parts[0].strip() if animal_parts else ""
            linked_devs = [d for d in devs
                           if animal_name in str(d.get("佩戴对象", "")) or animal_code in str(d.get("备注说明", ""))]
            if linked_devs and any(d.get("status") == "已回收" for d in linked_devs):
                return None, "关联追踪设备已回收，历史路线可验证但请将设备状态更新为「已回收」"

        if action == "绘制路线":
            if not entry.get("记录时段"):
                return None, "请先填写记录时段再绘制路线"
            if str(entry.get("迁徙距离", "")) in ("—", "待计算", ""):
                return None, "请估算或计算迁徙距离后再绘制路线"

        entry["status"] = target
        entry["pending"] = target != "已验证"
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