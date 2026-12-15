import uuid

import bcrypt
import pytest

from db_test_context import get_raw_connection


def _query_val(sql, params=None):
    conn = get_raw_connection()
    cur = conn.cursor()
    cur.execute(sql, params or ())
    row = cur.fetchone()
    cur.close()
    return row[0] if row else None


def _query_one(sql, params=None):
    conn = get_raw_connection()
    cur = conn.cursor()
    cur.execute(sql, params or ())
    row = cur.fetchone()
    cur.close()
    return row


class TestTransferMove:
    def test_transfer_success(self, client, auth_headers):
        # Item 1 in bin 3 has 50 units. Move 5 to bin 4.
        resp = client.post(
            "/api/transfers/move",
            json={"item_id": 1, "from_bin_id": 3, "to_bin_id": 4, "quantity": 5},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["transfer_id"] is not None
        assert data["quantity_moved"] == 5
        assert data["from_bin"]["remaining_quantity"] == 45
        assert data["to_bin"]["new_quantity"] == 5  # New inventory row for item 1 in bin 4

    def test_transfer_creates_record(self, client, auth_headers):
        client.post(
            "/api/transfers/move",
            json={"item_id": 1, "from_bin_id": 3, "to_bin_id": 4, "quantity": 5},
            headers=auth_headers,
        )

        row = _query_one(
            "SELECT transfer_type FROM bin_transfers WHERE item_id = 1 AND transfer_type = 'MOVE'"
        )
        assert row is not None
        assert row[0] == "MOVE"

    def test_transfer_creates_audit_log(self, client, auth_headers):
        client.post(
            "/api/transfers/move",
            json={"item_id": 1, "from_bin_id": 3, "to_bin_id": 4, "quantity": 5},
            headers=auth_headers,
        )

        row = _query_one("SELECT log_id FROM audit_log WHERE action_type = 'TRANSFER'")
        assert row is not None

    def test_transfer_insufficient_quantity(self, client, auth_headers):
        # Item 1 in bin 3 has 50. Try to move 100.
        resp = client.post(
            "/api/transfers/move",
            json={"item_id": 1, "from_bin_id": 3, "to_bin_id": 4, "quantity": 100},
            headers=auth_headers,
        )
        assert resp.status_code == 400
        assert "Insufficient" in resp.get_json()["error"]

    def test_transfer_same_bin(self, client, auth_headers):
        resp = client.post(
            "/api/transfers/move",
            json={"item_id": 1, "from_bin_id": 3, "to_bin_id": 3, "quantity": 5},
            headers=auth_headers,
        )
        assert resp.status_code == 400
        assert resp.get_json()["error"] == "validation_error"

    def test_transfer_invalid_item(self, client, auth_headers):
        resp = client.post(
            "/api/transfers/move",
            json={"item_id": 9999, "from_bin_id": 3, "to_bin_id": 4, "quantity": 5},
            headers=auth_headers,
        )
        assert resp.status_code == 404

    def test_transfer_invalid_bin(self, client, auth_headers):
        resp = client.post(
            "/api/transfers/move",
            json={"item_id": 1, "from_bin_id": 9999, "to_bin_id": 4, "quantity": 5},
            headers=auth_headers,
        )
        assert resp.status_code == 404

    def test_transfer_creates_new_inventory_row(self, client, auth_headers):
        # Item 1 is not in bin 5. Transfer from bin 3 to bin 5 should create new row.
        before = _query_val(
            "SELECT quantity_on_hand FROM inventory WHERE item_id = 1 AND bin_id = 5"
        )
        assert before is None, "Item 1 should not be in bin 5 initially"

        client.post(
            "/api/transfers/move",
            json={"item_id": 1, "from_bin_id": 3, "to_bin_id": 5, "quantity": 3},
            headers=auth_headers,
        )

        after = _query_val(
            "SELECT quantity_on_hand FROM inventory WHERE item_id = 1 AND bin_id = 5"
        )
        assert after == 3

    def test_transfer_retains_zero_row_when_bin_empties(self, client, auth_headers):
        # Move ALL of item 1 from bin 3 (50 units). The source row must be
        # retained at quantity_on_hand = 0, not deleted -- downstream
        # consumers need the (item, bin) pair present to reconcile to zero.
        client.post(
            "/api/transfers/move",
            json={"item_id": 1, "from_bin_id": 3, "to_bin_id": 4, "quantity": 50},
            headers=auth_headers,
        )

        remaining = _query_val(
            "SELECT quantity_on_hand FROM inventory WHERE item_id = 1 AND bin_id = 3"
        )
        assert remaining == 0, "Inventory row should be retained at 0 when qty reaches 0"

    def test_transfers_requires_auth(self, client):
        resp = client.post(
            "/api/transfers/move",
            json={"item_id": 1, "from_bin_id": 3, "to_bin_id": 4, "quantity": 5},
        )
        assert resp.status_code == 401


@pytest.fixture
def quarantine_case(client):
    conn = get_raw_connection()
    with conn.cursor() as cur:
        cur.execute("UPDATE bins SET bin_type = 'Quarantine' WHERE bin_id = 3")
        cur.execute(
            "UPDATE inventory SET lot_number = 'Q-LOT', expiry_date = '2028-01-01', "
            "quantity_allocated = 4 WHERE item_id = 1 AND bin_id = 3"
        )
        for username, warehouse_ids, can_release in (
            ("quarantine-manager", [1], True),
            ("quarantine-operator", [1], False),
            ("quarantine-other-warehouse", [2], True),
        ):
            digest = bcrypt.hashpw(b"qa-password", bcrypt.gensalt(rounds=4)).decode()
            cur.execute(
                "INSERT INTO users (username, password_hash, full_name, role, warehouse_ids, external_id) "
                "VALUES (%s, %s, %s, 'USER', %s, %s) RETURNING user_id",
                (username, digest, username, warehouse_ids, str(uuid.uuid4())),
            )
            user_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO user_page_permissions (user_id, page_key) VALUES (%s, 'inventory')",
                (user_id,),
            )
            if can_release:
                cur.execute(
                    "INSERT INTO user_page_permissions (user_id, page_key) VALUES (%s, 'quarantine-release')",
                    (user_id,),
                )

    def login(username):
        result = client.post("/api/auth/login", json={"username": username, "password": "qa-password"})
        assert result.status_code == 200
        return {"Authorization": f"Bearer {result.get_json()['token']}"}

    payload = {
        "item_id": 1, "from_bin_id": 3, "to_bin_id": 4, "quantity": 5,
        "lot_number": "Q-LOT", "reason": "Warehouse inspection passed",
        "release_id": str(uuid.uuid4()),
    }
    return login, payload


def test_quarantine_release_moves_one_lot_and_is_safe_to_retry(client, quarantine_case):
    login, payload = quarantine_case
    headers = login("quarantine-manager")
    destinations = client.get("/api/transfers/quarantine-destinations?warehouse_id=1", headers=headers)
    assert destinations.status_code == 200
    assert 4 in [row["bin_id"] for row in destinations.get_json()["bins"]]
    assert 3 not in [row["bin_id"] for row in destinations.get_json()["bins"]]

    inventory = client.get("/api/admin/inventory?warehouse_id=1&bin_id=3", headers=headers)
    stock = next(row for row in inventory.get_json()["inventory"] if row["item_id"] == 1)
    assert stock["quantity_available"] == 0
    assert stock["quarantine_release_quantity"] == 46

    first = client.post("/api/transfers/move", json=payload, headers=headers)
    assert first.status_code == 200, first.get_json()
    repeat = client.post("/api/transfers/move", json=payload, headers=headers)
    assert repeat.status_code == 200, repeat.get_json()
    assert repeat.get_json()["transfer_id"] == first.get_json()["transfer_id"]
    assert repeat.get_json()["already_released"] is True
    conflict = client.post("/api/transfers/move", json={**payload, "quantity": 6}, headers=headers)
    assert conflict.status_code == 409

    assert _query_one(
        "SELECT quantity_on_hand, quantity_allocated FROM inventory WHERE item_id = 1 AND bin_id = 3"
    ) == (45, 4)
    assert _query_one(
        "SELECT quantity_on_hand, expiry_date::text FROM inventory "
        "WHERE item_id = 1 AND bin_id = 4 AND lot_number = 'Q-LOT'"
    ) == (5, "2028-01-01")
    assert _query_one(
        "SELECT transfer_type, reason, transferred_by FROM bin_transfers WHERE external_id = %s",
        (payload["release_id"],),
    ) == ("QUARANTINE_RELEASE", payload["reason"], "quarantine-manager")
    assert _query_val("SELECT count(*) FROM audit_log WHERE action_type = 'QUARANTINE_RELEASE'") == 1


def test_quarantine_release_enforces_grant_warehouse_and_valid_stock(client, quarantine_case, auth_headers):
    login, payload = quarantine_case
    for headers in (login("quarantine-operator"), login("quarantine-other-warehouse"), auth_headers):
        response = client.post("/api/transfers/move", json=payload, headers=headers)
        assert response.status_code == 403, response.get_json()

    manager = login("quarantine-manager")
    for invalid in ({"reason": "  "}, {"quantity": 47}, {"to_bin_id": 1}, {"release_id": None}):
        response = client.post("/api/transfers/move", json={**payload, **invalid}, headers=manager)
        assert response.status_code == 400, response.get_json()

    putaway = client.post("/api/putaway/confirm", json={
        field: payload[field] for field in ("item_id", "from_bin_id", "to_bin_id", "quantity", "lot_number")
    }, headers=auth_headers)
    assert putaway.status_code == 400, putaway.get_json()
    assert "quarantine release" in putaway.get_json()["error"]
    retype = client.put("/api/admin/bins/3", json={"bin_type": "Pickable"}, headers=auth_headers)
    assert retype.status_code == 409, retype.get_json()
    assert _query_val("SELECT quantity_on_hand FROM inventory WHERE item_id = 1 AND bin_id = 3") == 50
    assert _query_val("SELECT count(*) FROM bin_transfers") == 0
