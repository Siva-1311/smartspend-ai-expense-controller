"""Deterministic demo data: ~6 months of realistic Indian household spending.

    python seed_data.py            # load demo data into an empty database
    python seed_data.py --reset    # wipe everything first, then load
    python seed_data.py --csv sample_data/sample_transactions.csv   # just write a CSV
"""
from __future__ import annotations

import argparse
import csv
import random
from datetime import date

from ai_engine.insights import month_of_date, shift_month


def generate(today: date, months: int = 6, seed: int = 42) -> dict:
    rng = random.Random(seed)
    txns = []
    current = month_of_date(today)

    def add(month, day, amount, ttype, category, description):
        d = f"{month}-{min(day, 28):02d}"
        if d > today.isoformat():
            return
        txns.append({"date": d, "amount": round(float(amount), 2), "type": ttype,
                     "category": category, "description": description})

    for i in range(months - 1, -1, -1):
        month = shift_month(current, -i)
        recent = months - 1 - i  # 0 (oldest) .. months-1 (current)

        add(month, 1, 65000, "income", "Salary", "Monthly salary")
        if rng.random() < 0.5:
            add(month, 18, rng.randint(8, 15) * 1000, "income", "Freelance", "Freelance project payment")

        add(month, 3, 18000, "expense", "Rent", "House rent")
        add(month, 10, rng.randint(1500, 2400), "expense", "Bills & Utilities", "Electricity bill")
        add(month, 12, 999, "expense", "Bills & Utilities", "Jio Fiber broadband")
        add(month, 15, 399, "expense", "Bills & Utilities", "Airtel mobile recharge")
        add(month, 5, 649, "expense", "Subscriptions", "Netflix subscription")
        add(month, 6, 119, "expense", "Subscriptions", "Spotify premium")
        add(month, 2, 1200, "expense", "Subscriptions", "Gym membership")

        for _ in range(rng.randint(6, 8)):
            add(month, rng.randint(1, 28), rng.randint(400, 1800), "expense", "Groceries",
                rng.choice(["BigBasket order", "Blinkit groceries", "DMart monthly stock", "Vegetables and fruits"]))

        # eating out creeps up over time so the dashboard has a story to tell
        for _ in range(10 + recent * 2 + rng.randint(0, 3)):
            add(month, rng.randint(1, 28), rng.randint(150, 650), "expense", "Food & Dining",
                rng.choice(["Swiggy dinner", "Zomato lunch", "Cafe coffee", "Dominos pizza", "Biryani house"]))

        for _ in range(rng.randint(8, 12)):
            add(month, rng.randint(1, 28), rng.randint(80, 600), "expense", "Transport",
                rng.choice(["Uber ride", "Ola cab", "Metro card recharge", "Petrol", "Rapido bike"]))

        for _ in range(rng.randint(2, 3)):
            add(month, rng.randint(1, 28), rng.randint(500, 3000), "expense", "Shopping",
                rng.choice(["Amazon order", "Myntra clothes", "Flipkart order", "Decathlon shoes"]))

        for _ in range(rng.randint(2, 4)):
            add(month, rng.randint(1, 28), rng.randint(300, 900), "expense", "Entertainment",
                rng.choice(["PVR movie tickets", "BookMyShow event", "Bowling night", "Steam game"]))

        for _ in range(rng.randint(1, 2)):
            add(month, rng.randint(1, 28), rng.randint(200, 900), "expense", "Health",
                rng.choice(["Apollo pharmacy", "Medicines", "Dental checkup"]))

        if rng.random() < 0.3:
            add(month, rng.randint(1, 28), 499, "expense", "Education", "Udemy course")
        if rng.random() < 0.2:
            add(month, rng.randint(1, 28), rng.randint(4000, 7500), "expense", "Travel", "Weekend trip hotel")

    # one unusual purchase in the current month, so the anomaly detector has something to find
    add(current, max(today.day - 1, 1), 12999, "expense", "Shopping", "Amazon - noise cancelling headphones")

    budgets = {"Food & Dining": 6000, "Groceries": 8000, "Transport": 4000, "Shopping": 5000,
               "Entertainment": 2000, "Subscriptions": 2500}
    goals = [
        {"name": "Emergency fund", "target_amount": 150000, "saved_amount": 42000,
         "deadline": f"{shift_month(current, 12)}-01"},
        {"name": "Goa trip", "target_amount": 40000, "saved_amount": 12500,
         "deadline": f"{shift_month(current, 6)}-01"},
    ]
    txns.sort(key=lambda t: t["date"])
    return {"transactions": txns, "budgets": budgets, "goals": goals}


def write_csv(path: str, today: date | None = None):
    data = generate(today or date.today())
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["date", "amount", "type", "category", "description"])
        writer.writeheader()
        writer.writerows(data["transactions"])
    return len(data["transactions"])


def load_into_db(data: dict):
    import database as db
    db.insert_many_transactions(data["transactions"])
    for category, limit in data["budgets"].items():
        db.set_budget(category, limit)
    for g in data["goals"]:
        db.insert_goal(g["name"], g["target_amount"], g["saved_amount"], g["deadline"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="delete all existing data first")
    parser.add_argument("--csv", metavar="PATH", help="write a sample CSV instead of touching the database")
    args = parser.parse_args()

    if args.csv:
        print(f"Wrote {write_csv(args.csv)} rows to {args.csv}")
    else:
        from app import create_app
        import database as db
        app = create_app()
        with app.app_context():
            if args.reset:
                db.clear_all()
            elif db.all_transactions():
                raise SystemExit("Database already has data. Use --reset to replace it.")
            load_into_db(generate(date.today()))
            print("Demo data loaded.")
