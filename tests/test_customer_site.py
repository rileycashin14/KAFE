from datetime import datetime

from tests.test_weekly_cycle import env, order, setup_week  # noqa: F401  (env is a fixture)


def test_site_and_assets_served(env):
    client, _ = env
    r = client.get("/")
    assert r.status_code == 200 and "KAFE" in r.text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/styles.css").status_code == 200


def test_open_weeks_only_lists_weeks_taking_orders(env):
    client, clock = env
    week, _, _ = setup_week(client)
    assert [w["id"] for w in client.get("/weeks?open_only=true").json()] == [week["id"]]
    clock.t = datetime(2026, 12, 11, 17, 1)
    assert client.get("/weeks?open_only=true").json() == []
    assert client.get("/weeks").json()[0]["accepting_orders"] is False


def test_order_lookup_requires_token(env):
    client, _ = env
    week, _, tray = setup_week(client)
    placed = order(client, week["id"], tray["id"], 2).json()
    oid, token = placed["order_id"], placed["token"]
    assert client.get(f"/orders/{oid}?token=wrong").status_code == 404
    assert client.get(f"/orders/{oid}").status_code == 422
    assert client.post(f"/orders/{oid}/cancel?token=wrong").status_code == 404

    d = client.get(f"/orders/{oid}?token={token}").json()
    assert d["total_cents"] == 24000 and d["can_cancel"] is True
    assert d["lines"][0]["restaurant"] == "Banzo" and d["lines"][0]["offering_status"] == "listed"

    client.post(f"/orders/{oid}/cancel?token={token}")
    d = client.get(f"/orders/{oid}?token={token}").json()
    assert d["status"] == "cancelled" and d["can_cancel"] is False


def test_cancelled_items_drop_out_of_order_total(env):
    client, clock = env
    week, _, tray = setup_week(client)
    placed = order(client, week["id"], tray["id"], 1).json()  # below min_units=3
    clock.t = datetime(2026, 12, 12)
    client.post(f"/weeks/{week['id']}/close")
    d = client.get(f"/orders/{placed['order_id']}?token={placed['token']}").json()
    assert d["lines"][0]["offering_status"] == "cancelled" and d["total_cents"] == 0


def test_order_requires_valid_email(env):
    client, _ = env
    week, _, tray = setup_week(client)
    r = client.post(f"/weeks/{week['id']}/orders", json={
        "customer_name": "A", "customer_email": "not-an-email",
        "lines": [{"offering_id": tray["id"], "quantity": 1}]})
    assert r.status_code == 400
