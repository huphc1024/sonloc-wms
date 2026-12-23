from uuid import uuid4

import pytest
from sqlalchemy import text

from services.auth_service import generate_token


BASE = "/api/admin/prospects"


def _draft(**changes):
    return {
        "request_id": str(uuid4()),
        "name": "Kho Thủ Đức",
        "area": "TP HCM",
        "address": "Đường số 1, Thủ Đức",
        "latitude": 10.843,
        "longitude": 106.783,
        "status": "new",
        "needs": "warehouse",
        "notes": "Cần thêm kho\nHẹn tháng sau.",
        "follow_up_on": "2027-02-01",
        **changes,
    }


def test_save_retry_update_archive_and_replay(client, auth_headers):
    draft = _draft(name="  Kho Thủ Đức ")
    created = client.post(BASE, headers=auth_headers, json=draft)
    assert created.status_code == 201, created.json
    assert created.headers["Cache-Control"] == "no-store"
    row = created.json["prospect"]
    assert row["name"] == "Kho Thủ Đức" and row["version"] == 1
    assert row["follow_up_on"] == "2027-02-01"
    assert client.post(BASE, headers=auth_headers, json=draft).status_code == 200
    assert client.post(BASE, headers=auth_headers, json=dict(draft, latitude=10)).status_code == 409
    edit = {key: value for key, value in draft.items() if key != "request_id"}
    edit.update(version=1, status="archived", needs="both", notes="", follow_up_on=None)
    path = BASE + "/" + str(row["id"])
    updated = client.put(path, headers=auth_headers, json=edit)
    assert updated.status_code == 200, updated.json
    assert updated.json["prospect"]["version"] == 2
    assert client.put(path, headers=auth_headers, json=edit).status_code == 409
    replay = client.post(BASE, headers=auth_headers, json=draft)
    assert replay.status_code == 200 and replay.json["prospect"]["status"] == "archived"
    assert client.get(BASE, headers=auth_headers).json["total"] == 0
    results = client.get(BASE, headers=auth_headers, query_string={"status": "archived"}).json
    assert [item["id"] for item in results["prospects"]] == [row["id"]]
    assert results["areas"] == [row["area"]]
    assert client.put(BASE + "/9999999", headers=auth_headers, json=edit).status_code == 404


def test_search_literal_percent_area_status_and_paging(client, auth_headers):
    for draft in (_draft(), _draft(name="Kho 100%", area="Đồng Nai", address="Biên Hòa", status="follow_up"),
                  _draft(name="Kho An Phú", address="Đường số 1, Thủ Đức")):
        assert client.post(BASE, headers=auth_headers, json=draft).status_code == 201
    page = client.get(BASE, headers=auth_headers, query_string={"q": "  thủ đức ", "per_page": 1})
    assert page.json["total"] == 2 and page.json["prospects"][0]["name"] == "Kho An Phú"
    older = client.get(BASE, headers=auth_headers, query_string={"q": "thủ đức", "per_page": 1, "page": 2})
    assert older.json["total"] == 2 and older.json["prospects"][0]["name"] == "Kho Thủ Đức"
    exact = client.get(BASE, headers=auth_headers, query_string={"q": "%", "area": "Đồng Nai", "status": "follow_up"})
    assert exact.json["total"] == 1 and exact.json["prospects"][0]["name"] == "Kho 100%"


@pytest.mark.parametrize("changes", [
    {"latitude": 85.01}, {"longitude": -180.01}, {"latitude": True}, {"name": " "},
    {"notes": "invalid\0"}, {"area": "x" * 121}, {"follow_up_on": "2027-02-31"},
    {"follow_up_on": 1234567890}, {"status": "unknown"}, {"tenant": "beta"},
])
def test_invalid_prospect_never_persists(client, auth_headers, changes):
    result = client.post(BASE, headers=auth_headers, json=_draft(**changes))
    assert result.status_code == 400 and result.json == {"error": "validation_error"}
    assert client.get(BASE, headers=auth_headers).json["total"] == 0


def test_prospect_permission_and_operator_console(client, auth_headers, app, monkeypatch, _db_transaction):
    assert client.get(BASE).status_code == 401
    username = uuid4().hex
    uid = _db_transaction.scalar(text("""
        INSERT INTO users(username,password_hash,full_name,role,external_id)
        VALUES (:name,'unused',:name,'USER',gen_random_uuid()) RETURNING user_id
    """), {"name": username})
    headers = {"Authorization": "Bearer " + generate_token({
        "user_id": uid, "username": username, "role": "USER", "warehouse_id": None,
    })}
    assert client.get(BASE, headers=headers).status_code == 403
    _db_transaction.execute(text("INSERT INTO user_page_permissions(user_id,page_key) VALUES (:id,'prospect-survey')"),
                            {"id": uid})
    assert client.post(BASE, headers=headers, json=_draft()).status_code == 201
    assert client.get(BASE, headers=auth_headers).json["total"] == 1
    monkeypatch.setitem(app.config, "WMS_SAAS_DATABASE", "operator-test")
    assert client.get(BASE, headers=auth_headers).status_code == 404
    assert client.post(BASE, headers=headers, json=_draft()).status_code == 404
