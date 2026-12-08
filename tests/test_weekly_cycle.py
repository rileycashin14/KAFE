from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from kafe.app import create_app


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def env(tmp_path):
    clock = Clock(datetime(2026, 12, 9, 12, 0))
    client = TestClient(create_app(str(tmp_path / "t.db"), now=clock))
    return client, clock


def activate(client, slug):
    r = next(r for r in client.get("/restaurants").json() if r["slug"] == slug)
    client.post(f"/restaurants/{r['id']}/status/active")
    return r["id"]


def setup_week(client):
    week = client.post("/weeks", json={"week_of": "2026-12-14", "order_cutoff": "2026-12-11T17:00:00"}).json()
    banzo = activate(client, "banzo")
    tray = client.post(f"/weeks/{week['id']}/offerings", json={
        "restaurant_id": banzo, "name": "Falafel tray", "serves": 10, "price_cents": 12000,
        "min_units": 3, "max_units": 5, "dietary": ["Vegan"], "fulfillment_day": "2026-12-16",
    }).json()
    return week, banzo, tray


def order(client, week_id, offering_id, qty, who="Acme"):
    return client.post(f"/weeks/{week_id}/orders", json={
        "customer_name": who, "customer_email": "ops@example.com",
        "lines": [{"offering_id": offering_id, "quantity": qty}],
    })


def test_seeded_prospects(env):
    client, _ = env
    rs = client.get("/restaurants").json()
    assert len(rs) == 20 and all(r["status"] == "prospect" for r in rs)


def test_only_active_restaurants_can_list(env):
    client, _ = env
    week = client.post("/weeks", json={"week_of": "2026-12-14", "order_cutoff": "2026-12-11T17:00:00"}).json()
    rid = client.get("/restaurants").json()[0]["id"]
    r = client.post(f"/weeks/{week['id']}/offerings", json={
        "restaurant_id": rid, "name": "x", "serves": 1, "price_cents": 1, "fulfillment_day": "2026-12-14"})
    assert r.status_code == 409


def test_week_must_start_monday(env):
    client, _ = env
    r = client.post("/weeks", json={"week_of": "2026-12-15", "order_cutoff": "2026-12-11T17:00:00"})
    assert r.status_code == 400


def test_full_cycle_confirms_when_minimum_met(env):
    client, clock = env
    week, _, tray = setup_week(client)
    assert order(client, week["id"], tray["id"], 2).json()["total_cents"] == 24000
    assert order(client, week["id"], tray["id"], 2, "Beta Co").status_code == 201
    assert order(client, week["id"], tray["id"], 2).status_code == 409  # capacity 5
    menu = client.get(f"/weeks/{week['id']}/menu").json()
    assert menu[0]["units_remaining"] == 1 and menu[0]["dietary"] == ["vegan"]

    assert client.post(f"/weeks/{week['id']}/close").status_code == 409  # before cutoff
    clock.t = datetime(2026, 12, 11, 18, 0)
    assert order(client, week["id"], tray["id"], 1).status_code == 409  # after cutoff
    assert client.post(f"/weeks/{week['id']}/close").json() == {"confirmed": [tray["id"]], "cancelled": []}

    sheet = client.get(f"/weeks/{week['id']}/production").json()
    assert sheet[0]["restaurant"] == "Banzo"
    item = sheet[0]["items"][0]
    assert item["units"] == 4 and item["servings"] == 40 and item["status"] == "confirmed"
    assert sheet[0]["payout_cents"] == 48000


def test_cancelled_when_minimum_missed(env):
    client, clock = env
    week, _, tray = setup_week(client)
    placed = order(client, week["id"], tray["id"], 2).json()
    order(client, week["id"], tray["id"], 1)
    assert client.post(f"/orders/{placed['order_id']}/cancel?token={placed['token']}").status_code == 200
    clock.t = datetime(2026, 12, 12)
    assert client.post(f"/weeks/{week['id']}/close").json()["cancelled"] == [tray["id"]]
    assert client.get(f"/weeks/{week['id']}/production").json() == []
