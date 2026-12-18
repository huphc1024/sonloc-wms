"""M22 destination receipt contract against the isolated PostgreSQL test database."""
import uuid

import pytest

from _polling_helpers import insert_token, poll
from services import transfer_receipts
from services.events_schema_registry import get_validator
from tests.test_to_submit_approve_reject import (
    _ensure_dest_staging_bin, _login, _query, _seed_user, _set_inventory,
)


def staff(client, warehouse, resolve=False):
    username = _seed_user()
    _query("UPDATE users SET warehouse_ids=ARRAY[%s] WHERE username=%s", (warehouse, username))
    for page in ["transfer-orders"] + (["transfer-receipt-resolve"] if resolve else []):
        _query("INSERT INTO user_page_permissions (user_id, page_key) "
               "SELECT user_id, %s FROM users WHERE username=%s", (page, username))
    return _login(client, username)


def stock():
    return _query("""
        SELECT warehouse_id, bin_type, sum(quantity_on_hand), sum(quantity_allocated)
          FROM inventory JOIN bins USING (bin_id, warehouse_id)
         WHERE item_id=1 GROUP BY warehouse_id, bin_type ORDER BY warehouse_id, bin_type
    """)


M22_EVENTS = ["inventorytransfer.dispatched", "inventorytransfer.received", "inventorytransfer.closed"]


def transfer_events():
    return _query("""
        SELECT event_type, event_version, aggregate_type, aggregate_id, aggregate_external_id::text,
               warehouse_id, source_txn_id, payload
          FROM integration_events WHERE event_type = ANY(%s) ORDER BY event_id
    """, (M22_EVENTS + ["inventorytransfer.completed"],))


def delivery(lid, good=0, damaged=0, extra=0, close=False):
    return {"receipt_key": str(uuid.uuid4()), "close_short": close,
            "lines": [{"to_line_id": lid, "good_qty": good, "damaged_qty": damaged, "excess_qty": extra}]}


def approved(client, admin, picked=5):
    _set_inventory(1, 1, on_hand=8, allocated=0, bin_id=3)
    _ensure_dest_staging_bin(2)
    source = staff(client, 1)
    dest = staff(client, 2)
    sku = _query("SELECT sku FROM items WHERE item_id=1")[0][0]
    resp = client.post("/api/admin/transfer-orders/import", headers=source, json={
        "source_warehouse_code": "APT-LAB", "destination_warehouse_code": "VIRTUAL",
        "records": [{"sku": sku, "quantity": 5}],
    })
    assert resp.status_code == 201, resp.get_json()
    tid = resp.get_json()["to_id"]
    path = f"/api/admin/transfer-orders/{tid}"
    batch = client.post(path + "/start-picking", headers=source)
    assert batch.status_code == 201
    task, lid, barcode = _query("SELECT pick_task_id, to_line_id, upc FROM pick_tasks JOIN items USING(item_id) "
                                "WHERE batch_id=%s", (batch.get_json()["batch_id"],))[0]
    if picked < 5:
        result = client.post("/api/picking/short", headers=source,
                             json={"pick_task_id": task, "quantity_available": picked})
    else:
        result = client.post("/api/picking/confirm", headers=source, json={
            "pick_task_id": task, "quantity_picked": picked, "scanned_barcode": barcode})
    assert result.status_code == 200, result.get_json()
    assert stock() == [(1, "Pickable", 8, 5)]
    submit_path = f"/api/admin/picker/transfer-orders/{tid}/submit"
    submit = client.post(submit_path, headers=admin)
    assert client.post(submit_path, headers=admin).status_code == 422
    aid = submit.get_json()["to_approval_id"]
    approve = f"{path}/approvals/{aid}/approve"
    assert client.post(approve, headers=dest).status_code == 403
    assert client.post(approve, headers=source).status_code == 200
    assert stock() == [(1, "Pickable", 8, 5)]
    assert not _query("SELECT 1 FROM integration_events WHERE event_type='inventorytransfer.completed'")
    if picked < 5:
        assert client.post(path + "/dispatch", headers=source, json={}).status_code == 409
        assert client.post(f"{path}/lines/{lid}/short-close", headers=source).status_code == 200
        assert stock() == [(1, "Pickable", 8, picked)]
    return path, lid, source, dest


def test_dispatch_partial_replay_and_close(client, auth_headers, monkeypatch):
    monkeypatch.setenv("SENTRY_VALIDATE_EVENT_SCHEMAS", "1")
    path, lid, src, dst = approved(client, auth_headers, picked=3)
    def get():
        return client.get(path, headers=dst).get_json()

    def post(body):
        return client.post(path + "/receive", headers=dst, json=body)

    info = get()["transfer_order"]
    assert (info["receipt_mode"], info["receipt_phase"]) == ("partial", "awaiting_dispatch")
    assert not info["can_dispatch"] and not info["can_receive"]
    assert client.get(path, headers=src).get_json()["transfer_order"]["can_dispatch"]
    assert client.post(path + "/dispatch", headers=dst, json={}).status_code == 403
    one = delivery(lid, good=1)
    assert post(one).status_code == 409
    for _ in range(2):
        assert client.post(path + "/dispatch", headers=src, json={}).status_code == 200
    assert stock() == [(1, "Pickable", 5, 0)]
    assert get()["lines"][0]["remaining_qty"] == 3
    assert client.post(path + "/receive", headers=src, json=one).status_code == 403
    for invalid in ({}, delivery(lid, -1), delivery(lid, 1.2), delivery(lid, True),
                    delivery(lid + 1, 1), {**one, "lines": one["lines"] * 2}):
        assert post(invalid).status_code == 422
    assert post(one).get_json() == post(one).get_json() == {"status": "APPROVED"}
    assert post({**one, "close_short": True}).status_code == 409
    assert get()["transfer_order"]["receipt_phase"] == "partially_received"
    assert get()["lines"][0]["remaining_qty"] == 2
    assert post(delivery(lid, good=3)).status_code == 409
    two = delivery(lid, good=2)
    assert post(two).get_json() == post(two).get_json() == {"status": "CLOSED"}
    assert post(one).get_json() == {"status": "APPROVED"}
    assert get()["transfer_order"]["receipt_phase"] == "closed"
    assert stock() == [(1, "Pickable", 5, 0), (2, "Staging", 3, 0)]
    events = transfer_events()
    assert [event[0] for event in events] == [M22_EVENTS[0], M22_EVENTS[1], M22_EVENTS[1], M22_EVENTS[2]]
    external_id, = _query("SELECT external_id::text FROM transfer_orders WHERE to_id=%s", (info["to_id"],))[0]
    item_external_id, = _query("SELECT external_id::text FROM items WHERE item_id=1")[0]
    assert len({event[6] for event in events}) == 4
    for kind, version, aggregate_type, aggregate_id, external, warehouse, _, payload in events:
        assert (version, aggregate_type, aggregate_id, external, warehouse) == (
            1, "inventory_transfer", info["to_id"], external_id, 2,
        )
        assert (payload["from_warehouse_id"], payload["to_warehouse_id"]) == (1, 2)
        assert payload["occurred_at"].endswith("Z")
        get_validator(kind, version).validate(payload)
    identity = {"to_line_id": lid, "item_external_id": item_external_id}
    assert events[0][-1]["lines"] == [{**identity, "dispatched_qty": 3}]
    assert [event[-1]["lines"] for event in events[1:3]] == [
        [{**identity, "good_qty": qty, "damaged_qty": 0, "excess_qty": 0, "short_qty": 0}] for qty in (1, 2)
    ]
    assert [event[-1]["receipt_id"] for event in events[1:3]] == [
        row[0] for row in _query("SELECT receipt_id FROM transfer_receipts ORDER BY receipt_id")
    ]
    assert events[-1][-1]["lines"] == [{
        **identity, "dispatched_qty": 3, "received_good_qty": 3, "received_damaged_qty": 0,
        "written_off_qty": 0, "accepted_excess_qty": 0,
    }]
    _query("UPDATE integration_events SET visible_at=now()-interval '5 seconds'")
    for scoped_warehouse, scoped_types, expected in (
        (2, M22_EVENTS, [event[0] for event in events]),
        (1, M22_EVENTS, []),
        (2, ["inventorytransfer.completed"], []),
    ):
        token = str(uuid.uuid4())
        insert_token(token, warehouse_ids=[scoped_warehouse], event_types=scoped_types)
        response = poll(client, token, after=0)
        assert response.status_code == 200
        assert [event["event_type"] for event in response.get_json()["events"]] == expected
    assert _query("SELECT action_type, count(*) FROM audit_log WHERE entity_type='TO' AND entity_id=%s "
                  "GROUP BY action_type ORDER BY action_type", (info["to_id"],)) == [
                      ("TO_CLOSED", 1), ("TO_CREATED", 1), ("TO_DISPATCHED", 1),
                      ("TO_RECEIVED", 2), ("TO_SUBMITTED", 1)]
    rows = client.get("/api/admin/inventory?warehouse_id=2", headers=auth_headers).get_json()["inventory"]
    assert [r["quantity_available"] for r in rows if r["item_id"] == 1] == [0]
    sku = _query("SELECT sku FROM items WHERE item_id=1")[0][0]
    reverse = client.post("/api/admin/transfer-orders/import", headers=dst, json={
        "source_warehouse_code": "VIRTUAL", "destination_warehouse_code": "APT-LAB",
        "records": [{"sku": sku, "quantity": 1}],
    })
    assert reverse.get_json()["shortages"][0]["committed_qty"] == 0
    staging = _ensure_dest_staging_bin(2)
    pickable = _query("""
        INSERT INTO bins (zone_id, warehouse_id, bin_code, bin_barcode, bin_type, external_id)
        SELECT zone_id, 2, 'QA-P', 'QA-P', 'Pickable', gen_random_uuid()
          FROM bins WHERE bin_id=%s RETURNING bin_id
    """, (staging,))[0][0]
    moved = client.post("/api/transfers/move", headers=dst, json={
        "item_id": 1, "from_bin_id": staging, "to_bin_id": pickable, "quantity": 3})
    assert moved.status_code == 200, moved.get_json()
    rows = client.get("/api/admin/inventory?warehouse_id=2", headers=auth_headers).get_json()["inventory"]
    assert sum(r["quantity_available"] for r in rows if r["item_id"] == 1) == 3


@pytest.mark.parametrize("decision,extra", [("accept_extra", 2), ("reject_extra", 0)])
def test_damage_excess_rollback_and_separation(client, auth_headers, decision, extra):
    path, lid, src, dst = approved(client, auth_headers)
    assert client.post(path + "/dispatch", headers=src, json={}).status_code == 200
    claimant = staff(client, 2, resolve=True)
    manager = staff(client, 2, resolve=True)
    source_manager = staff(client, 1, resolve=True)
    body = delivery(lid, good=4, damaged=1, extra=2)
    assert client.post(path + "/receive", headers=claimant, json=body).status_code == 409
    assert stock() == [(1, "Pickable", 3, 0)]
    assert [event[0] for event in transfer_events()] == [M22_EVENTS[0]]
    _query("""INSERT INTO bins (zone_id, warehouse_id, bin_code, bin_barcode, bin_type, external_id)
              SELECT zone_id, 2, 'QA-Q', 'QA-Q', 'Quarantine', gen_random_uuid()
                FROM bins WHERE warehouse_id=2 LIMIT 1""")
    assert client.post(path + "/receive", headers=claimant, json=body).status_code == 200
    assert stock() == [(1, "Pickable", 3, 0), (2, "Quarantine", 1, 0), (2, "Staging", 4, 0)]
    view = client.get(path, headers=claimant).get_json()
    assert view["transfer_order"]["receipt_phase"] == "pending_exception"
    assert not any(e["can_resolve"] for e in view["receipt_exceptions"])
    assert view["lines"][0]["received_damaged_qty"] == 1
    errors = client.get(path, headers=manager).get_json()["receipt_exceptions"]
    assert {e["kind"] for e in errors if e["can_resolve"]} == {"damaged", "over"}
    for i, exc in enumerate(errors):
        url = f"{path}/receipt-exceptions/{exc['exception_id']}/resolve"
        resolution = decision if exc["kind"] == "over" else "keep_quarantined"
        data = {"resolution": resolution, "reason": "Source document QA-17"}
        for denied in (claimant, dst, src, source_manager, auth_headers):
            assert client.post(url, headers=denied, json=data).status_code == 403
        assert client.post(url, headers=manager, json={**data, "reason": " "}).status_code == 422
        assert client.post(url, headers=manager, json={**data, "resolution": "write_off"}).status_code == 422
        assert client.post(url, headers=manager, json=data).get_json()["status"] == ("CLOSED" if i else "APPROVED")
        assert client.post(url, headers=manager, json=data).status_code == 409
    assert stock() == [(1, "Pickable", 3, 0), (2, "Quarantine", 1, 0), (2, "Staging", 4 + extra, 0)]
    events = transfer_events()
    assert [event[0] for event in events] == M22_EVENTS
    received, closed = [event[-1]["lines"][0] for event in events[1:]]
    assert (received["damaged_qty"], received["excess_qty"]) == (1, 2)
    assert (closed["dispatched_qty"], closed["received_damaged_qty"], closed["accepted_excess_qty"]) == (5, 1, extra)


@pytest.mark.parametrize("decision", ["write_off", "keep_waiting"])
def test_short_final_count(client, auth_headers, decision):
    path, lid, src, dst = approved(client, auth_headers)
    assert client.post(path + "/dispatch", headers=src, json={}).status_code == 200
    manager = staff(client, 2, resolve=True)
    assert client.post(path + "/receive", headers=dst, json=delivery(lid, good=2)).status_code == 200
    assert not client.get(path, headers=dst).get_json()["receipt_exceptions"]
    close = {"receipt_key": str(uuid.uuid4()), "close_short": True, "lines": []}
    assert client.post(path + "/receive", headers=dst, json=close).status_code == 200
    later = delivery(lid, good=3)
    assert client.post(path + "/receive", headers=dst, json=later).status_code == 409
    exc, = client.get(path, headers=manager).get_json()["receipt_exceptions"]
    assert (exc["kind"], exc["quantity"]) == ("short", 3)
    url = f"{path}/receipt-exceptions/{exc['exception_id']}/resolve"
    result = client.post(url, headers=manager, json={"resolution": decision, "reason": "QA-17"})
    if decision == "keep_waiting":
        assert result.get_json()["status"] == "APPROVED"
        assert client.get(path, headers=dst).get_json()["transfer_order"]["can_receive"]
        result = client.post(path + "/receive", headers=dst, json=later)
    assert result.get_json()["status"] == "CLOSED"
    assert client.get(path, headers=dst).get_json()["lines"][0]["remaining_qty"] == 0
    assert stock()[-1] == (2, "Staging", 2 if decision == "write_off" else 5, 0)
    events = transfer_events()
    assert [event[0] for event in events] == (
        [M22_EVENTS[0]] + [M22_EVENTS[1]] * (2 if decision == "write_off" else 3) + [M22_EVENTS[2]]
    )
    assert events[2][-1]["lines"][0]["short_qty"] == 3
    assert events[-1][-1]["lines"][0]["written_off_qty"] == (3 if decision == "write_off" else 0)


def test_underfunded_dispatch_is_atomic(client, auth_headers):
    path, _, src, dst = approved(client, auth_headers)
    _query("UPDATE inventory SET quantity_allocated=4 WHERE warehouse_id=1 AND item_id=1")
    assert client.post(path + "/dispatch", headers=src, json={}).status_code == 409
    assert stock() == [(1, "Pickable", 8, 4)]
    detail = client.get(path, headers=dst).get_json()
    assert detail["transfer_order"]["receipt_phase"] == "awaiting_dispatch"
    assert detail["lines"][0]["remaining_qty"] == 0
    assert not _query("SELECT 1 FROM audit_log WHERE action_type='TO_DISPATCHED'")
    assert not transfer_events()


def test_receipt_and_outbox_roll_back_together(client, auth_headers, monkeypatch):
    path, lid, src, dst = approved(client, auth_headers, picked=3)
    assert client.post(path + "/dispatch", headers=src, json={}).status_code == 200
    body = delivery(lid, good=3)
    publish = transfer_receipts.publish

    def fail_closure(db, header, milestone, lines, **kwargs):
        publish(db, header, milestone, lines, **kwargs)
        if milestone == "closed":
            raise transfer_receipts.ReceiptError("test_rollback")

    with monkeypatch.context() as patch:
        patch.setattr(transfer_receipts, "publish", fail_closure)
        assert client.post(path + "/receive", headers=dst, json=body).status_code == 409
    assert stock() == [(1, "Pickable", 5, 0)]
    assert [event[0] for event in transfer_events()] == [M22_EVENTS[0]]
    assert not _query("SELECT 1 FROM transfer_receipts")
    assert client.post(path + "/receive", headers=dst, json=body).get_json() == {"status": "CLOSED"}
    assert [event[0] for event in transfer_events()] == M22_EVENTS


def test_in_progress_legacy_approval_moves_only_new_delta(client, auth_headers):
    from tests.test_to_submit_approve_reject import _seed_to, _seed_to_line

    tid = _seed_to(status="PARTIALLY_PICKED")
    _seed_to_line(tid, committed=5, picked=5, approved=2, status="PICKED")
    _set_inventory(1, 1, on_hand=11, allocated=3)
    _set_inventory(1, 2, on_hand=2, bin_id=_ensure_dest_staging_bin(2))
    submit = client.post(f"/api/admin/picker/transfer-orders/{tid}/submit", headers=auth_headers)
    aid = submit.get_json()["to_approval_id"]
    path = f"/api/admin/transfer-orders/{tid}"
    result = client.post(f"{path}/approvals/{aid}/approve", headers=staff(client, 1))
    assert result.get_json()["awaiting_receipt"]
    assert client.post(path + "/receive", headers=staff(client, 2), json={}).status_code == 200
    assert stock() == [(1, "Staging", 8, 0), (2, "Staging", 5, 0)]
    assert _query("SELECT event_version, payload->'lines'->0->>'quantity' FROM integration_events "
                  "WHERE event_type='inventorytransfer.completed' AND aggregate_id=%s", (aid,)) == [(1, "3")]
