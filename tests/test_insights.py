from datetime import date

import seed_data
from ai_engine import insights


def txn(d, amount, category="Food & Dining", ttype="expense", desc=""):
    return {"date": d, "amount": amount, "type": ttype, "category": category, "description": desc}


def test_money_formatting_indian_grouping():
    assert insights.fmt_money(1234567) == "₹12,34,567"
    assert insights.fmt_money(950) == "₹950"
    assert insights.fmt_money(-1500) == "-₹1,500"


def test_month_helpers():
    assert insights.shift_month("2026-01", -1) == "2025-12"
    assert insights.shift_month("2026-12", 1) == "2027-01"
    assert insights.days_in_month("2028-02") == 29


def test_summary_and_breakdown():
    data = [txn("2026-12-01", 50000, "Salary", "income"), txn("2026-12-02", 600), txn("2026-12-03", 400, "Transport")]
    s = insights.month_summary(data, "2026-12")
    assert (s["income"], s["expense"], s["saved"]) == (50000, 1000, 49000)
    assert s["savings_rate"] == 98.0
    b = insights.category_breakdown(data, "2026-12")
    assert b[0]["category"] == "Food & Dining" and b[0]["share"] == 60.0


def test_empty_data_does_not_crash():
    dash = insights.build_dashboard([], {}, [], "2026-12", date(2026, 12, 15))
    assert dash["summary"]["expense"] == 0
    assert dash["health"]["label"] == "No data"


def test_anomaly_detection():
    data = [txn(f"2026-0{m}-05", a, "Shopping") for m, a in zip(range(1, 7), (900, 1000, 1100, 950, 1050, 1000))]
    data.append(txn("2026-12-10", 15000, "Shopping", desc="Fancy gadget"))
    found = insights.detect_anomalies(data, "2026-12")
    assert len(found) == 1 and found[0]["description"] == "Fancy gadget"


def test_recurring_detection():
    data = [txn(f"2026-{m:02d}-05", 649, "Subscriptions", desc="Netflix subscription") for m in range(8, 13)]
    data += [txn(f"2026-{m:02d}-{m + 5:02d}", 100 + m, "Food & Dining", desc="Cafe") for m in range(8, 13) for _ in range(3)]
    rec = insights.detect_recurring(data)
    assert [r["name"] for r in rec] == ["Netflix subscription"]
    assert rec[0]["annual_cost"] == 649 * 12


def test_forecast_never_below_spent_and_handles_past_month():
    data = [txn("2026-12-02", 3000), txn("2026-12-10", 2000)]
    fc = insights.forecast(data, "2026-12", date(2026, 12, 10))
    assert fc["is_current"] and fc["projected"] >= 5000
    past = insights.forecast(data, "2026-12", date(2027, 3, 1))
    assert not past["is_current"] and past["projected"] == 5000


def test_budget_status_levels():
    data = [txn("2026-12-02", 900, "Food & Dining"), txn("2026-12-03", 450, "Transport"), txn("2026-12-04", 100, "Shopping")]
    rows = {r["category"]: r["status"] for r in insights.budget_status(
        data, {"Food & Dining": 800, "Transport": 500, "Shopping": 1000}, "2026-12")}
    assert rows == {"Food & Dining": "over", "Transport": "warning", "Shopping": "ok"}


def test_goal_plan_and_zero_division():
    data = [txn("2026-12-01", 50000, "Salary", "income"), txn("2026-12-02", 40000, "Rent")]
    summary = insights.month_summary(data, "2026-12")
    goals = [{"id": 1, "name": "Bike", "target_amount": 30000, "saved_amount": 0, "deadline": "2027-04-01"},
             {"id": 2, "name": "Done", "target_amount": 100, "saved_amount": 100, "deadline": None}]
    plan = insights.savings_plan(data, goals, "2026-12", date(2026, 12, 15), summary)
    bike, done = plan["goals"]
    assert bike["months_needed"] == 3 and bike["required_monthly"] == 7500 and bike["on_track"] is True
    assert done["months_needed"] == 0


def test_suggestions_on_demo_data_are_sensible():
    today = date(2026, 12, 15)
    demo = seed_data.generate(today)
    dash = insights.build_dashboard(demo["transactions"], demo["budgets"], demo["goals"], "2026-12", today)
    assert dash["suggestions"] and dash["potential_monthly_saving"] > 0
    assert 0 <= dash["health"]["score"] <= 100
    assert any(a["description"].startswith("Amazon - noise") for a in dash["anomalies"])
    assert any("Netflix" in r["name"] for r in dash["recurring"])
    # no suggestion should leak the internal dedupe key
    assert all("key" not in s for s in dash["suggestions"])
