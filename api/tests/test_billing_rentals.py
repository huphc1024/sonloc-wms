from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import text

from jobs import billing_tasks
from routes.admin import admin_rentals
from services.auth_service import generate_token


RENTALS = "/api/admin/billing/rentals"
BILLING = "/api/admin/billing"


@pytest.fixture
def data(_db_transaction, monkeypatch):
    db = _db_transaction
    clock = [date(2027, 1, 1)]
    monkeypatch.setattr(admin_rentals, "_today", lambda: clock[0])
    monkeypatch.setattr(billing_tasks, "storage_today", lambda: clock[0])
    key = str(uuid4())
    customer = db.execute(text("""
        INSERT INTO customers (canonical_id,external_id,customer_name)
        VALUES (gen_random_uuid(),gen_random_uuid(),'Rental customer') RETURNING canonical_id
    """)).scalar_one()

    def contract(number, warehouse):
        return db.execute(text("""
            INSERT INTO customer_contracts(contract_number,customer_id,contract_name,warehouse_id,
                start_date,end_date,status)
            VALUES (:no,:cid,'Contract',:wid,'2027-01-01','2027-12-31','ACTIVE') RETURNING contract_id
        """), {"no": number, "cid": customer, "wid": warehouse}).scalar_one()

    first = contract(key, 1)
    other = contract(key + "-2", 1)
    zone = db.execute(text("SELECT zone_id FROM zones WHERE warehouse_id=1 ORDER BY zone_id LIMIT 1")).scalar_one()
    bin_id = db.execute(text("SELECT bin_id FROM bins WHERE zone_id=:z LIMIT 1"), {"z": zone}).scalar_one()
    pallet = db.execute(text("""
        INSERT INTO pallets (pallet_code,warehouse_id,bin_id,customer_id,external_id)
        VALUES (:code,1,:bin,:customer,gen_random_uuid()) RETURNING pallet_id
    """), {"code": key, "bin": bin_id, "customer": customer}).scalar_one()
    return db, clock, str(customer), first, other, zone, pallet


def _lease(contract, **changes):
    return {"kind": "space", "warehouse_id": 1, "contract_id": contract,
            "starts_on": "2027-01-02", "ends_on": "2027-01-10",
            "unit": "FIXED_DAY", "unit_price_vnd": 110000, **changes}


def _post(client, headers, body, suffix=""):
    return client.post(RENTALS + suffix, json=body, headers=headers)


def test_monthly_tiered_and_separate_deposit_ledger(client, auth_headers, data):
    db, clock, _, contract, _, zone, pallet = data
    monthly = _post(client, auth_headers, _lease(
        contract, zone_id=zone, starts_on="2027-01-01", ends_on="2027-02-01",
        pricing_mode="monthly", unit_price_vnd=1000001, deposit_due_vnd=200000,
    ))
    assert monthly.status_code == 201, monthly.json
    rental = monthly.json["rental"]["rental_id"]
    tiered = _post(client, auth_headers, _lease(
        contract, kind="pallet", pallet_id=pallet, unit="PALLET_DAY", pricing_mode="tiered",
        unit_price_vnd=10000, price_tiers=[{"from_day": 3, "unit_price_vnd": 8000}],
    ))
    assert tiered.status_code == 201, tiered.json

    clock[0] = date(2027, 2, 1)
    billing = f"/{rental}/bill"
    first = _post(client, auth_headers, {"through": "2027-01-15"}, billing).json
    last = _post(client, auth_headers, {"through": "2027-01-31"}, billing).json
    assert first["created_days"] + last["created_days"] == 31
    assert first["amount_vnd"] + last["amount_vnd"] == 1000001
    tier_url = "/{}/bill".format(tiered.json["rental"]["rental_id"])
    assert _post(client, auth_headers, {"through": "2027-01-05"}, tier_url).json["amount_vnd"] == 36000

    tx_url = f"/{rental}/transactions"
    collect = {"request_id": str(uuid4()), "kind": "collect", "amount_vnd": 200000, "note": "Deposit receipt"}
    assert _post(client, auth_headers, collect, tx_url).status_code == 201
    assert _post(client, auth_headers, collect, tx_url).status_code == 200
    assert _post(client, auth_headers, {**collect, "request_id": str(uuid4())}, tx_url).status_code == 409
    assert _post(client, auth_headers, {**collect, "request_id": str(uuid4()), "kind": "refund",
                                       "amount_vnd": 200001}, tx_url).status_code == 409
    for kind in ("refund", "damage"):
        result = _post(client, auth_headers, {**collect, "kind": kind, "request_id": str(uuid4()),
                                             "amount_vnd": 50000}, tx_url)
        assert result.status_code == 201, result.json
        assert result.json["rental"]["deposit_balance_vnd"] == 150000
    assert db.execute(text("""
        SELECT event_type, count(*) FROM billing_events WHERE rental_id=:id GROUP BY event_type ORDER BY event_type
    """), {"id": rental}).all() == [("RENTAL_DAMAGE", 1), ("SPACE_RENTAL_DAY", 31)]


def test_rental_billing_and_invoices_are_contract_scoped(client, auth_headers, data):
    db, clock, customer, contract, other, zone, _ = data
    result = _post(client, auth_headers, _lease(contract, zone_id=zone, unit="M2_DAY", area_m2="1.25"))
    assert result.status_code == 201, result.json
    row = result.json["rental"]
    assert row["status"] == "SCHEDULED" and row["area_m2"] == "1.25"
    rental_id = row["rental_id"]
    assert _post(client, auth_headers, _lease(other)).status_code == 409
    assert _post(client, auth_headers, {"through": "2027-01-02"}, f"/{rental_id}/bill").status_code == 400
    clock[0] = date(2027, 1, 5)
    db.execute(text("UPDATE customer_contracts SET status='SUSPENDED' WHERE contract_id=:cid"), {"cid": contract})
    assert _post(client, auth_headers, {"through": "2027-01-04"}, f"/{rental_id}/bill").json == {
        "created_days": 3, "amount_vnd": 412500,
    }
    assert _post(client, auth_headers, {"through": "2027-01-04"}, f"/{rental_id}/bill").json == {
        "created_days": 0, "amount_vnd": 0,
    }
    assert _post(client, auth_headers, {"returned_on": "2027-01-04"}, f"/{rental_id}/return").status_code == 409
    row = _post(client, auth_headers, {"returned_on": "2027-01-05"}, f"/{rental_id}/return").json["rental"]
    assert row["status"] == "RETURNED"
    invoice = {"customer_id": customer, "period_start": "2027-01-01", "period_end": "2027-01-31"}
    for selector in ({}, {"contract_id": other}, {"contract_id": contract}):
        response = client.post(BILLING + "/invoices", json={**invoice, **selector}, headers=auth_headers)
        assert response.status_code == 201, response.json
        assert response.json["total"] == (412500 if selector.get("contract_id") == contract else 0)
    assert db.scalar(text("SELECT count(*) FROM billing_events WHERE rental_id=:id AND billed"), {"id": rental_id}) == 3


def test_storage_bundle_and_pallet_rental_remain_separate(client, auth_headers, data):
    db, clock, customer, contract, _, zone, pallet = data
    assert _post(client, auth_headers, _lease(contract, zone_id=zone, includes_storage=True)).status_code == 201
    ok = _post(client, auth_headers, _lease(contract, kind="pallet", pallet_id=pallet, unit="PALLET_DAY"))
    assert ok.status_code == 201, ok.json
    assert _post(client, auth_headers, _lease(contract, kind="pallet", pallet_id=pallet, unit="PALLET_DAY")).status_code == 409
    clock[0] = date(2027, 1, 2)
    assert billing_tasks._run_storage_billing(db, "2027-01-02") == 0
    clock[0] = date(2027, 1, 4)
    blocked = client.post(BILLING + "/run_storage_billing", headers=auth_headers, json={"date": "2027-01-02"})
    assert blocked.status_code == 409 and blocked.json["error"] == "storage_coverage_requires_daily_record"
    fake = {"customer_id": customer, "warehouse_id": 1, "reference_id": pallet, "quantity": 1}
    for event_type, table, code in (
        ("STORAGE_DAY", "PALLET", 409),
        ("SPACE_RENTAL_DAY", "OTHER", 400),
        ("HANDLING", "BILLING_RENTAL", 400),
    ):
        response = client.post(BILLING + "/events", headers=auth_headers,
                               json={**fake, "event_type": event_type, "reference_table": table})
        assert response.status_code == code
    rental_id = ok.json["rental"]["rental_id"]
    row = _post(client, auth_headers, {"returned_on": "2027-01-03"}, f"/{rental_id}/return").json["rental"]
    assert row["status"] == "RETURNED"
    assert _post(client, auth_headers, {"through": "2027-01-03"}, f"/{rental_id}/bill").json == {
        "created_days": 1, "amount_vnd": 110000,
    }
    assert _post(client, auth_headers, _lease(contract, kind="pallet", pallet_id=pallet, unit="PALLET_DAY",
                                              starts_on="2027-01-04")).status_code == 201


def test_warehouse_and_billing_grants_apply_to_rental_endpoints(client, auth_headers, data):
    db, _, _, contract, _, _, _ = data
    rental_id = _post(client, auth_headers, _lease(contract)).json["rental"]["rental_id"]
    name = uuid4().hex
    uid = db.scalar(text("""
        INSERT INTO users (username,password_hash,full_name,role,warehouse_ids,external_id)
        VALUES (:name,'unused',:name,'USER',ARRAY[2],gen_random_uuid()) RETURNING user_id
    """), {"name": name})
    headers = {"Authorization": "Bearer " + generate_token({
        "user_id": uid, "username": name, "role": "USER", "warehouse_id": 2,
    })}
    assert client.get(RENTALS, headers=headers).status_code == 403
    db.execute(text("INSERT INTO user_page_permissions (user_id,page_key) VALUES (:uid,'billing')"), {"uid": uid})
    assert client.get(RENTALS, headers=headers).json == {"rentals": []}
    options = client.get(RENTALS + "/options?warehouse_id=2", headers=headers)
    assert options.status_code == 200
    assert [row["warehouse_id"] for row in options.json["warehouses"]] == [2]
    assert client.get(RENTALS + "/options?warehouse_id=1", headers=headers).status_code == 403
    assert _post(client, headers, _lease(contract)).status_code == 403
    assert _post(client, headers, {"through": "2027-01-02"}, f"/{rental_id}/bill").status_code == 404
