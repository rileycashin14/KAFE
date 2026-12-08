"""Load DEMO data so the customer site has something to show.

The menu items below are invented placeholders, NOT real offerings from these
restaurants. Use a throwaway database:

    KAFE_DB=demo.db python -m scripts.demo_seed
    KAFE_DB=demo.db uvicorn kafe.app:app
"""
import os
from datetime import date, datetime, time, timedelta

os.environ["KAFE_AUTOSTART"] = "0"
from fastapi.testclient import TestClient  # noqa: E402

from kafe.app import create_app  # noqa: E402

SAMPLE = {
    "banzo": [
        ("Falafel & hummus tray", "Falafel, hummus, pita, tabbouleh and pickled veg.", 10, 12000, 3, 8, ["vegan"], 2),
        ("Chicken shawarma family meal", "Shawarma, rice, salad, garlic sauce, pita.", 4, 5200, 4, 12, ["halal"], 3),
    ],
    "upstairs-downstairs-catering": [
        ("Weekly meal-prep pack", "Five portioned lunches with rotating mains and sides.", 5, 6500, 5, 20, ["gluten-free"], 0),
        ("Roasted vegetable lasagna", "Full hotel pan, ready to reheat.", 12, 9500, 2, 6, ["vegetarian"], 2),
    ],
    "tutto-pasta": [("Baked ziti tray", "Ziti, red sauce, ricotta and mozzarella.", 10, 8500, 3, 10, ["vegetarian"], 1)],
    "just-veggiez": [("Plant-based taco bar", "Seasoned jackfruit, beans, rice, salsa, tortillas.", 10, 11000, 2, 6, ["vegan", "gluten-free"], 4)],
}


def main():
    client = TestClient(create_app(os.environ.get("KAFE_DB", "demo.db")))
    today = date.today()
    monday = today + timedelta(days=(7 - today.weekday()) or 7)
    cutoff = datetime.combine(monday - timedelta(days=3), time(17, 0))
    if cutoff <= datetime.now():  # too late for next week, use the one after
        monday += timedelta(days=7)
        cutoff += timedelta(days=7)
    week = client.post("/weeks", json={"week_of": monday.isoformat(), "order_cutoff": cutoff.isoformat()})
    if week.status_code == 409:
        print("Demo week already exists; nothing to do.")
        return
    week = week.json()
    ids = {r["slug"]: r["id"] for r in client.get("/restaurants").json()}
    for slug, items in SAMPLE.items():
        client.post(f"/restaurants/{ids[slug]}/status/active")
        for name, desc, serves, price, mn, mx, tags, day in items:
            r = client.post(f"/weeks/{week['id']}/offerings", json={
                "restaurant_id": ids[slug], "name": name, "description": desc, "serves": serves,
                "price_cents": price, "min_units": mn, "max_units": mx, "dietary": tags,
                "fulfillment_day": (monday + timedelta(days=day)).isoformat()})
            r.raise_for_status()
    print(f"Demo week of {monday} opened (order cutoff {cutoff}).")


if __name__ == "__main__":
    main()
