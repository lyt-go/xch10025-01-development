"""监测移交场景测试：同一台设备只能由一个监测组正式接走。"""
from __future__ import annotations

import os
import tempfile

import pytest

os.environ["WORKBENCH_DB"] = os.path.join(tempfile.mkdtemp(), "handover.sqlite3")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture()
def client() -> TestClient:
    from app.store import store

    store.path = __import__("pathlib").Path(os.environ["WORKBENCH_DB"])
    with store.connect() as db, db:
        db.execute("DELETE FROM modules")
    store.__init__()
    return TestClient(app)


def impact(client: TestClient, species_id: int = 1) -> dict:
    response = client.get(f"/api/species_register/{species_id}/handover-impact")
    assert response.status_code == 200
    return response.json()


def receipt_for(impact_payload: dict, group: str, record_id: int) -> dict:
    for group_payload in impact_payload["groups"]:
        if group_payload["group"] == group:
            for device in group_payload["planned_devices"]:
                if device["record_id"] == record_id:
                    return device
    raise AssertionError(f"{group} 计划中没有设备 {record_id}")


def act(client: TestClient, action: str, **payload) -> dict:
    response = client.post("/api/species_register/1/handover-actions", json={"action": action, **payload})
    assert response.status_code == 200, response.text
    return response.json()


def test_impact_splits_devices_per_group_and_excludes_other_species():
    client = TestClient(app)
    payload = impact(client)

    jia = receipt_for(payload, "甲组", 9)
    yi = receipt_for(payload, "乙组", 10)
    assert jia["设备编号"] == "E6" and jia["claimable"] is True
    assert yi["设备编号"] == "E7" and yi["verify_required"] is True
    assert yi["claimable"] is False

    planned_codes = {device["record_id"] for group in payload["groups"] for device in group["planned_devices"]}
    assert 9 in planned_codes and 10 in planned_codes
    assert 11 not in planned_codes and 12 not in planned_codes

    excluded = {item["record_id"] for item in payload["excluded_same_code"]}
    assert excluded == {11, 12}
    assert payload["deployment_check"]["species_name"] == "藏羚羊"


def test_only_actual_holder_can_deploy_after_signoff(client):
    # 甲组核准 + 手持端签出，签收尚未回传。
    claim = act(client, "接领", group="甲组", device_id=9, form_no="JC-A-001", actor="张凤龙")
    assert claim["ok"] is True
    signoff = act(client, "签出", group="甲组", device_id=9, receipt_no=claim["receipt"]["移交单号"])
    assert signoff["ok"] is True and signoff["receipt"]["status"] == "已签出"

    # 签收未回传前，乙组用另一张未核销验收单尝试 E6：拒绝，不产生可部署回执。
    attempt = act(client, "接领", group="乙组", device_id=9, form_no="JC-B-999", actor="李雪茹")
    assert attempt["ok"] is False
    assert attempt["receipt"]["status"] == "已驳回"
    payload = impact(client)
    assert receipt_for(payload, "乙组", 9)["deployable"] is False
    assert receipt_for(payload, "乙组", 9)["deployment_token"] == ""
    assert receipt_for(payload, "乙组", 9)["held_by"] == "甲组"

    # 甲组补交原现场签收后仍按原安排办完，不重新交接；乙组仍不能部署 E6。
    submit = act(client, "补交签收", group="甲组", device_id=9, form_no="JC-A-001", actor="张凤龙")
    assert submit["ok"] is True and submit["receipt"]["status"] == "已签收"

    yi_deploy = act(client, "确认部署", group="乙组", device_id=9)
    assert yi_deploy["ok"] is False

    jia_deploy = act(client, "确认部署", group="甲组", device_id=9)
    assert jia_deploy["ok"] is True

    # 重发办理请求：设备仍只由实际接走的甲组持有，两端结果不变。
    again = act(client, "接领", group="乙组", device_id=9, form_no="JC-B-999", actor="李雪茹")
    assert again["ok"] is False
    jia_again = act(client, "接领", group="甲组", device_id=9, form_no="JC-A-001", actor="张凤龙")
    assert jia_again["ok"] is True
    jia_redeploy = act(client, "确认部署", group="甲组", device_id=9)
    assert jia_redeploy["ok"] is True

    # 回查清单：两组各自的申请、验收与实际办理结果都保留。
    final = impact(client)
    shou = receipt_for(final, "乙组", 10)
    assert shou["receipt"]["status"] == "待核验"
    assert receipt_for(final, "乙组", 9)["attempts"]
    assert receipt_for(final, "甲组", 9)["deployment_token"] == ""
    assert any(
        item["设备编号"] == "E6" and item["holder"] == "甲组" and item["other_group"] == "乙组"
        and item["other_group_next_device"] == "E7"
        for item in final["handover_summary"]
    )


def test_losing_group_must_verify_arranged_device_before_effective_handover(client):
    # 甲组先接走 E6。
    act(client, "接领", group="甲组", device_id=9, form_no="JC-A-001", actor="张凤龙")

    # 乙组不能拿 E6；下一步设备指向 E7。
    lost = act(client, "接领", group="乙组", device_id=9, form_no="JC-B-001", actor="李雪茹")
    assert lost["ok"] is False and "E7" in lost["message"]

    # 核验前直接接领 E7：拒绝，没有有效交接。
    before = act(client, "接领", group="乙组", device_id=10, form_no="JC-B-001", actor="李雪茹")
    assert before["ok"] is False
    assert "核验" in before["message"]

    verify = act(client, "核验", group="乙组", device_id=10, actor="李雪茹")
    assert verify["ok"] is True
    after = act(client, "接领", group="乙组", device_id=10, form_no="JC-B-001", actor="李雪茹")
    assert after["ok"] is True

    sign = act(client, "签出", group="乙组", device_id=10, receipt_no=after["receipt"]["移交单号"])
    assert sign["ok"] is True
    submit = act(client, "补交签收", group="乙组", device_id=10, form_no="JC-B-001")
    assert submit["ok"] is True
    deployed = act(client, "确认部署", group="乙组", device_id=10)
    assert deployed["ok"] is True

    # 另一物种的同名设备不能被当成藏羚羊的 E6/E7。
    wrong = act(client, "接领", group="甲组", device_id=11, form_no="JC-A-777", actor="张凤龙")
    assert wrong["ok"] is False
    assert "不属于该物种档案" in wrong["message"]


def test_generic_deploy_action_requires_actual_holder_group(client):
    act(client, "接领", group="甲组", device_id=9, form_no="JC-A-002", actor="张凤龙")
    act(client, "签出", group="甲组", device_id=9)
    act(client, "补交签收", group="甲组", device_id=9, form_no="JC-A-002")

    # 通用设备动作不带监测组：不能替别人确认部署。
    anonymous = client.post("/api/tracking_device/9/actions", json={"action": "确认部署"})
    assert anonymous.json()["ok"] is False

    # 乙组冒用通用动作：仍然是拒绝。
    spoof = client.post("/api/tracking_device/9/actions", json={"action": "确认部署", "group": "乙组"})
    assert spoof.json()["ok"] is False
    assert "甲组" in spoof.json()["message"]

    # 实际接走的甲组可以确认部署。
    holder = client.post("/api/tracking_device/9/actions", json={"action": "确认部署", "group": "甲组"})
    assert holder.json()["ok"] is True
    assert holder.json()["entry"]["status"] == "已部署"
