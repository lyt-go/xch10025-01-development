"""遗传样本领域服务：L2链中间节点(救护→遗传样本→种群普查)。
跨模块约束：来源个体→rescue_record(救护对象)或→species_register(物种名称)。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class GeneticSampleService(BaseModuleService):
    MODULE = "genetic_sample"
    ENTITY = "样本档案"
    LIST_FIELDS = ["样本编号", "来源个体", "样本类型", "采集方法", "保存条件", "采集人", "采集日期", "备注说明"]
    REQUIRED_FIELDS = ["样本编号", "来源个体", "样本类型"]
    STATUS_ORDER = ["待采集", "已采集", "已入库", "已送检"]
    ACTION_RULES = {"登记样本": "已采集", "样本入库": "已入库", "送检分析": "已送检"}
    NEGATIVE_ACTIONS = []

    CROSS_VALIDATE = {
        "来源个体": ("rescue_record", "救护对象", None),
    }

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        animal = str(entry.get("来源个体", ""))

        if action == "登记样本":
            if not entry.get("采集日期"):
                return None, "请先填写采集日期"
            # 在老救护个体中没有样本也能登记，但提示
            animal_name = animal.split("#")[0].strip() if "#" in animal else animal
            rescue_rows = self.find_module_entities("rescue_record", "救护对象", animal)
            if not rescue_rows:
                # 可能来自种群普查关联
                pass

        if action == "样本入库":
            if not entry.get("保存条件"):
                return None, "请先填写保存条件"
            animal_name = animal.split("#")[0].strip() if "#" in animal else animal
            rescue_rows = self.find_module_entities("rescue_record", "救护对象", animal)
            if rescue_rows and rescue_rows[0].get("status") == "待救护":
                return None, f"来源个体「{animal_name}」救护状态为「待救护」，请先开始救护后再登记样本入库"

        if action == "送检分析":
            if str(entry.get("保存条件", "")) == "冷藏运输":
                return None, "样本处于冷藏运输状态，请确认样本入库后再送检"
            animal_name = animal.split("#")[0].strip() if "#" in animal else animal
            species_rows = self.find_module_entities("species_register", "物种名称", animal_name)
            if species_rows and species_rows[0].get("status") == "已存档":
                return None, f"物种「{animal_name}」已存档，不建议送检已存档物种样本"

        entry["status"] = target
        entry["pending"] = target not in ("已入库", "已送检")
        entry["abnormal"] = False
        return entry, f"{self.ENTITY}已{action}"

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if not str(values.get(f, "")).strip()]
        if missing:
            return None, missing

        sample_code = str(values.get("样本编号", "")).strip()
        existing = store.rows(self.MODULE)
        dup = [r for r in existing if str(r.get("样本编号", "")) == sample_code]
        if dup:
            return None, [f"样本编号「{sample_code}」已存在(记录ID:{dup[0]['id']})"]

        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []