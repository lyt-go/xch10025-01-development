"""影像档案领域服务：L7链起点(影像档案→研究成果)。拍摄对象必须关联物种登记。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class PhotoArchiveService(BaseModuleService):
    MODULE = "photo_archive"
    ENTITY = "影像记录"
    LIST_FIELDS = ["拍摄对象", "拍摄地点", "影像类型", "存储路径", "拍摄时间", "拍摄人", "标签信息", "备注说明"]
    REQUIRED_FIELDS = ["拍摄对象", "拍摄地点", "影像类型"]
    STATUS_ORDER = ["待整理", "已整理", "已归档", "待标注"]
    ACTION_RULES = {"整理归档": "已整理", "添加标签": "已归档", "标注信息": "待标注"}
    NEGATIVE_ACTIONS = []

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        subject = str(entry.get("拍摄对象", ""))
        path = str(entry.get("存储路径", ""))

        if action == "整理归档":
            if not entry.get("拍摄时间"):
                return None, "请先填写拍摄时间"
            # 提取物种名以检查数据链路
            animal_name = subject.split("#")[0].strip().replace("群", "").replace("活动", "").replace("进食", "").replace("产仔", "").replace("领地标记", "").strip() if "#" in subject else subject.split("群")[0].split("活动")[0].split("进食")[0].split("产仔")[0].split("领地标记")[0].split("求偶")[0].split("饮水")[0].strip()
            species_rows = store.rows("species_register")
            if animal_name and not any(r for r in species_rows if animal_name in str(r.get("物种名称", ""))):
                entry["备注说明"] = str(entry.get("备注说明", "")) + f"（物种「{animal_name}」未在物种登记中）"

        if action == "添加标签":
            if not str(entry.get("标签信息", "")).strip():
                return None, "请先填写标签信息"

        if action == "标注信息":
            entry["pending"] = True
            entry["abnormal"] = True

        entry["status"] = target
        entry["pending"] = target not in ("已归档", "待标注")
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