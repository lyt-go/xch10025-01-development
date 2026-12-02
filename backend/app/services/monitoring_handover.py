"""监测移交领域服务：把待移交设备按原监测安排交给下一期监测组。

一次物理移交同时牵动两张表：

* ``tracking_device`` —— 设备本身的部署/交接状态；
* ``monitoring_handover`` —— 交接回执（申请设备、实地验收、实际办理结果）。

两条记录必须在同一个写事务里落盘，否则柜台和手持端同时办理时会出现
同一台设备被两个监测组“正式接走”的分裂结果。设备身份以记录 id 为准，
设备编号只用于展示：不同物种可以都存在编号为 E6 的设备，但它们绝不是
同一台物理设备。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 已经形成排他占用的状态：一台设备在同一时刻只能有一张这样的回执。
ACTIVE_STATES = ("已核准", "已签出", "已签收", "已交接")
# 签收已经回到系统，才允许确认部署。
SIGNED_STATES = ("已签收", "已交接")
# 实地核验已经完成。
VERIFIED_STATES = ("已核验", "已核准", "已签出", "已签收", "已交接")

STATUS_ORDER = [
    "待核验",
    "已核验",
    "已核准",
    "已签出",
    "已签收",
    "已交接",
    "已驳回",
    "已作废",
]

GROUP_ORDER = ("甲组", "乙组")


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def today_text() -> str:
    return datetime.now().strftime("%Y-%m-%d")


# ── 设备与物种 ────────────────────────────────────────────────

def device_species(device: dict[str, Any]) -> str:
    """从设备档案解析所属物种。

    优先使用备注里的“归约物种”，解析不到时退回佩戴对象的物种前缀。
    设备编号本身不参与判断，避免把别的物种的同名设备算进来。
    """
    note = str(device.get("备注说明", ""))
    for prefix in ("归约物种:", "归约物种："):
        if prefix in note:
            return note.split(prefix, 1)[1].split(";")[0].split("；")[0].split("，")[0].strip()
    wearer = str(device.get("佩戴对象", ""))
    return wearer.split("#")[0].strip()


def species_devices(species_name: str) -> list[dict[str, Any]]:
    return [
        device for device in store.rows("tracking_device")
        if device_species(device) == species_name
    ]


def handover_devices(species_name: str) -> list[dict[str, Any]]:
    """本物种处于下一期移交范围的设备（有监测组或交接状态）。"""
    return [
        device for device in species_devices(species_name)
        if device.get("监测组") or device.get("交接状态")
    ]


def _record_device_id(record: dict[str, Any]) -> int | None:
    try:
        return int(record.get("设备记录ID"))
    except (TypeError, ValueError):
        return None


def _receipts(species_name: str | None = None) -> list[dict[str, Any]]:
    rows = list(store.rows("monitoring_handover"))
    if species_name is not None:
        rows = [row for row in rows if str(row.get("物种名称", "")) == species_name]
    return rows


def _active_receipt(device_id: int, species_name: str | None = None) -> dict[str, Any] | None:
    holders = [
        row for row in _receipts(species_name)
        if _record_device_id(row) == device_id and row.get("status") in ACTIVE_STATES
    ]
    # 排他约束正常情况下只会留下一条；历史数据若有冲突，取最近办理的一条。
    return holders[-1] if holders else None


def _arrangement_receipt(device_id: int, group: str) -> dict[str, Any] | None:
    """某组对某台设备在原监测安排中的回执（排除被驳回的临时尝试）。"""
    candidates = [
        row for row in _receipts()
        if _record_device_id(row) == device_id
        and str(row.get("监测组", "")) == group
        and row.get("status") not in ("已驳回", "已作废")
    ]
    return candidates[-1] if candidates else None


def _attempt_receipt(device_id: int, group: str, form_no: str) -> dict[str, Any] | None:
    for row in reversed(_receipts()):
        if (
            _record_device_id(row) == device_id
            and str(row.get("监测组", "")) == group
            and str(row.get("验收单号", "")) == form_no
            and row.get("status") in ("已驳回", "已作废")
        ):
            return row
    return None


def _alternative_device(species_name: str, group: str) -> dict[str, Any] | None:
    """该组原监测安排中、且当前未被别组占用的备用设备。"""
    for device in handover_devices(species_name):
        if str(device.get("监测组", "")) != group:
            continue
        if _active_receipt(int(device["id"]), species_name) is None:
            return device
    return None


def _next_receipt_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _new_receipt(
    rows: list[dict[str, Any]],
    *,
    species_name: str,
    group: str,
    device: dict[str, Any],
    form_no: str,
    actor: str,
    channel: str,
    status: str,
    result: str,
    note: str = "",
) -> dict[str, Any]:
    new_id = _next_receipt_id(rows)
    record = {
        "id": new_id,
        "status": status,
        "pending": status not in ("已交接", "已作废"),
        "abnormal": status == "已驳回",
        "移交单号": f"HO-2026-{new_id:03d}",
        "物种名称": species_name,
        "监测组": group,
        "设备编号": str(device.get("设备编号", "")),
        "设备记录ID": int(device["id"]),
        "验收单号": form_no,
        "接收人": actor or group,
        "验收人": "",
        "验收时间": "",
        "办理渠道": channel or "柜台",
        "交接状态": status,
        "结果说明": result,
        "备注说明": note,
        "签出时间": "",
        "签收时间": "",
    }
    rows.append(record)
    return record


def _sync(record: dict[str, Any], status: str) -> None:
    record["status"] = status
    record["交接状态"] = status
    record["pending"] = status not in ("已交接", "已作废")
    record["abnormal"] = status == "已驳回"


def _set_device_state(device: dict[str, Any], state: str) -> None:
    if device.get("交接状态"):
        device["交接状态"] = state


def _resolve_device(
    devices: list[dict[str, Any]],
    species_name: str,
    device_id: int | None,
    device_code: str | None,
) -> dict[str, Any] | None:
    candidates = [device for device in devices if device_species(device) == species_name]
    if device_id is not None:
        return next((device for device in candidates if int(device["id"]) == int(device_id)), None)
    if device_code:
        matches = [device for device in candidates if str(device.get("设备编号", "")) == device_code]
        # 同物种内编号重复时要求明确到记录 id，绝不跨物种猜。
        return matches[0] if len(matches) == 1 else None
    return None


def _result(ok: bool, message: str, receipt: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"ok": ok, "message": message, "receipt": receipt}


def _reject_attempt(
    receipts: list[dict[str, Any]],
    *,
    species_name: str,
    group: str,
    device: dict[str, Any],
    form_no: str,
    actor: str,
    channel: str,
    message: str,
    note: str,
) -> dict[str, Any]:
    device_id_value = int(device["id"])
    attempt = _attempt_receipt(device_id_value, group, form_no)
    if attempt is None:
        attempt = _new_receipt(
            receipts,
            species_name=species_name,
            group=group,
            device=device,
            form_no=form_no,
            actor=actor,
            channel=channel,
            status="已驳回",
            result=message,
            note=note,
        )
    else:
        _sync(attempt, "已驳回")
        attempt["结果说明"] = message
        attempt["办理渠道"] = channel or attempt.get("办理渠道", "柜台")
        attempt["接收人"] = actor or attempt.get("接收人", group)
    return attempt


# ── 影响视图 ──────────────────────────────────────────────────

def _device_view(
    device: dict[str, Any],
    group: str,
    group_receipts: list[dict[str, Any]],
) -> dict[str, Any]:
    device_id = int(device["id"])
    holder = _active_receipt(device_id)
    arrangement = _arrangement_receipt(device_id, group)
    arranged_group = str(device.get("监测组", "")) or (
        str(arrangement.get("监测组", "")) if arrangement else ""
    )

    claimable = False
    verify_required = False
    held_by = ""
    receipt_no = ""
    state = str(device.get("交接状态") or device.get("status") or "")
    reason = ""

    if holder is not None:
        held_by = str(holder.get("监测组", ""))
        state = str(holder.get("status", state))
        receipt_no = str(holder.get("移交单号", ""))
        if held_by == group:
            reason = {
                "已核准": "本组已核准接领，等待手持端签出",
                "已签出": "本组已签出，现场签收待补传",
                "已签收": "本组已补交签收，可确认部署",
                "已交接": "本组交接完成，可确认部署",
            }.get(state, "本组正在办理")
        else:
            reason = f"设备已由{held_by}实际接走/办理中，不能领取"
    elif arranged_group and arranged_group != group:
        reason = f"原监测安排归{arranged_group}，不进入本组计划"
    elif arrangement is None:
        reason = "不在本组原监测安排中"
    elif arrangement.get("status") == "待核验":
        verify_required = True
        reason = "须先完成现场核验，核验前没有有效交接"
    elif arrangement.get("status") == "已核验":
        claimable = True
        reason = "现场核验完成，可以办理接领"
    elif arrangement.get("status") == "已驳回":
        reason = "上次办理被驳回，按原监测安排核验后再办"
    else:
        state = str(arrangement.get("status", state))
        receipt_no = str(arrangement.get("移交单号", ""))
        reason = "按原监测安排办理"

    deployable = (
        holder is not None
        and held_by == group
        and state in SIGNED_STATES
        and device.get("status") != "已部署"
    )
    return {
        "record_id": device_id,
        "设备编号": device.get("设备编号", ""),
        "设备类型": device.get("设备类型", ""),
        "佩戴对象": device.get("佩戴对象", ""),
        "设备状态": device.get("status", ""),
        "交接状态": state,
        "监测组": group,
        "原安排监测组": arranged_group,
        "claimable": claimable,
        "verify_required": verify_required,
        "held_by": held_by,
        "receipt_no": receipt_no,
        "deployable": deployable,
        "deployment_token": receipt_no if deployable else "",
        "reason": reason,
        "receipt": arrangement,
        "attempts": [
            row for row in group_receipts
            if _record_device_id(row) == device_id and row.get("status") == "已驳回"
        ],
    }


def build_impact(species_id: int) -> dict[str, Any] | None:
    species = store.find("species_register", species_id)
    if species is None:
        return None
    species_name = str(species.get("物种名称", ""))
    devices = handover_devices(species_name)
    receipts = _receipts(species_name)

    group_names: list[str] = []
    for group in GROUP_ORDER:
        if any(str(device.get("监测组", "")) == group for device in devices) or any(
            str(row.get("监测组", "")) == group for row in receipts
        ):
            group_names.append(group)
    for device in devices:
        group = str(device.get("监测组", ""))
        if group and group not in group_names:
            group_names.append(group)
    for row in receipts:
        group = str(row.get("监测组", ""))
        if group and group not in group_names:
            group_names.append(group)

    groups = []
    for group in group_names:
        group_receipts = [row for row in receipts if str(row.get("监测组", "")) == group]
        views = [
            _device_view(device, group, group_receipts)
            for device in devices
            if str(device.get("监测组", "")) == group
            or _arrangement_receipt(int(device["id"]), group) is not None
            or any(_record_device_id(row) == int(device["id"]) for row in group_receipts)
        ]
        groups.append({
            "group": group,
            "planned_devices": views,
            "claimable_devices": [view for view in views if view["claimable"]],
            "held_devices": [view for view in views if view["held_by"] == group],
            "deployable_devices": [view for view in views if view["deployable"]],
            "receipts": group_receipts,
        })

    summary = []
    for device in devices:
        holder = _active_receipt(int(device["id"]), species_name)
        if holder is None:
            continue
        holder_group = str(holder.get("监测组", ""))
        loser = next((name for name in group_names if name != holder_group), "")
        alternative = _alternative_device(species_name, loser) if loser else None
        summary.append({
            "设备编号": device.get("设备编号", ""),
            "record_id": int(device["id"]),
            "holder": holder_group,
            "status": holder.get("status", ""),
            "receipt_no": holder.get("移交单号", ""),
            "signed": holder.get("status") in SIGNED_STATES,
            "other_group": loser,
            "other_group_next_device": alternative.get("设备编号", "") if alternative else "",
            "other_group_next_record_id": int(alternative["id"]) if alternative else None,
            "other_group_next_action": "现场核验" if alternative else "",
        })

    deployed = [
        {
            "record_id": int(device["id"]),
            "设备编号": device.get("设备编号", ""),
            "佩戴对象": device.get("佩戴对象", ""),
            "状态": device.get("status", ""),
        }
        for device in species_devices(species_name)
        if device.get("status") in ("已部署", "信号正常")
    ]
    pending = [
        {
            "record_id": int(device["id"]),
            "设备编号": device.get("设备编号", ""),
            "监测组": device.get("监测组", ""),
            "状态": device.get("交接状态") or device.get("status", ""),
        }
        for device in devices
        if device.get("status") not in ("已部署", "信号正常", "已回收")
    ]

    # 同名设备排除清单：别的物种也有 E6/E7，但绝不进入本物种任一组计划。
    codes = {str(device.get("设备编号", "")) for device in devices}
    excluded = [
        {
            "record_id": int(device["id"]),
            "设备编号": device.get("设备编号", ""),
            "物种名称": device_species(device),
            "佩戴对象": device.get("佩戴对象", ""),
            "reason": "非本物种的同名设备，不进入本物种任一组计划",
        }
        for device in store.rows("tracking_device")
        if str(device.get("设备编号", "")) in codes
        and device_species(device) != species_name
    ]

    return {
        "species": species,
        "deployment_check": {
            "species_name": species_name,
            "registered": True,
            "deployed_devices": deployed,
            "pending_handover": pending,
            "summary": (
                f"{species_name}档案已登记，当前部署{len(deployed)}台活跃设备，"
                f"下一期有{len(pending)}台设备待移交"
            ),
        },
        "groups": groups,
        "receipts": receipts,
        "handover_summary": summary,
        "excluded_same_code": excluded,
        "statuses": STATUS_ORDER,
    }


# ── 办理动作 ──────────────────────────────────────────────────

def claim(
    species_id: int,
    *,
    group: str,
    device_id: int | None = None,
    device_code: str | None = None,
    form_no: str = "",
    channel: str = "柜台",
    actor: str = "",
) -> dict[str, Any]:
    """受理一次接领请求（柜台或手持端重发都走这里）。

    排他规则：一台物理设备只能有一张活动回执。已有别组活动回执时，
    本次请求只留下“已驳回”的尝试回执，绝不产生可用于部署的凭据。
    """
    species = store.find("species_register", species_id)
    if species is None:
        return _result(False, f"物种档案 {species_id} 不存在")
    species_name = str(species.get("物种名称", ""))
    if not group:
        return _result(False, "请指定接领监测组")
    form_no = str(form_no or "").strip()
    if not form_no:
        return _result(False, "请填写接机验收单号")
    actor = actor or group

    with store.edit("monitoring_handover", "tracking_device") as records:
        receipts = records["monitoring_handover"]
        devices = records["tracking_device"]
        device = _resolve_device(devices, species_name, device_id, device_code)
        if device is None:
            return _result(False, "设备不属于该物种档案，不能进入本物种任一组计划")
        device_id_value = int(device["id"])
        code = str(device.get("设备编号", ""))

        holder = _active_receipt(device_id_value, species_name)
        arranged_group = str(device.get("监测组", ""))
        arrangement = _arrangement_receipt(device_id_value, group)
        alternative = _alternative_device(species_name, group)

        # 1) 别组已经实际接走 / 已核准：拒绝，并且不生成任何可部署凭据。
        if holder is not None and str(holder.get("监测组", "")) != group:
            holder_group = str(holder.get("监测组", ""))
            message = (
                f"设备{code}已由{holder_group}实际接走（{holder.get('status', '')}），"
                f"{group}不能办理，也拿不到可用于部署的交接回执"
            )
            if alternative is not None:
                message += f"；下一步可按原监测安排核验{alternative.get('设备编号', '')}"
            attempt = _reject_attempt(
                receipts,
                species_name=species_name,
                group=group,
                device=device,
                form_no=form_no,
                actor=actor,
                channel=channel,
                message=message,
                note="同一台设备同一时刻只能由一个监测组正式接走",
            )
            if arrangement is not None:
                arrangement["结果说明"] = (
                    f"{group}未获得{code}（已由{holder_group}接走）；下一步按原监测安排核验"
                    f"{alternative.get('设备编号', '') if alternative else '本组设备'}"
                )
            return _result(False, message, attempt)

        # 2) 原监测安排属于别组，即使尚无活动回执也不能抢。
        if arranged_group and arranged_group != group:
            message = f"设备{code}原监测安排归{arranged_group}，{group}不能接领"
            if alternative is not None:
                message += f"；{group}下一步可核验{alternative.get('设备编号', '')}"
            attempt = _reject_attempt(
                receipts,
                species_name=species_name,
                group=group,
                device=device,
                form_no=form_no,
                actor=actor,
                channel=channel,
                message=message,
                note="按原监测安排，设备归属其他监测组",
            )
            if arrangement is not None:
                arrangement["结果说明"] = f"{group}未获得{code}；按原监测安排办理本组设备"
            return _result(False, message, attempt)

        # 3) 本组已经持有：重发请求保持原结果，不重复占用。
        if holder is not None and str(holder.get("监测组", "")) == group:
            return _result(
                True,
                f"重发请求：{group}已办理设备{code}，当前状态「{holder.get('status', '')}」，结果不变",
                holder,
            )

        # 4) 不在本组原监测安排中。
        if arrangement is None:
            message = f"设备{code}不在{group}原监测安排中，不能直接接领"
            if alternative is not None:
                message += f"；本组原安排设备为{alternative.get('设备编号', '')}"
            attempt = _reject_attempt(
                receipts,
                species_name=species_name,
                group=group,
                device=device,
                form_no=form_no,
                actor=actor,
                channel=channel,
                message=message,
                note="未列入本组原监测安排",
            )
            return _result(False, message, attempt)

        # 5) 核验未完成：没有有效交接。
        if arrangement.get("status") == "待核验":
            message = f"设备{code}尚未完成现场核验，核验完成前不能办理{group}的有效交接"
            arrangement["结果说明"] = message
            return _result(False, message, arrangement)

        # 6) 验收单不能被另一台设备占用。
        for row in receipts:
            if (
                row is not arrangement
                and str(row.get("验收单号", "")) == form_no
                and row.get("status") in ACTIVE_STATES
                and _record_device_id(row) != device_id_value
            ):
                return _result(
                    False,
                    f"验收单{form_no}已用于设备{row.get('设备编号', '')}，不能重复核销",
                    row,
                )

        # 7) 正常受理：形成排他核准。
        _sync(arrangement, "已核准")
        arrangement["验收单号"] = form_no
        arrangement["接收人"] = actor
        arrangement["办理渠道"] = channel or "柜台"
        arrangement["结果说明"] = f"{group}获准接领{code}，等待手持端签出"
        _set_device_state(device, "已核准")
        return _result(True, f"{group}已核准接领设备{code}", arrangement)


def verify(
    species_id: int,
    *,
    group: str,
    device_id: int | None = None,
    device_code: str | None = None,
    actor: str = "",
) -> dict[str, Any]:
    """实地核验原监测安排中的设备；核验完成前该设备没有有效交接。"""
    species = store.find("species_register", species_id)
    if species is None:
        return _result(False, f"物种档案 {species_id} 不存在")
    species_name = str(species.get("物种名称", ""))

    with store.edit("monitoring_handover") as records:
        receipts = records["monitoring_handover"]
        devices = store.rows("tracking_device")
        device = _resolve_device(devices, species_name, device_id, device_code)
        if device is None:
            return _result(False, "设备不属于该物种档案，不能核验")
        device_id_value = int(device["id"])
        code = str(device.get("设备编号", ""))
        holder = _active_receipt(device_id_value, species_name)
        if holder is not None and str(holder.get("监测组", "")) != group:
            return _result(
                False,
                f"设备{code}已由{holder.get('监测组', '')}接走，{group}不能核验该设备",
                holder,
            )
        arrangement = _arrangement_receipt(device_id_value, group)
        if arrangement is None:
            return _result(False, f"设备{code}不在{group}原监测安排中")

        if arrangement.get("status") in VERIFIED_STATES:
            if not arrangement.get("验收时间"):
                arrangement["验收时间"] = now_text()
                arrangement["验收人"] = actor or group
            return _result(True, f"设备{code}已完成现场核验，结果不变", arrangement)
        if arrangement.get("status") != "待核验":
            return _result(
                False,
                f"设备{code}当前状态「{arrangement.get('status', '')}」，不能核验",
                arrangement,
            )

        _sync(arrangement, "已核验")
        arrangement["验收人"] = actor or group
        arrangement["验收时间"] = now_text()
        arrangement["结果说明"] = f"{group}已完成{code}现场核验，可以办理接领"
        return _result(True, f"{group}已完成设备{code}现场核验，可以办理接领", arrangement)


def signoff(
    species_id: int,
    *,
    group: str,
    device_id: int | None = None,
    device_code: str | None = None,
    receipt_no: str = "",
    actor: str = "",
) -> dict[str, Any]:
    """手持端签出：柜台核准后由交接人签出，签收可稍后离线补传。"""
    species = store.find("species_register", species_id)
    if species is None:
        return _result(False, f"物种档案 {species_id} 不存在")
    species_name = str(species.get("物种名称", ""))

    with store.edit("monitoring_handover", "tracking_device") as records:
        receipts = records["monitoring_handover"]
        devices = records["tracking_device"]
        device = _resolve_device(devices, species_name, device_id, device_code)
        if device is None:
            return _result(False, "设备不属于该物种档案，不能签出")
        device_id_value = int(device["id"])
        code = str(device.get("设备编号", ""))
        record = next(
            (
                row for row in reversed(receipts)
                if _record_device_id(row) == device_id_value
                and str(row.get("监测组", "")) == group
                and (not receipt_no or str(row.get("移交单号", "")) == receipt_no)
                and row.get("status") not in ("已驳回", "已作废")
            ),
            None,
        )
        if record is None:
            return _result(False, f"{group}没有设备{code}的有效接领记录")
        status = str(record.get("status", ""))
        if status in ("已签出", "已签收", "已交接"):
            return _result(True, f"重发请求：设备{code}已签出，结果不变", record)
        if status != "已核准":
            return _result(False, f"设备{code}尚未柜台核准，不能签出", record)
        _sync(record, "已签出")
        record["办理渠道"] = "手持端"
        record["签出时间"] = now_text()
        record["接收人"] = actor or record.get("接收人", group)
        record["结果说明"] = f"{group}已从手持端签出{code}，现场签收待补传"
        _set_device_state(device, "已签出")
        return _result(True, f"{group}已从手持端签出设备{code}，等待现场签收补传", record)


def submit_receipt(
    species_id: int,
    *,
    group: str,
    device_id: int | None = None,
    device_code: str | None = None,
    form_no: str = "",
    receipt_no: str = "",
    actor: str = "",
) -> dict[str, Any]:
    """补交原现场签收。按原监测安排/原验收单对账，不要求重新交接。"""
    species = store.find("species_register", species_id)
    if species is None:
        return _result(False, f"物种档案 {species_id} 不存在")
    species_name = str(species.get("物种名称", ""))

    with store.edit("monitoring_handover", "tracking_device") as records:
        receipts = records["monitoring_handover"]
        devices = records["tracking_device"]
        device = _resolve_device(devices, species_name, device_id, device_code)
        if device is None:
            return _result(False, "设备不属于该物种档案，不能补交签收")
        device_id_value = int(device["id"])
        code = str(device.get("设备编号", ""))

        record = next(
            (
                row for row in reversed(receipts)
                if _record_device_id(row) == device_id_value
                and str(row.get("监测组", "")) == group
                and row.get("status") not in ("已驳回", "已作废")
                and (not receipt_no or str(row.get("移交单号", "")) == receipt_no)
                and (not form_no or str(row.get("验收单号", "")) == form_no)
            ),
            None,
        )
        if record is None:
            return _result(False, f"{group}没有设备{code}的原监测安排记录，不能补交签收")
        status = str(record.get("status", ""))
        if status in SIGNED_STATES:
            if not device.get("部署日期"):
                device["部署日期"] = today_text()
            return _result(
                True,
                f"重发请求：设备{code}原现场签收已登记，结果不变（可确认部署）",
                record,
            )
        if status not in ("已签出", "已核准"):
            return _result(False, f"设备{code}当前状态「{status}」，不能补交签收", record)

        _sync(record, "已签收")
        record["签收时间"] = now_text()
        record["接收人"] = actor or record.get("接收人", group)
        record["结果说明"] = f"{group}补交{code}原现场签收，交接有效，可确认部署"
        if not device.get("部署日期"):
            # 设备已在现场佩戴，签收落库即补上部署日期，无需重新交接。
            device["部署日期"] = today_text()
        _set_device_state(device, "已签收")
        return _result(True, f"设备{code}原现场签收已登记，{group}可确认部署", record)


def complete(
    species_id: int,
    *,
    group: str,
    device_id: int | None = None,
    device_code: str | None = None,
    receipt_no: str = "",
) -> dict[str, Any]:
    species = store.find("species_register", species_id)
    if species is None:
        return _result(False, f"物种档案 {species_id} 不存在")
    species_name = str(species.get("物种名称", ""))

    with store.edit("monitoring_handover", "tracking_device") as records:
        receipts = records["monitoring_handover"]
        devices = records["tracking_device"]
        device = _resolve_device(devices, species_name, device_id, device_code)
        if device is None:
            return _result(False, "设备不属于该物种档案，不能确认交接")
        device_id_value = int(device["id"])
        code = str(device.get("设备编号", ""))
        record = next(
            (
                row for row in reversed(receipts)
                if _record_device_id(row) == device_id_value
                and str(row.get("监测组", "")) == group
                and row.get("status") not in ("已驳回", "已作废")
                and (not receipt_no or str(row.get("移交单号", "")) == receipt_no)
            ),
            None,
        )
        if record is None:
            return _result(False, f"{group}没有设备{code}的有效交接记录")
        status = str(record.get("status", ""))
        if status == "已交接":
            return _result(True, f"重发请求：设备{code}交接已完成，结果不变", record)
        if status != "已签收":
            return _result(False, f"设备{code}尚未补交现场签收，不能确认交接", record)
        _sync(record, "已交接")
        record["结果说明"] = f"{group}已完成{code}交接"
        _set_device_state(device, "已交接")
        return _result(True, f"设备{code}交接完成", record)


# ── 追踪设备部署闸门 ──────────────────────────────────────────

def deployment_gate(device: dict[str, Any], group: str | None) -> tuple[bool, str]:
    """确认部署前检查：只有实际接走并已回传签收的一方可以部署。

    通用设备动作不带监测组身份，无法证明操作人属于哪一组，
    因此凡是有移交安排的设备都要求从监测移交视图按组确认部署。
    """
    device_id_value = int(device["id"])
    code = str(device.get("设备编号", ""))
    has_handover = bool(
        device.get("监测组")
        or device.get("交接状态")
        or any(_record_device_id(row) == device_id_value for row in _receipts())
    )
    if not has_handover:
        return True, ""
    holder = _active_receipt(device_id_value)
    if holder is None:
        return False, f"设备{code}还没有有效的交接回执，不能确认部署"
    holder_group = str(holder.get("监测组", ""))
    if holder.get("status") not in SIGNED_STATES:
        return False, f"设备{code}现场签收尚未传回，不能确认部署"
    if group is None:
        return False, f"设备{code}请从物种登记-监测移交视图按实际接走的监测组确认部署"
    if holder_group != group:
        return False, f"设备{code}由{holder_group}实际接走，{group}不能确认部署"
    return True, ""


def confirm_deployment(
    species_id: int,
    *,
    group: str,
    device_id: int | None = None,
    device_code: str | None = None,
) -> dict[str, Any]:
    """按已回传签收的回执确认部署；只允许实际接走的一方办理。"""
    species = store.find("species_register", species_id)
    if species is None:
        return _result(False, f"物种档案 {species_id} 不存在")
    species_name = str(species.get("物种名称", ""))

    with store.edit("monitoring_handover", "tracking_device") as records:
        receipts = records["monitoring_handover"]
        devices = records["tracking_device"]
        device = _resolve_device(devices, species_name, device_id, device_code)
        if device is None:
            return _result(False, "设备不属于该物种档案，不能确认部署")
        code = str(device.get("设备编号", ""))
        if device.get("status") == "已部署":
            return _result(True, f"重发请求：设备{code}已部署，结果不变")
        allowed, message = deployment_gate(device, group)
        if not allowed:
            return _result(False, message)
        if not device.get("部署日期"):
            device["部署日期"] = today_text()
        device["status"] = "已部署"
        device["pending"] = False
        device["abnormal"] = False
        _set_device_state(device, "已交接")
        holder = _active_receipt(int(device["id"]), species_name)
        if holder is not None:
            _sync(holder, "已交接")
            holder["结果说明"] = f"{group}已凭原现场签收确认{code}部署"
        return _result(True, f"设备{code}已部署，仅{group}可确认该部署", holder)


class MonitoringHandoverService(BaseModuleService):
    MODULE = "monitoring_handover"
    ENTITY = "交接回执"
    LIST_FIELDS = [
        "移交单号", "物种名称", "监测组", "设备编号", "设备记录ID",
        "验收单号", "接收人", "验收人", "验收时间", "办理渠道",
        "交接状态", "结果说明", "备注说明",
    ]
    REQUIRED_FIELDS = ["物种名称", "监测组", "设备编号", "验收单号"]
    STATUS_ORDER = STATUS_ORDER
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS = ["已驳回"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
            "status": "待核验",
            "pending": True,
            "abnormal": False,
        }
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["交接状态"] = "待核验"
        entry.setdefault("移交单号", f"HO-2026-{entry['id']:03d}")
        rows.append(entry)
        return entry, []
