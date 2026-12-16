from uuid import uuid4

from db_test_context import get_raw_connection

GROUPS = "/api/admin/customer-discount-groups"
CUSTOMERS = "/api/admin/customers"


def test_customer_discount_inherits_group_unless_overridden(client, auth_headers):
    def post(path, body):
        return client.post(path, headers=auth_headers, json=body)

    def put(path, body):
        return client.put(path, headers=auth_headers, json=body)

    def customer_discount(customer_id):
        response = client.get(CUSTOMERS, headers=auth_headers)
        rows = response.get_json()["customers"]
        return next(row["effective_sales_discount_percent"] for row in rows if row["customer_id"] == customer_id)

    group_name = f"Wholesale {uuid4()}"
    group = post(GROUPS, {"name": group_name, "discount_percent": "10.25"})
    assert group.status_code == 201, group.get_json()
    group_id = group.get_json()["discount_group_id"]

    customer = post(CUSTOMERS, {"customer_name": "Buyer", "discount_group_id": group_id})
    assert customer.status_code == 201, customer.get_json()
    customer_id = customer.get_json()["customer_id"]
    customer_url = f"{CUSTOMERS}/{customer_id}"
    assert customer_discount(customer_id) == 10.25

    assert put(customer_url, {"sales_discount_percent": 15}).status_code == 200
    assert customer_discount(customer_id) == 15
    assert put(customer_url, {"sales_discount_percent": 0}).status_code == 200
    assert put(f"{GROUPS}/{group_id}", {"name": group_name, "discount_percent": 12}).status_code == 200
    assert customer_discount(customer_id) == 0

    assert put(customer_url, {"sales_discount_percent": None}).status_code == 200
    assert customer_discount(customer_id) == 12
    assert put(customer_url, {"discount_group_id": None}).status_code == 200
    assert customer_discount(customer_id) == 0
    assert put(customer_url, {"discount_group_id": 2147483647}).status_code == 400


def test_discount_group_validation_and_access(client, auth_headers):
    assert client.get(GROUPS).status_code == 401
    group_name = f"Retail {uuid4()}"
    data = {"name": group_name, "discount_percent": 5}
    group = client.post(GROUPS, headers=auth_headers, json=data)
    assert group.status_code == 201
    assert client.post(GROUPS, headers=auth_headers, json={**data, "name": group_name.upper()}).status_code == 409
    other = client.post(GROUPS, headers=auth_headers, json={**data, "name": f"{group_name} other"})
    assert other.status_code == 201
    url = f"{GROUPS}/{other.get_json()['discount_group_id']}"
    assert client.put(url, headers=auth_headers, json=data).status_code == 409
    for invalid in (-1, 101, "1.001"):
        response = client.post(GROUPS, headers=auth_headers, json={**data, "discount_percent": invalid})
        assert response.status_code in (400, 422)


def test_sales_order_saves_server_discount_and_keeps_original_price(client, auth_headers, seed_data):
    customer = client.post(CUSTOMERS, headers=auth_headers, json={
        "customer_name": "Order pricing buyer",
        "sales_discount_percent": "10",
        "default_currency": "USD",
    })
    assert customer.status_code == 201
    customer_id = customer.get_json()["customer_id"]
    item_id = seed_data["item_ids"][0]
    with get_raw_connection().cursor() as cur:
        cur.execute("UPDATE items SET owner_customer_id = %s WHERE item_id = %s", (customer_id, item_id))

    orders = "/api/admin/sales-orders"
    body = {
        "so_number": f"PRICE-{uuid4()}",
        "warehouse_id": seed_data["warehouse_id"],
        "customer_ref": customer_id,
        "goods_subtotal": "0.05",
        "lines": [{"item_id": item_id, "quantity_ordered": 1}],
    }
    override = client.post(orders, headers=auth_headers, json={**body, "sales_discount_percent": 99})
    assert override.status_code == 400
    created = client.post(orders, headers=auth_headers, json=body)
    assert created.status_code == 200, created.get_json()
    price = created.get_json()["sales_order"]
    assert price["goods_subtotal"] == "0.05"
    assert price["sales_discount_percent"] == "10.00"
    assert price["sales_discount_amount"] == "0.01"
    assert price["order_total"] == "0.04"
    assert price["sales_currency"] == "USD"

    update = client.put(f"{CUSTOMERS}/{customer_id}", headers=auth_headers, json={"sales_discount_percent": 20})
    assert update.status_code == 200
    previous = client.get(f"{orders}/{price['so_id']}", headers=auth_headers).get_json()["sales_order"]
    assert previous["sales_discount_percent"] == "10.00"
    assert previous["order_total"] == "0.04"

    unpriced = client.post(orders, headers=auth_headers, json={
        **body, "so_number": f"UNPRICED-{uuid4()}", "goods_subtotal": None,
    })
    assert unpriced.status_code == 200
    assert unpriced.get_json()["sales_order"]["order_total"] is None
    assert unpriced.get_json()["sales_order"]["sales_discount_percent"] is None
