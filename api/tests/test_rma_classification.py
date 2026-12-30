"""Physical receipts and stock safety for the RMA receiving form."""
import uuid

import bcrypt
import pytest
from sqlalchemy import text

from tests.test_receive_rma import _make_rma


@pytest.fixture
def case(_db_transaction):
    db = _db_transaction
    rma, item = _make_rma(db, qty_to_return=3)
    sid = rma["so_id"]
    line = db.execute(text("SELECT so_line_id FROM sales_order_lines WHERE so_id=:sid"), {"sid": sid}).scalar()
    db.execute(text("UPDATE bins SET bin_type='Quarantine' WHERE bin_id=2"))
    return f"/api/admin/sales-orders/{sid}", item, {
        "so_line_id": line, "receipt_key": str(uuid.uuid4()), "received_qty": 3, "good_qty": 2,
        "good_bin_id": 1, "quarantine_bin_id": 2, "quarantine_reason": "Seal broken",
    }


def operator(db, client, warehouse_id, grant=True, review=False):
    name = "qa-" + uuid.uuid4().hex[:8]
    password = uuid.uuid4().hex
    uid = db.execute(text("""
        INSERT INTO users (username, password_hash, full_name, role, warehouse_ids, external_id)
        VALUES (:name, :digest, :name, 'USER', ARRAY[:wid], gen_random_uuid()) RETURNING user_id
    """), {"name": name, "digest": bcrypt.hashpw(password.encode(), bcrypt.gensalt(4)).decode(),
           "wid": warehouse_id}).scalar()
    if grant:
        db.execute(text("INSERT INTO user_page_permissions (user_id,page_key) VALUES (:uid,'sales-orders')"),
                   {"uid": uid})
    if review:
        db.execute(text("INSERT INTO user_page_permissions (user_id,page_key) VALUES (:uid,'rma-discrepancy-resolve')"),
                   {"uid": uid})
    result = client.post("/api/auth/login", json={"username": name, "password": password})
    return {"Authorization": "Bearer " + result.get_json()["token"]}


def stock(db, item):
    return db.execute(text("""
        SELECT bin_id, quantity_on_hand, quantity_allocated
          FROM inventory WHERE item_id=:item ORDER BY bin_id
    """), {"item": item}).all()


def test_shortage_review_closes_only_missing_units(client, case, _db_transaction):
    db = _db_transaction
    path, item, receipt = case
    reporter = operator(db, client, 1, review=True)
    reviewer = operator(db, client, 1, review=True)
    wrong_warehouse = operator(db, client, 2, review=True)
    base = path + "/rma-discrepancies"
    form = {"so_line_id": receipt["so_line_id"], "request_id": str(uuid.uuid4()),
            "kind": "short", "quantity": 1, "note": "Only two delivered"}
    part = {**receipt, "received_qty": 2, "good_qty": 2}
    assert client.post(path + "/receive-return", headers=reporter, json=part).status_code == 200
    recorded = client.post(base, headers=reporter, json=form)
    assert recorded.status_code == 201, recorded.json
    resolution = f"{base}/{recorded.json['discrepancy_id']}/review"
    review = {"decision": "close_short", "note": "Confirmed with shipping contact"}
    assert client.post(resolution, headers=reporter, json=review).status_code == 403
    assert client.post(resolution, headers=wrong_warehouse, json=review).status_code == 404
    result = client.post(resolution, headers=reviewer, json=review)
    assert result.status_code == 200, result.json
    detail = client.get(path, headers=reviewer).json
    assert detail["sales_order"]["status"] == "CLOSED"
    assert detail["lines"][0]["rma_short_closed_qty"] == 1
    assert stock(db, item) == [(1, 2, 0)]


def test_split_history_replay_and_putaway(client, auth_headers, case, _db_transaction):
    db = _db_transaction
    path, item, body = case
    headers = operator(db, client, 1)
    info = client.get(path, headers=headers).get_json()["rma_receiving"]
    assert info["can_receive"] and info["warehouse_id"] == 1
    assert 1 in {b["bin_id"] for b in info["good_bins"]}
    assert [b["bin_id"] for b in info["quarantine_bins"]] == [2]
    assert client.get("/api/admin/bins", headers=headers).status_code == 403

    url = path + "/receive-return"
    response = client.post(url, headers=headers, json=body)
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["status"] == "RECEIVED"
    assert client.post(url, headers=headers, json=body).get_json() == response.get_json()
    assert client.post(url, headers=headers, json={**body, "good_qty": 1}).status_code == 409
    assert stock(db, item) == [(1, 2, 0), (2, 1, 0)]
    detail = client.get(path, headers=headers).get_json()
    assert not detail["rma_receiving"]["can_receive"]
    assert detail["lines"][0]["quantity_received"] == 3
    history = detail["rma_receipts"]
    assert [r["receipt_id"] for r in history] == response.get_json()["receipt_ids"]
    assert [(r["quantity"], r["disposition"], r["reason"]) for r in history] == [
        (2, "good", None), (1, "quarantine", "Seal broken")]
    assert all(r["received_at"] and r["received_by"].startswith("qa-") and r["bin_code"] for r in history)
    events = db.execute(text("""
        SELECT event_version, aggregate_id, payload->'lines'->0->>'quantity_received'
          FROM integration_events WHERE event_type='return.received' ORDER BY event_id
    """)).all()
    assert events == [(1, history[0]["receipt_id"], "2"), (1, history[1]["receipt_id"], "1")]
    audits = db.execute(text("""
        SELECT details->>'receipt_key', details->>'disposition' FROM audit_log
         WHERE action_type='RETURN_RECEIVE' ORDER BY log_id
    """)).all()
    assert audits == [(body["receipt_key"], "good"), (body["receipt_key"], "quarantine")]

    def available():
        rows = client.get("/api/admin/inventory?warehouse_id=1", headers=auth_headers).get_json()["inventory"]
        return sum(r["quantity_available"] for r in rows if r["item_id"] == item)

    assert available() == 0
    move = {"item_id": item, "from_bin_id": 1, "to_bin_id": 3, "quantity": 2}
    assert client.post("/api/putaway/confirm", headers=headers, json=move).status_code == 200
    assert available() == 2
    release = {**move, "from_bin_id": 2, "quantity": 1}
    assert client.post("/api/putaway/confirm", headers=headers, json=release).status_code == 400
    assert client.post("/api/transfers/move", headers=headers, json=release).status_code == 403
    assert available() == 2


def test_partial_default_quarantine_and_replay_original_status(client, auth_headers, case, _db_transaction):
    path, item, body = case
    url = path + "/receive-return"
    first = {k: v for k, v in body.items() if k not in ("good_qty", "good_bin_id")}
    first["received_qty"] = 1
    partial = client.post(url, headers=auth_headers, json=first).get_json()
    assert partial["status"] == "PARTIALLY_RECEIVED"
    assert client.post(url, headers=auth_headers, json={**body, "receipt_key": str(uuid.uuid4())}).status_code == 409
    last = {"so_line_id": body["so_line_id"], "receipt_key": str(uuid.uuid4()),
            "received_qty": 2, "good_qty": 2, "good_bin_id": 1}
    assert client.post(url, headers=auth_headers, json=last).get_json()["status"] == "RECEIVED"
    assert client.post(url, headers=auth_headers, json=first).get_json() == partial
    assert stock(_db_transaction, item) == [(1, 2, 0), (2, 1, 0)]


def test_out_of_scope_void_and_invalid_bins(client, auth_headers, case, _db_transaction):
    db = _db_transaction
    path, item, body = case
    url = path + "/receive-return"
    for headers in (operator(db, client, 2), operator(db, client, 1, grant=False)):
        assert client.get(path, headers=headers).status_code == 403
        assert client.post(url, headers=headers, json=body).status_code == 403
    db.execute(text("UPDATE bins SET is_active=false WHERE bin_id=16"))
    db.execute(text("UPDATE bins SET warehouse_id=2, bin_type='Staging' WHERE bin_id=4"))
    for delta in ({"good_bin_id": 2}, {"good_bin_id": 3}, {"good_bin_id": 4}, {"good_bin_id": 16},
                  {"received_qty": -1}, {"good_qty": 1.25}, {"good_qty": True}, {"good_qty": 4},
                  {"quarantine_reason": " "}, {"quarantine_bin_id": None}, {"receipt_key": "invalid"},
                  {"so_line_id": body["so_line_id"] + 1}, {"item_id": item}, {"warehouse_id": 2}):
        assert client.post(url, headers=auth_headers, json={**body, **delta}).status_code == 400, delta
    legacy = {"item_id": item, "bin_id": 4, "warehouse_id": 2, "quantity": 1}
    assert client.post(url, headers=auth_headers, json=legacy).status_code == 400
    assert client.post(path + "/void-return", headers=auth_headers, json={}).status_code == 200
    assert not client.get(path, headers=auth_headers).get_json()["rma_receiving"]["can_receive"]
    assert client.post(url, headers=auth_headers, json=body).status_code == 409
    assert client.post(url, headers=auth_headers, json={**legacy, "warehouse_id": 1, "bin_id": 1}).status_code == 409
    assert not stock(db, item)


def test_duplicate_sku_and_legacy_key(client, auth_headers, case, _db_transaction):
    db = _db_transaction
    path, item, body = case
    url = path + "/receive-return"
    lid = db.execute(text("""
        INSERT INTO sales_order_lines (so_id,item_id,line_number,quantity_ordered)
        SELECT so_id,item_id,2,1 FROM sales_order_lines WHERE so_line_id=:lid RETURNING so_line_id
    """), {"lid": body["so_line_id"]}).scalar()
    old = {"item_id": item, "quantity": 1, "warehouse_id": 1, "bin_id": 1,
           "idempotency_key": str(uuid.uuid4())}
    assert client.post(url, headers=auth_headers, json=old).status_code == 400
    old["so_line_id"] = lid
    first = client.post(url, headers=auth_headers, json=old)
    assert first.get_json()["status"] == "PARTIALLY_RECEIVED"
    assert client.post(url, headers=auth_headers, json=old).get_json() == first.get_json()
    assert client.post(url, headers=auth_headers, json={**old, "notes": "changed"}).status_code == 409
    assert client.post(url, headers=auth_headers, json=body).get_json()["status"] == "RECEIVED"
    assert stock(db, item) == [(1, 3, 0), (2, 1, 0)]


def test_legacy_history_scopes_old_warehouse_and_keeps_unclassified(client, auth_headers, case, _db_transaction):
    db = _db_transaction
    path, item, body = case
    key = str(uuid.uuid4())
    db.execute(text("UPDATE bins SET warehouse_id=2 WHERE bin_id=4"))
    rid = db.execute(text("""
        INSERT INTO item_receipts (so_id, so_line_id, item_id, quantity_received, bin_id,
                                   warehouse_id, received_by, notes, external_id)
        SELECT so_id, so_line_id, item_id, 1, 4, 2, 'admin', 'old note', :key
          FROM sales_order_lines WHERE so_line_id=:lid RETURNING receipt_id
    """), {"lid": body["so_line_id"], "key": key}).scalar()
    headers = operator(db, client, 1)
    assert client.get(path, headers=headers).get_json()["rma_receipts"] == []
    history = client.get(path, headers=auth_headers).get_json()["rma_receipts"]
    assert len(history) == 1 and history[0]["receipt_id"] == rid
    assert history[0]["disposition"] is None and history[0]["reason"] is None
    old = {"item_id": item, "quantity": 1, "warehouse_id": 2, "bin_id": 4,
           "notes": "old note", "idempotency_key": key}
    assert client.post(path + "/receive-return", headers=auth_headers, json=old).get_json()["receipt_id"] == rid
    assert not stock(db, item)


def test_second_group_failure_rolls_everything_back(client, auth_headers, case, _db_transaction, monkeypatch):
    from services import sales_order_service as service
    db = _db_transaction
    path, item, body = case
    real_emit = service.emit_event

    def fail_second(*args, **kwargs):
        if kwargs["payload"]["lines"][0]["quantity_received"] == 1:
            raise ValueError("second event unavailable")
        return real_emit(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(service, "emit_event", fail_second)
        response = client.post(path + "/receive-return", headers=auth_headers, json=body)
        assert response.get_json()["error"] == "second event unavailable"
    assert not stock(db, item)
    assert db.execute(text("SELECT count(*) FROM rma_receipt_requests")).scalar() == 0
    assert db.execute(text("SELECT count(*) FROM audit_log WHERE action_type='RETURN_RECEIVE'")).scalar() == 0
    assert db.execute(text("SELECT count(*) FROM integration_events WHERE event_type='return.received'")).scalar() == 0
    detail = client.get(path, headers=auth_headers).get_json()
    assert not detail["rma_receipts"] and detail["lines"][0]["quantity_received"] == 0
    assert detail["sales_order"]["status"] == "OPEN"
    assert client.post(path + "/receive-return", headers=auth_headers, json=body).status_code == 200


def test_putaway_rejects_cross_warehouse(client, auth_headers, case, _db_transaction):
    path, item, body = case
    assert client.post(path + "/receive-return", headers=auth_headers, json=body).status_code == 200
    _db_transaction.execute(text("UPDATE bins SET warehouse_id=2 WHERE bin_id=4"))
    response = client.post("/api/putaway/confirm", headers=auth_headers,
                           json={"item_id": item, "from_bin_id": 1, "to_bin_id": 4, "quantity": 1})
    assert response.status_code == 400
    assert stock(_db_transaction, item) == [(1, 2, 0), (2, 1, 0)]
