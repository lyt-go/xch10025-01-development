"""监测移交接口：物种档案维度的交接影响视图与办理动作。

所有状态流转都落在 :mod:`app.services.monitoring_handover`，
路由层只负责参数解析和返回回执。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import monitoring_handover as handover
from app.store import store

router = APIRouter(prefix="/api/species_register", tags=["监测移交"])


def _species_or_404(species_id: int) -> dict[str, Any]:
    species = store.find("species_register", species_id)
    if species is None:
        raise HTTPException(status_code=404, detail=f"物种档案 {species_id} 不存在")
    return species


@router.get("/{species_id}/handover-impact")
def handover_impact(species_id: int) -> dict[str, Any]:
    """按物种档案核对当前部署，并按监测组列出当前确能领取的设备。

    同名设备按记录 id 区分：别的物种的 E6/E7 不会进入本物种任一组计划，
    会单独列在 ``excluded_same_code`` 中说明排除原因。
    """
    impact = handover.build_impact(species_id)
    if impact is None:
        raise HTTPException(status_code=404, detail=f"物种档案 {species_id} 不存在")
    return impact


class HandoverAction(BaseModel):
    action: str
    group: str = ""
    device_id: int | None = None
    device_code: str | None = None
    form_no: str | None = None
    receipt_no: str | None = None
    actor: str | None = None
    remark: str | None = None


@router.post("/{species_id}/handover-actions")
def run_handover_action(species_id: int, payload: HandoverAction) -> dict[str, Any]:
    """办理监测移交。

    动作：``核验``、``接领``、``签出``、``补交签收``、``确认交接``、``确认部署``。
    并发/重发时同一台设备始终只保留一张活动回执，后到的请求得到拒绝或原结果。
    """
    _species_or_404(species_id)
    action = payload.action.strip()
    group = (payload.group or "").strip()
    actor = (payload.actor or "").strip()
    device_id = payload.device_id
    device_code = (payload.device_code or "").strip() or None
    form_no = (payload.form_no or "").strip()
    receipt_no = (payload.receipt_no or "").strip()

    if action == "核验":
        return handover.verify(
            species_id, group=group, device_id=device_id,
            device_code=device_code, actor=actor,
        )
    if action == "接领":
        return handover.claim(
            species_id, group=group, device_id=device_id, device_code=device_code,
            form_no=form_no, channel="柜台", actor=actor,
        )
    if action == "签出":
        return handover.signoff(
            species_id, group=group, device_id=device_id, device_code=device_code,
            receipt_no=receipt_no, actor=actor,
        )
    if action == "补交签收":
        return handover.submit_receipt(
            species_id, group=group, device_id=device_id, device_code=device_code,
            form_no=form_no, receipt_no=receipt_no, actor=actor,
        )
    if action == "确认交接":
        return handover.complete(
            species_id, group=group, device_id=device_id, device_code=device_code,
            receipt_no=receipt_no,
        )
    if action == "确认部署":
        return handover.confirm_deployment(
            species_id, group=group, device_id=device_id, device_code=device_code,
        )
    raise HTTPException(status_code=422, detail=f"未知的监测移交动作：{action}")
