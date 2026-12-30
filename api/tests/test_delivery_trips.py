"""Delivery packages and freight are isolated from WMS quantities and invoices."""
import csv
import io
import json
import uuid

import pytest
from sqlalchemy import text

from services.auth_service import generate_token
from tests.test_shipping import _advance_so_to_packed


BASE = "/api/admin/delivery-trips"
EXPORT = BASE + "/settlements.csv"
DECLARED = {"declared_receivable_vnd": 9007199254740991, "declared_payable_vnd": 0}
FINAL = {"final_receivable_vnd": 9007199254740991, "final_payable_vnd": 0}


def key():
    return str(uuid.uuid4())


def order(db, warehouse=1, status="SHIPPED", kind="sale"):
    return db.execute(text("""
        INSERT INTO sales_orders (so_number, warehouse_id, status, order_type, external_id, shipped_at,
                                  ship_address, customer_name, customer_phone)
        VALUES (:number, :wid, :status, :kind, gen_random_uuid(), now(), 'Address', 'Customer', 'PRIVATE')
        RETURNING so_id
    """), {"number": key(), "wid": warehouse, "status": status, "kind": kind}).scalar_one()


def create(*ids, **extra):
    return {"warehouse_id": 1, "request_id": key(), "carrier_name": "=SUM(1,2)", "vehicle_plate": "+TEST",
            "stops": [{"so_id": sid, "planned_packages": 10} for sid in ids], **extra}


def attempt(qty, **extra):
    return {"request_id": key(), "delivered_packages": qty, "pod_reference": "POD-1", **extra}


def operator(db, warehouse=1, pages=("delivery-trips",)):
    name = key()
    uid = db.execute(text("""
        INSERT INTO users (username,password_hash,full_name,role,warehouse_ids,external_id)
        VALUES (:name,'unused',:name,'USER',ARRAY[:wid],gen_random_uuid()) RETURNING user_id
    """), {"name": name, "wid": warehouse}).scalar_one()
    for page in pages:
        db.execute(text("INSERT INTO user_page_permissions (user_id,page_key) VALUES (:uid,:page)"),
                   {"uid": uid, "page": page})
    return {"Authorization": "Bearer " + generate_token({
        "user_id": uid, "username": name, "role": "USER", "warehouse_id": warehouse,
    })}


@pytest.fixture
def db(app, monkeypatch, _db_transaction):
    monkeypatch.setitem(app.config, "WMS_DELIVERY_TRIPS_ENABLED", True)
    return _db_transaction


LOAD = {"warehouse_id": 1, "area": "North zone", "delivery_on": "2026-12-30",
        "window_start": "09:00", "window_end": "12:00", "packages": 10,
        "weight_kg": "12.500", "volume_m3": "1.500", "version": 0}
CAPACITY = {"delivery_on": LOAD["delivery_on"], "max_weight_kg": 25, "max_volume_m3": 3}


def test_consolidation_suggests_compatible_load_and_rechecks_at_create(client, db):
    headers = operator(db)
    first, second, adjacent, different_area, different_day = (order(db) for _ in range(5))
    list_url = BASE + "/eligible-orders"

    def save(sid, **overrides):
        return client.put(f"{list_url}/{sid}/load-plan", headers=headers, json={**LOAD, **overrides})

    assert save(first).json["load_plan"]["version"] == 1
    assert save(second, area=" north   ZONE ", window_start="10:00", window_end="11:00").status_code == 200
    assert save(adjacent, window_start="12:00", window_end="13:00").status_code == 200
    assert save(different_area, area="South zone").status_code == 200
    assert save(different_day, delivery_on="2026-12-31").status_code == 200
    listed = client.get(list_url + "?warehouse_id=1", headers=headers).json["orders"]
    assert next(row for row in listed if row["so_id"] == first)["load_plan"]["weight_kg"] == 12.5

    suggestion_url = BASE + "/consolidation-suggestion"
    for limit in ({"max_weight_kg": "24.999"}, {"max_volume_m3": "2.999"}):
        assert client.post(suggestion_url, headers=headers, json={
            **CAPACITY, "warehouse_id": 1, **limit,
        }).json == {"suggestion": None}
    suggestion = client.post(suggestion_url, headers=headers, json={
        **CAPACITY, "warehouse_id": 1,
    }).json["suggestion"]
    assert [stop["so_id"] for stop in suggestion["stops"]] == [first, second]
    assert (suggestion["window_start"], suggestion["window_end"]) == ("10:00", "11:00")
    assert (suggestion["total_weight_kg"], suggestion["total_volume_m3"]) == (25, 3)

    request = create(first, second, consolidation={
        **CAPACITY, "versions": {str(first): 1, str(second): 1},
    })
    assert save(first, version=1, packages=9).json["load_plan"]["version"] == 2
    assert client.post(BASE, headers=headers, json=request).json == {"error": "consolidation_conflict"}
    request["consolidation"]["versions"][str(first)] = 2
    assert client.post(BASE, headers=headers, json=request).json == {"error": "consolidation_conflict"}
    request["stops"][0]["planned_packages"] = 9
    request["stops"].reverse()
    created = client.post(BASE, headers=headers, json=request)
    assert created.status_code == 201, created.json
    assert client.post(BASE, headers=headers, json=request).json == created.json
    detail = client.get(f"{BASE}/{created.json['trip_id']}", headers=headers)
    assert [stop["so_id"] for stop in detail.json["stops"]] == [second, first]
    audit = db.execute(text("""
        SELECT details->'consolidation' FROM audit_log WHERE action_type='DELIVERY_TRIP_CREATE'
    """)).scalar_one()
    assert audit == request["consolidation"]
    assert save(first, version=2).json == {"error": "order_already_assigned"}


def test_route_preview_preserves_requested_order_and_checks_permissions(client, db, monkeypatch):
    monkeypatch.setenv("WMS_ROUTING_PROVIDER", "google")
    monkeypatch.setenv("WMS_GOOGLE_ROUTES_KEY", "test-only")
    calls = []

    class RoadsResponse:
        status_code = 200

        def __init__(self, url):
            self.url = url

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def iter_content(self, chunk_size):
            if self.url.endswith(":computeRouteMatrix"):
                durations = [[0, 80, 10], [80, 0, 15], [10, 15, 0]]
                yield json.dumps([
                    {"originIndex": i, "destinationIndex": j, "condition": "ROUTE_EXISTS", "duration": f"{value}s"}
                    for i, row in enumerate(durations) for j, value in enumerate(row)
                ]).encode()
                return
            yield b'{"routes":[{"polyline":{"geoJsonLinestring":{"type":"LineString","coordinates":' \
                  b'[[106.7,10.7],[106.75,10.71],[106.9,10.9],[106.8,10.8]]}},"distanceMeters":12000,"duration":"1500s"}]}'

    def request_roads(url, **kwargs):
        calls.append((url, kwargs))
        return RoadsResponse(url)

    monkeypatch.setattr("services.route_preview.requests.post", request_roads)
    payload = {"points": [[10.7, 106.7], [10.9, 106.9], [10.8, 106.8]]}
    url = BASE + "/warehouses/1/route-preview"
    assert client.post(url, headers=operator(db, warehouse=2), json=payload).status_code == 403
    survey_url = "/api/admin/prospects/route-preview"
    assert client.post(survey_url, headers=operator(db), json=payload).status_code == 403
    headers = operator(db, pages=("delivery-trips", "prospect-survey"))
    assert client.post(url, headers=headers, json={"points": payload["points"][:1]}).status_code == 400
    assert not calls
    for route in (url, survey_url):
        res = client.post(route, headers=headers, json=payload)
        assert res.status_code == 200, res.json
        assert res.json == {"line": [[10.7, 106.7], [10.71, 106.75], [10.9, 106.9], [10.8, 106.8]],
                            "distance_m": 12000, "duration_s": 1500}
    assert len(calls) == 2
    for endpoint, kwargs in calls:
        assert endpoint == "https://routes.googleapis.com/directions/v2:computeRoutes"
        assert not kwargs["allow_redirects"]
        assert kwargs["headers"]["X-Goog-Api-Key"] == "test-only"
        waypoints = [kwargs["json"]["origin"], *kwargs["json"]["intermediates"], kwargs["json"]["destination"]]
        assert [[w["location"]["latLng"][k] for k in ("latitude", "longitude")] for w in waypoints] == payload["points"]
    assert client.post(url, headers=headers, json={**payload, "optimize": True}).json == {"stop_order": [0, 2, 1]}
    assert calls[-1][0] == "https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix"
    monkeypatch.setenv("WMS_GOOGLE_MAPS_BROWSER_KEY", "browser-test")
    assert client.get("/api/admin/maps/config", headers=headers).json == {
        "provider": "google", "browser_key": "browser-test",
    }
    assert client.get("/api/admin/maps/config", headers=operator(db, pages=())).status_code == 403
    monkeypatch.delenv("WMS_GOOGLE_ROUTES_KEY")
    assert client.post(url, headers=headers, json=payload).json == {"error": "route_not_configured"}


def test_draft_order_and_driver_controlled_location(client, db, auth_headers):
    driver = operator(db, pages=())
    driver_id = client.get("/api/auth/me", headers=driver).json["user_id"]
    other = operator(db, pages=())
    trip_id = client.post(BASE, headers=auth_headers, json=create(order(db), order(db))).json["trip_id"]
    trip = f"{BASE}/{trip_id}"
    before = [row["stop_id"] for row in client.get(trip, headers=auth_headers).json["stops"]]
    body = {"request_id": key(), "previous_order": before, "stop_order": before[::-1]}
    assert client.post(trip + "/stop-order", headers=auth_headers, json=body).status_code == 200
    assert [row["stop_id"] for row in client.get(trip, headers=auth_headers).json["stops"]] == before[::-1]
    assert client.post(trip + "/stop-order", headers=auth_headers,
                       json={**body, "request_id": key()}).status_code == 409
    assert client.post(trip + "/driver", headers=auth_headers, json={"driver_user_id": driver_id}).status_code == 200
    assert client.get(BASE + "/my-gps", headers=driver).json["trips"] == []
    assert client.post(trip + "/dispatch", headers=auth_headers, json={}).status_code == 200
    assert client.post(trip + "/stop-order", headers=auth_headers,
                       json={**body, "request_id": key()}).status_code == 409
    assert client.get(BASE + "/my-gps", headers=driver).json["trips"][0]["trip_id"] == trip_id
    mine = f"{BASE}/my-gps/{trip_id}"
    sharing = {"sharing_id": key()}
    coords = {"latitude": 10.7, "longitude": 106.6, "accuracy_m": 15}
    assert client.post(mine, headers=other, json={**sharing, "action": "start"}).status_code == 404
    assert client.post(mine, headers=driver, json={**sharing, **coords, "action": "update"}).status_code == 409
    assert client.post(mine, headers=driver, json={**sharing, "action": "start"}).status_code == 200
    assert client.post(mine, headers=driver, json={**sharing, **coords, "action": "update"}).status_code == 200
    position = client.get(trip + "/location", headers=auth_headers).json["position"]
    assert all(position[field] == value for field, value in coords.items())
    assert client.get(trip + "/location", headers=other).status_code == 403
    assert client.post(mine, headers=driver, json={**sharing, "action": "stop"}).status_code == 200
    assert client.get(trip + "/location", headers=auth_headers).json["position"] is None
    assert client.post(mine, headers=driver, json={**sharing, **coords, "action": "update"}).status_code == 409


def test_load_plan_validates_permission_and_version(client, db, app, monkeypatch):
    headers = operator(db)
    sid = order(db)
    url = f"{BASE}/eligible-orders/{sid}/load-plan"
    assert client.put(url, headers=operator(db, warehouse=2), json=LOAD).status_code == 403
    assert client.put(url, headers=operator(db, pages=()), json=LOAD).status_code == 403
    assert client.put(url, headers=headers, json={**LOAD, "window_end": "09:00"}).status_code == 400
    assert client.put(url, headers=headers, json={**LOAD, "weight_kg": "1.0001"}).status_code == 400
    assert client.put(url, headers=headers, json=LOAD).status_code == 200
    assert client.put(url, headers=headers, json=LOAD).json == {"error": "load_plan_conflict"}
    monkeypatch.setitem(app.config, "WMS_DELIVERY_TRIP_WRITES", False)
    assert client.put(url, headers=headers, json={**LOAD, "version": 1}).status_code == 403


def test_customer_rate_card_settlement_keeps_quote_and_discount(client, auth_headers, db):
    rates = BASE + "/rate-cards"
    card = {"warehouse_id": 1, "rate_card_code": "RATE-DEMO-01", "customer_code": "CUST-DEMO",
            "carrier_name": "Demo Carrier", "route_code": "route-demo", "effective_from": "2026-12-01",
            "effective_to": "2026-12-18", "package_receivable_vnd": 12000, "package_payable_vnd": 8000,
            "redelivery_receivable_vnd": 5000, "redelivery_payable_vnd": 2000}
    ops = operator(db)
    other_warehouse = operator(db, warehouse=2, pages=("delivery-trips", "billing"))
    assert client.get(rates + "?warehouse_id=1", headers=ops).status_code == 403
    assert client.post(rates, headers=other_warehouse, json=card).status_code == 403
    assert client.post(rates, headers=auth_headers, json={**card, "warehouse_id": 999999}).status_code == 409
    assert client.post(rates, headers=auth_headers, json={**card, "effective_to": "2026-11-30"}).status_code == 400
    saved = client.post(rates, headers=auth_headers, json=card)
    assert saved.status_code == 201, saved.json
    rate_id = saved.json["rate_card_id"]
    assert client.post(rates, headers=auth_headers, json=card).status_code == 409
    assert client.get(rates + "?warehouse_id=1", headers=auth_headers).json["rate_cards"][0]["route_code"] == "ROUTE-DEMO"
    for extra in ({"effective_from": "2026-12-19", "effective_to": None, "package_receivable_vnd": 13000},
                  {"customer_code": "OTHER"}, {"warehouse_id": 2}, {"carrier_name": "Other Carrier"}):
        assert client.post(rates, headers=auth_headers, json={**card, **extra}).status_code == 201
    sid = order(db)
    db.execute(text("UPDATE sales_orders SET customer_id='CUST-DEMO' WHERE so_id=:id"), {"id": sid})
    result = client.post(BASE, headers=ops, json=create(sid, carrier_name="demo carrier"))
    trip_id = result.json["trip_id"]
    path = BASE + "/" + str(trip_id)
    stop_id = client.get(path, headers=ops).json["stops"][0]["stop_id"]
    assert client.post(path + "/dispatch", headers=ops, json={}).status_code == 200
    db.execute(text("UPDATE delivery_trips SET dispatched_at='2026-12-17 17:00+00' WHERE trip_id=:id"), {"id": trip_id})
    deliveries = path + f"/stops/{stop_id}/deliveries"
    assert client.post(deliveries, headers=ops, json=attempt(8, exception_reason="Two packages to follow")).status_code == 200
    assert "rate_quotes" not in client.get(path, headers=auth_headers).json
    assert client.post(deliveries, headers=ops, json=attempt(2)).status_code == 200
    assert "rate_quotes" not in client.get(path, headers=ops).json
    quote, = client.get(path, headers=auth_headers).json["rate_quotes"]
    assert quote["rate_card_id"] == rate_id and quote["dispatch_date"] == "2026-12-18"
    assert (quote["packages"], quote["base_receivable_vnd"], quote["base_payable_vnd"], quote["can_add_redelivery"]) == (
        10, 120000, 80000, True)
    settle = {"request_id": key(), "rate_card_id": rate_id, "include_redelivery": True,
              "discount_bps": 1000, "final_receivable_vnd": 125000, "final_payable_vnd": 82000}
    assert client.post(path + "/settle", headers=auth_headers, json={**settle, "rate_card_id": rate_id + 1}).status_code == 409
    assert client.post(path + "/settle", headers=auth_headers, json={**settle, "final_payable_vnd": 1}).status_code == 400
    response = client.post(path + "/settle", headers=auth_headers, json=settle)
    assert response.status_code == 200, response.json
    replacement = {**card, "effective_from": "2026-12-18", "effective_to": None, "package_receivable_vnd": 15000}
    assert client.post(rates, headers=auth_headers, json=replacement).status_code == 201
    assert client.post(path + "/settle", headers=auth_headers, json=settle).json == response.json
    settled = client.get(path, headers=auth_headers).json["trip"]
    assert settled["freight_rate_snapshot"]["quoted_receivable_vnd"] == 125000
    assert settled["freight_rate_snapshot"]["redelivery_applied"]
    assert (settled["declared_receivable_vnd"], settled["final_receivable_vnd"], settled["final_payable_vnd"]) == (
        120000, 112500, 82000)
    assert "freight_rate_snapshot" not in client.get(path, headers=ops).json["trip"]
    exported, = csv.DictReader(io.StringIO(client.get(EXPORT, headers=auth_headers).data.decode("utf-8-sig")))
    assert (exported["rate_card_code"], exported["route_code"]) == ("RATE-DEMO-01", "ROUTE-DEMO")


def test_feature_off_and_roles(client, auth_headers, db, app, monkeypatch):
    monkeypatch.setitem(app.config, "WMS_DELIVERY_TRIPS_ENABLED", False)
    assert client.get(BASE + "/access", headers=auth_headers).json == {"allowed": False, "can_settle": False}
    assert client.get(BASE, headers=auth_headers).status_code == 404
    assert client.post(BASE, headers=auth_headers, json={}).status_code == 404
    assert client.get(EXPORT, headers=auth_headers).status_code == 404
    monkeypatch.setitem(app.config, "WMS_DELIVERY_TRIPS_ENABLED", True)
    assert client.get(BASE + "/access").status_code == 401
    assert client.get(BASE + "/access", headers=auth_headers).json == {"allowed": True, "can_settle": True}
    for pages in ((), ("billing",)):
        headers = operator(db, pages=pages)
        assert client.get(BASE + "/access", headers=headers).json == {"allowed": False, "can_settle": False}
        assert client.get(BASE, headers=headers).status_code == 403
        assert client.get(EXPORT, headers=headers).status_code == 403


def test_reduced_plan_keeps_trip_history_without_trip_writes(client, auth_headers, db, app, monkeypatch):
    monkeypatch.setitem(app.config, "WMS_DELIVERY_TRIP_WRITES", False)
    assert client.get(BASE + "/access", headers=auth_headers).json == {
        "allowed": True, "can_settle": True, "can_create": False,
    }
    assert client.get(BASE, headers=auth_headers).status_code == 200
    assert client.get(EXPORT, headers=auth_headers).status_code == 200
    assert client.post(BASE, headers=auth_headers, json={}).json == {"error": "feature_not_in_plan"}


def test_existing_permissions_editor_grants_delivery_and_billing(client, auth_headers, db):
    staff = operator(db, pages=())
    uid = db.execute(text("SELECT max(user_id) FROM users")).scalar_one()
    url = f"/api/admin/users/{uid}/permissions"
    for pages in (["delivery-trips"], ["delivery-trips", "billing"]):
        response = client.put(url, headers=auth_headers, json={"page_keys": pages})
        assert response.status_code == 200, response.json
        assert client.get(BASE + "/access", headers=staff).json == {
            "allowed": True, "can_settle": "billing" in pages,
        }


def test_real_shipping_partial_delivery_and_settlement(client, auth_headers, db):
    sid = _advance_so_to_packed(client, auth_headers)
    assert client.post("/api/shipping/fulfill", headers=auth_headers,
                       json={"so_id": sid, "tracking_number": "T1", "carrier": "UPS"}).status_code == 200

    def quantities():
        return [db.execute(text(sql)).all() for sql in (
            "SELECT * FROM inventory ORDER BY inventory_id",
            "SELECT * FROM sales_order_lines ORDER BY so_line_id",
            "SELECT * FROM billing_events",
        )]

    before = quantities()
    eligible = BASE + "/eligible-orders?warehouse_id=1&q=SO-2026-001"
    assert client.get(eligible, headers=auth_headers).json["orders"][0]["so_id"] == sid
    body = create(sid, **DECLARED)
    result = client.post(BASE, headers=auth_headers, json=body)
    assert result.status_code == 201, result.json
    path = BASE + "/" + str(result.json["trip_id"])
    assert client.post(BASE, headers=auth_headers, json=body).json == result.json
    assert client.post(BASE, headers=auth_headers, json={**body, "carrier_name": "other"}).status_code == 409
    assert client.post(BASE, headers=auth_headers, json=create(sid)).status_code == 409
    assert not client.get(eligible, headers=auth_headers).json["orders"]
    detail = client.get(path, headers=auth_headers).json
    assert detail["can_dispatch"] and detail["trip"]["status"] == "draft"
    url = path + f"/stops/{detail['stops'][0]['stop_id']}/deliveries"
    assert client.post(url, headers=auth_headers, json=attempt(10)).status_code == 409
    assert client.post(path + "/dispatch", headers=auth_headers, json={}).status_code == 200
    assert client.post(path + "/dispatch", headers=auth_headers, json={}).status_code == 409
    for bad in (attempt(0), attempt(8), attempt(10, pod_reference="  "), attempt(1.5), attempt(True)):
        assert client.post(url, headers=auth_headers, json=bad).status_code == 400
    failed = {"request_id": key(), "delivered_packages": 0, "exception_reason": "absent"}
    assert client.post(url, headers=auth_headers, json=failed).status_code == 200
    first = attempt(8, exception_reason="missing two")
    partial = client.post(url, headers=auth_headers, json=first)
    assert partial.json["status"] == "dispatched"
    assert client.post(url, headers=auth_headers, json={**first, "delivered_packages": 1}).status_code == 409
    assert client.post(url, headers=auth_headers, json=attempt(3)).status_code == 409
    final = {**FINAL, "request_id": key(), "final_payable_vnd": 1}
    assert client.post(path + "/settle", headers=auth_headers, json=final).status_code == 409
    assert client.post(url, headers=auth_headers, json=attempt(2)).json["status"] == "delivered"
    assert client.post(url, headers=auth_headers, json=first).json == partial.json
    detail = client.get(path, headers=auth_headers).json
    assert detail["can_settle"] and not detail["can_record_delivery"]
    assert [a["delivered_packages"] for a in detail["stops"][0]["attempts"]] == [0, 8, 2]
    assert client.post(path + "/settle", headers=auth_headers, json=final).status_code == 400
    assert client.post(path + "/settle", headers=auth_headers, json={**final, **DECLARED}).status_code == 409
    final["settlement_reason"] = "@adjustment"
    for _ in range(2):
        assert client.post(path + "/settle", headers=auth_headers, json=final).json["status"] == "settled"
    assert client.post(path + "/settle", headers=auth_headers, json={**final, "request_id": key()}).status_code == 409
    assert client.post(url, headers=auth_headers, json=attempt(1)).status_code == 409
    trip = client.get(path, headers=auth_headers).json["trip"]
    assert trip["final_receivable_vnd"] == FINAL["final_receivable_vnd"] and trip["settled_by"] == "admin"
    assert trip["declared_payable_vnd"] == 0 and trip["final_payable_vnd"] == 1
    assert quantities() == before
    assert db.execute(text("SELECT count(*) FROM audit_log WHERE entity_type='DELIVERY_TRIP'")).scalar() == 6
    assert db.execute(text("SELECT verify_audit_log_chain()")).scalar() is None


@pytest.mark.parametrize(("override", "expected"), [(None, 959), (0, 1010)])
def test_freight_discount_keeps_payable_and_snapshots_policy(client, auth_headers, db, override, expected):
    setting = {"settings": {"freight_discount_bps": "500"}}
    assert client.put("/api/admin/settings", headers=auth_headers, json=setting).status_code == 200
    sid = order(db)
    trip = client.post(BASE, headers=auth_headers, json=create(
        sid, declared_receivable_vnd=1010, declared_payable_vnd=700,
    )).json
    path = f"{BASE}/{trip['trip_id']}"
    detail = client.get(path, headers=auth_headers).json
    assert detail["discount_policy_bps"] == 500
    stop = detail["stops"][0]["stop_id"]
    assert client.post(path + "/dispatch", headers=auth_headers, json={}).status_code == 200
    assert client.post(f"{path}/stops/{stop}/deliveries", headers=auth_headers, json=attempt(10)).status_code == 200
    settle = {"request_id":key(),"final_receivable_vnd":1010,"final_payable_vnd":700,"discount_bps":override}
    response = client.post(path + "/settle", headers=auth_headers, json=settle)
    assert response.status_code == 200, response.json
    assert client.put("/api/admin/settings", headers=auth_headers,
                      json={"settings":{"freight_discount_bps":"1000"}}).status_code == 200
    assert client.post(path + "/settle", headers=auth_headers, json=settle).json == response.json
    saved = client.get(path, headers=auth_headers).json["trip"]
    assert (saved["gross_receivable_vnd"], saved["freight_discount_vnd"], saved["final_receivable_vnd"],
            saved["final_payable_vnd"]) == (1010, 1010 - expected, expected, 700)
    exported, = csv.DictReader(io.StringIO(client.get(EXPORT, headers=auth_headers).data.decode("utf-8-sig")))
    assert (exported["freight_discount_vnd"], exported["final_receivable_vnd"]) == (str(1010 - expected),str(expected))


def test_multi_stop_operational_scope_late_declaration_and_csv(client, db):
    staff = operator(db)
    both = ("delivery-trips", "billing")
    billing = operator(db, pages=both)
    outside = operator(db, 2, both)
    ids = [order(db), order(db)]
    assert client.get(BASE + "/access", headers=staff).json == {"allowed": True, "can_settle": False}
    assert client.post(BASE, headers=staff, json=create(*ids, **DECLARED)).status_code == 403
    assert client.get(BASE + "/eligible-orders?warehouse_id=1", headers=outside).status_code == 403
    assert client.post(BASE, headers=outside, json=create(*ids)).status_code == 403
    warehouses = client.get(BASE + "/warehouses", headers=staff).json["warehouses"]
    assert [w["warehouse_id"] for w in warehouses] == [1]
    result = client.post(BASE, headers=staff, json=create(*ids))
    path = BASE + "/" + str(result.json["trip_id"])
    db.execute(text("UPDATE sales_orders SET ship_address='changed' WHERE so_id=ANY(:ids)"), {"ids": ids})
    assert client.get(path, headers=outside).status_code == 403
    assert client.get(BASE, headers=outside).json["total"] == 0
    assert client.post(path + "/dispatch", headers=outside, json={}).status_code == 403
    assert client.post(path + "/dispatch", headers=staff, json={}).status_code == 200
    stops = client.get(path, headers=staff).json["stops"]
    assert len(stops) == 2 and all(s["delivery_address"] == "Address" for s in stops)
    for i, stop in enumerate(stops):
        url = path + f"/stops/{stop['stop_id']}/deliveries"
        assert client.post(url, headers=outside, json=attempt(10)).status_code == 403
        response = client.post(url, headers=staff, json=attempt(10))
        assert response.json["status"] == ("delivered" if i else "dispatched")
    final = {"request_id": key(), **FINAL}
    assert client.post(path + "/settle", headers=billing, json=final).status_code == 400
    final.update(DECLARED)
    for headers in (outside, staff):
        assert client.post(path + "/settle", headers=headers, json=final).status_code == 403
    assert client.post(path + "/settle", headers=billing, json=final).status_code == 200
    assert client.get(EXPORT, headers=staff).status_code == 403
    hidden = client.get(path, headers=staff).json
    assert not hidden["can_settle"]
    assert not (set(hidden["trip"]) & (set(DECLARED) | set(FINAL) | {"settled_by", "settled_at", "settlement_reason"}))
    listing = client.get(BASE + "?q=" + stops[0]["so_number"] + "&status=settled", headers=staff).json
    assert listing["total"] == 1 and listing["trips"][0]["delivered_packages"] == 20
    assert "final_payable_vnd" not in listing["trips"][0]
    db.execute(text("UPDATE delivery_trips SET settled_at='2027-01-01T17:00:00Z'"))

    def export(headers, day):
        result = client.get(EXPORT + f"?date_from={day}&date_to={day}", headers=headers)
        assert result.status_code == 200
        return list(csv.DictReader(io.StringIO(result.data.decode("utf-8-sig"))))

    assert not export(outside, "2027-01-02")
    assert not export(billing, "2027-01-01")
    row, = export(billing, "2027-01-02")
    assert row["carrier_name"] == "'=SUM(1,2)" and row["vehicle_plate"] == "'+TEST"
    assert row["final_receivable_vnd"] == str(FINAL["final_receivable_vnd"])
    assert row["trip_number"] == result.json["trip_number"]
    assert client.get(EXPORT + "?date_from=bad", headers=billing).status_code == 400


def test_eligible_orders_validation_and_stale_source(client, auth_headers, db):
    sid = order(db)
    bad = [order(db, 2), order(db, status="OPEN"), order(db, kind="refund"), order(db, kind="return")]
    items = client.get(BASE + "/eligible-orders?warehouse_id=1", headers=auth_headers).json["orders"]
    assert [o["so_id"] for o in items] == [sid]
    assert set(items[0]) == {"so_id", "so_number", "customer_name", "delivery_address"}
    for other in [sid, *bad]:
        assert client.post(BASE, headers=auth_headers, json=create(sid, other)).status_code == 409
    for value in (-1, 1.1, True, "1", 2**53, None):
        body = create(sid, declared_receivable_vnd=value, declared_payable_vnd=1)
        assert client.post(BASE, headers=auth_headers, json=body).status_code == 400
    assert client.post(BASE, headers=auth_headers, json=create(sid, declared_receivable_vnd=1)).status_code == 400
    assert client.post(BASE, headers=auth_headers, json=create()).status_code == 400
    assert not db.execute(text("SELECT count(*) FROM delivery_trips")).scalar()
    trip = client.post(BASE, headers=auth_headers, json=create(sid)).json
    db.execute(text("UPDATE sales_orders SET status='CANCELLED' WHERE so_id=:id"), {"id": sid})
    path = BASE + f"/{trip['trip_id']}/dispatch"
    assert client.post(path, headers=auth_headers, json={}).status_code == 409


def test_audit_failure_rolls_back_attempt_and_replay(client, auth_headers, db, monkeypatch):
    from services import delivery_trips

    trip = client.post(BASE, headers=auth_headers, json=create(order(db))).json
    path = BASE + f"/{trip['trip_id']}"
    assert client.post(path + "/dispatch", headers=auth_headers, json={}).status_code == 200
    stop_id = client.get(path, headers=auth_headers).json["stops"][0]["stop_id"]
    url = path + f"/stops/{stop_id}/deliveries"
    body = attempt(10)

    def fail(*args):
        raise RuntimeError("test audit failure")

    with monkeypatch.context() as patch:
        patch.setattr(delivery_trips, "write_audit_log", fail)
        with pytest.raises(RuntimeError, match="test audit failure"):
            client.post(url, headers=auth_headers, json=body)
    detail = client.get(path, headers=auth_headers).json
    assert detail["trip"]["status"] == "dispatched" and not detail["stops"][0]["attempts"]
    assert client.post(url, headers=auth_headers, json=body).json["status"] == "delivered"
