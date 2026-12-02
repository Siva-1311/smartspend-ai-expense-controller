"""Analytics + advice engine.

Pure functions only (no Flask / DB imports) so everything is easy to unit-test.
A transaction is a dict: {"date": "YYYY-MM-DD", "amount": float, "type": "expense"|"income",
                          "category": str, "description": str}

What lives here
  * month summaries, category breakdown, trends, daily spend
  * anomaly detection (statistical outliers per category)
  * recurring-payment / subscription detection
  * month-end forecast (blends run-rate with your recent history)
  * budget tracking
  * a ranked list of personalised suggestions with an estimated monthly saving
  * a 50/30/20 savings plan, what-if scenarios and goal ETAs
  * a 0-100 financial health score
"""
from __future__ import annotations

import calendar
import math
import re
import statistics
from collections import defaultdict
from datetime import date

ESSENTIAL = {"Rent", "Groceries", "Bills & Utilities", "Health", "Transport", "Education"}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "good": 3}


# ------------------------------------------------------------------ helpers
def fmt_money(x: float, cur: str = "₹") -> str:
    """Indian digit grouping: 1234567 -> ₹12,34,567."""
    n = int(round(abs(x)))
    s = str(n)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return ("-" if x < 0 and n else "") + cur + s


def month_of_date(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def shift_month(month: str, delta: int) -> str:
    y, m = int(month[:4]), int(month[5:7])
    idx = y * 12 + (m - 1) + delta
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def days_in_month(month: str) -> int:
    return calendar.monthrange(int(month[:4]), int(month[5:7]))[1]


def _expenses(txns, month=None):
    return [t for t in txns if t["type"] == "expense" and (month is None or t["date"][:7] == month)]


def _safe_pct(part: float, whole: float) -> float:
    return round(part / whole * 100, 1) if whole else 0.0


# ---------------------------------------------------------------- summaries
def month_summary(txns, month):
    income = sum(t["amount"] for t in txns if t["type"] == "income" and t["date"][:7] == month)
    expense = sum(t["amount"] for t in _expenses(txns, month))
    saved = income - expense
    return {
        "month": month,
        "income": round(income, 2),
        "expense": round(expense, 2),
        "saved": round(saved, 2),
        "savings_rate": round(saved / income * 100, 1) if income > 0 else 0.0,
    }


def category_breakdown(txns, month):
    totals = defaultdict(float)
    for t in _expenses(txns, month):
        totals[t["category"]] += t["amount"]
    total = sum(totals.values())
    rows = [{"category": c, "amount": round(a, 2), "share": _safe_pct(a, total)} for c, a in totals.items()]
    rows.sort(key=lambda r: -r["amount"])
    return rows


def monthly_trend(txns, month, n=6):
    out = []
    for i in range(n - 1, -1, -1):
        m = shift_month(month, -i)
        s = month_summary(txns, m)
        out.append({"month": m, "income": s["income"], "expense": s["expense"]})
    return out


def daily_spend(txns, month):
    days = [0.0] * days_in_month(month)
    for t in _expenses(txns, month):
        days[int(t["date"][8:10]) - 1] += t["amount"]
    return [{"day": i + 1, "amount": round(v, 2)} for i, v in enumerate(days)]


# ---------------------------------------------------------------- anomalies
def detect_anomalies(txns, month, limit=5):
    """Flag expenses far above what you normally spend in that category (history before `month`)."""
    start = month + "-01"
    history = defaultdict(list)
    for t in _expenses(txns):
        if t["date"] < start:
            history[t["category"]].append(t["amount"])

    found = []
    for t in _expenses(txns, month):
        past = history.get(t["category"], [])
        if len(past) < 4:
            continue
        mean = statistics.fmean(past)
        spread = statistics.pstdev(past)
        if t["amount"] > mean + 2.5 * spread and t["amount"] >= 1.5 * mean:
            found.append({
                "id": t.get("id"),
                "date": t["date"],
                "category": t["category"],
                "description": t["description"],
                "amount": t["amount"],
                "typical": round(mean, 2),
                "ratio": round(t["amount"] / mean, 1),
            })
    found.sort(key=lambda a: -a["ratio"])
    return found[:limit]


# ------------------------------------------------------------ subscriptions
def _normalise_name(description: str) -> str:
    s = re.sub(r"[0-9]+", " ", description.lower())
    s = re.sub(r"[^a-z& ]+", " ", s)
    return " ".join(s.split())


def detect_recurring(txns):
    """Payments that repeat about once a month for a similar amount (subscriptions, rent, EMIs...)."""
    groups = defaultdict(list)
    for t in _expenses(txns):
        key = _normalise_name(t["description"])
        if key:
            groups[key].append(t)

    out = []
    for items in groups.values():
        months = {t["date"][:7] for t in items}
        if len(months) < 3 or len(items) > len(months) * 1.5:
            continue
        amounts = [t["amount"] for t in items]
        median = statistics.median(amounts)
        close = sum(1 for a in amounts if abs(a - median) <= 0.15 * median)
        if median <= 0 or close < 0.8 * len(amounts):
            continue
        latest = max(items, key=lambda t: t["date"])
        out.append({
            "name": latest["description"],
            "category": latest["category"],
            "monthly_cost": round(median, 2),
            "annual_cost": round(median * 12, 2),
            "months_seen": len(months),
            "essential": latest["category"] in ESSENTIAL,
        })
    out.sort(key=lambda r: -r["monthly_cost"])
    return out


# ----------------------------------------------------------------- forecast
def forecast(txns, month, today: date):
    summary = month_summary(txns, month)
    spent = summary["expense"]
    income = summary["income"]
    dim = days_in_month(month)

    if month != month_of_date(today):
        return {"is_current": False, "spent": spent, "projected": spent, "days_left": 0,
                "daily_average": round(spent / dim, 2), "safe_daily_budget": None,
                "projected_saving": round(income - spent, 2) if income else None}

    elapsed = max(today.day, 1)
    run_rate = spent / elapsed * dim
    totals, so_far = [], []
    for i in (1, 2, 3):
        pm = shift_month(month, -i)
        total = sum(t["amount"] for t in _expenses(txns, pm))
        if total > 0:
            totals.append(total)
            so_far.append(sum(t["amount"] for t in _expenses(txns, pm) if int(t["date"][8:10]) <= elapsed))
    if totals:
        # Early in the month the run-rate is misleading (rent & bills are front-loaded), so also compare with
        # what you *normally* spend after this day, and shift weight to the live run-rate as the month goes on.
        history_projection = spent + max(statistics.fmean(totals) - statistics.fmean(so_far), 0.0)
        weight = elapsed / dim
        projected = weight * run_rate + (1 - weight) * history_projection
    else:
        projected = run_rate
    projected = max(projected, spent)
    days_left = dim - elapsed

    return {
        "is_current": True,
        "spent": spent,
        "projected": round(projected, 2),
        "days_left": days_left,
        "daily_average": round(spent / elapsed, 2),
        "safe_daily_budget": round(max(income - spent, 0) / max(days_left, 1), 2) if income > 0 else None,
        "projected_saving": round(income - projected, 2) if income > 0 else None,
    }


# ------------------------------------------------------------------ budgets
def budget_status(txns, budgets, month):
    spent_by_cat = defaultdict(float)
    for t in _expenses(txns, month):
        spent_by_cat[t["category"]] += t["amount"]
    rows = []
    for category, limit in budgets.items():
        spent = spent_by_cat.get(category, 0.0)
        pct = _safe_pct(spent, limit)
        status = "over" if spent > limit else "warning" if spent >= 0.8 * limit else "ok"
        rows.append({"category": category, "limit": limit, "spent": round(spent, 2), "pct": pct, "status": status})
    rows.sort(key=lambda r: -r["pct"])
    return rows


# -------------------------------------------------------------- suggestions
def generate_suggestions(txns, month, summary, breakdown, budget_rows, anomalies, recurring, fc, cur="₹"):
    m = lambda x: fmt_money(x, cur)  # noqa: E731
    income, expense = summary["income"], summary["expense"]
    items = []

    def add(severity, title, detail, saving=0.0, key=None):
        items.append({"severity": severity, "title": title, "detail": detail,
                      "saving": round(max(saving, 0.0), 2), "key": key})

    if income == 0 and expense > 0:
        add("low", "Add your income to unlock savings insights",
            "Record your salary or other income for this month so savings rate, forecast and the 50/30/20 plan can be calculated.")

    for row in budget_rows:
        if row["status"] == "over":
            over = row["spent"] - row["limit"]
            add("high", f"{row['category']} is over budget",
                f"You've spent {m(row['spent'])} against a {m(row['limit'])} limit ({m(over)} over). "
                f"Hold off on non-essential {row['category'].lower()} spending for the rest of the month.",
                saving=over, key=row["category"])
        elif row["status"] == "warning":
            add("medium", f"{row['category']} budget is {row['pct']:.0f}% used",
                f"Only {m(row['limit'] - row['spent'])} left in this category.")

    if fc["is_current"] and income > 0 and fc["projected_saving"] is not None:
        if fc["projected_saving"] < 0:
            add("high", f"On track to overspend by {m(-fc['projected_saving'])} this month",
                f"Projected spending is {m(fc['projected'])} vs {m(income)} income. "
                + (f"Keep daily spending under {m(fc['safe_daily_budget'])} to stay in the green." if fc["safe_daily_budget"] else ""))
        elif fc["projected_saving"] < 0.2 * income:
            add("medium", "Projected savings are below the 20% target",
                f"At the current pace you'll save about {m(fc['projected_saving'])} ({_safe_pct(fc['projected_saving'], income):.0f}% of income).")

    # categories running well above their own recent average
    for row in breakdown:
        prev = [sum(t["amount"] for t in _expenses(txns, shift_month(month, -i)) if t["category"] == row["category"])
                for i in (1, 2, 3)]
        prev = [p for p in prev if p > 0]
        if not prev:
            continue
        avg = statistics.fmean(prev)
        if row["amount"] > 1.25 * avg and row["amount"] - avg >= max(500, 0.02 * income):
            jump = (row["amount"] / avg - 1) * 100
            discretionary = row["category"] not in ESSENTIAL
            add("medium", f"{row['category']} is up {jump:.0f}% on your 3-month average",
                f"{m(row['amount'])} this month vs about {m(avg)} usually."
                + (" Getting back to your normal level would save the difference." if discretionary else ""),
                saving=(row["amount"] - avg) if discretionary else 0, key=row["category"])

    # the biggest discretionary lever
    wants = [r for r in breakdown if r["category"] not in ESSENTIAL]
    if wants and expense > 0 and wants[0]["share"] >= 25:
        top = wants[0]
        add("medium", f"{top['category']} is your biggest flexible expense",
            f"It makes up {top['share']:.0f}% of your spending ({m(top['amount'])}). "
            f"Trimming it by 15% would free up about {m(top['amount'] * 0.15)} a month.",
            saving=top["amount"] * 0.15, key=top["category"])

    food_txns = [t for t in _expenses(txns, month) if t["category"] == "Food & Dining"]
    if len(food_txns) >= 12:
        add("low", f"{len(food_txns)} eating-out / delivery orders this month",
            "Planning a few home-cooked meals or batching orders into fewer delivery days cuts both fees and impulse spend.",
            key="Food & Dining")

    optional = [r for r in recurring if not r["essential"]]
    if optional:
        total = sum(r["monthly_cost"] for r in optional)
        names = ", ".join(r["name"] for r in optional[:3])
        add("medium" if total >= 0.03 * max(income, 1) else "low",
            f"{len(optional)} recurring subscriptions cost {m(total)}/month ({m(total * 12)}/year)",
            f"Includes {names}. Cancelling the ones you rarely use — even a quarter of them — saves about {m(total * 0.25)} a month.",
            saving=total * 0.25, key="__subs__")

    for a in anomalies[:2]:
        add("medium", f"Unusual {a['category']} charge: {a['description'] or 'no description'}",
            f"{m(a['amount'])} on {a['date']} is {a['ratio']}× your typical {m(a['typical'])} for this category. "
            "Make sure it's genuine; if it's a one-off, no action is needed.")

    if income > 0:
        rate = summary["savings_rate"]
        target = 0.2 * income
        if rate < 10:
            add("high", f"Savings rate is only {rate:.0f}%",
                f"The common 50/30/20 guideline aims for 20% ({m(target)}). You're {m(target - summary['saved'])} short — "
                "start by cutting the flexible categories above and automating a transfer on payday.")
        elif rate < 20:
            add("medium", f"Savings rate is {rate:.0f}% — close to the 20% target",
                f"Another {m(target - summary['saved'])} a month gets you there.")
        else:
            add("good", f"Great job — you're saving {rate:.0f}% of your income",
                "Consider automating this into an emergency fund first, then long-term investments.")

    avg_exp = [month_summary(txns, shift_month(month, -i))["expense"] for i in range(0, 3)]
    avg_exp = [e for e in avg_exp if e > 0]
    if avg_exp:
        add("low", "Build a 3-month emergency fund",
            f"Based on your recent spending, aim for roughly {m(statistics.fmean(avg_exp) * 3)} in an easy-access account.")

    items.sort(key=lambda s: (SEVERITY_ORDER[s["severity"]], -s["saving"]))
    items = items[:9]

    # avoid double counting: one saving figure per category / the subscription bucket
    best = {}
    for s in items:
        if s["saving"] > 0:
            k = s["key"] or s["title"]
            best[k] = max(best.get(k, 0), s["saving"])
    potential = round(sum(best.values()), 2)
    for s in items:
        s.pop("key", None)
    return items, potential


# ------------------------------------------------------- savings plan / goals
def savings_plan(txns, goals, month, today: date, summary):
    income = summary["income"]
    breakdown = category_breakdown(txns, month)
    needs = sum(r["amount"] for r in breakdown if r["category"] in ESSENTIAL)
    wants = sum(r["amount"] for r in breakdown if r["category"] not in ESSENTIAL)
    saved = max(summary["saved"], 0.0)

    scenarios = []
    flexible = [r for r in breakdown if r["category"] not in ESSENTIAL][:3]
    for r in flexible:
        for pct in (10, 20):
            monthly = r["amount"] * pct / 100
            scenarios.append({"label": f"Cut {r['category']} by {pct}%", "monthly": round(monthly, 2),
                              "yearly": round(monthly * 12, 2)})
    if wants:
        scenarios.append({"label": "Trim all flexible spending by 15%", "monthly": round(wants * 0.15, 2),
                          "yearly": round(wants * 0.15 * 12, 2)})

    capacity = saved if saved > 0 else 0.2 * income
    goal_rows = []
    for g in goals:
        remaining = max(g["target_amount"] - g["saved_amount"], 0.0)
        months_needed = math.ceil(remaining / capacity) if capacity > 0 and remaining > 0 else (0 if remaining == 0 else None)
        required = None
        on_track = None
        if g.get("deadline") and remaining > 0:
            try:
                dl = date.fromisoformat(g["deadline"])
                months_left = max((dl.year - today.year) * 12 + dl.month - today.month, 1)
                required = round(remaining / months_left, 2)
                on_track = capacity >= required
            except ValueError:
                pass
        goal_rows.append({**g, "remaining": round(remaining, 2),
                          "progress": _safe_pct(g["saved_amount"], g["target_amount"]),
                          "months_needed": months_needed, "required_monthly": required, "on_track": on_track})

    return {
        "income": income,
        "needs": round(needs, 2), "wants": round(wants, 2), "savings": round(saved, 2),
        "needs_pct": _safe_pct(needs, income), "wants_pct": _safe_pct(wants, income), "savings_pct": _safe_pct(saved, income),
        "targets": {"needs": 50, "wants": 30, "savings": 20},
        "recommended_monthly_saving": round(0.2 * income, 2),
        "scenarios": scenarios,
        "goals": goal_rows,
    }


# -------------------------------------------------------------- health score
def health_score(summary, plan, budget_rows, anomalies):
    if summary["income"] == 0 and summary["expense"] == 0:
        return {"score": 0, "label": "No data"}
    savings_part = min(max(summary["savings_rate"], 0) / 20, 1) * 40
    if budget_rows:
        ok = sum(1 for r in budget_rows if r["status"] != "over")
        budget_part = ok / len(budget_rows) * 30
    else:
        budget_part = 15
    wants_pct = plan["wants_pct"]
    wants_part = 15 if wants_pct <= 30 else max(0.0, 15 * (60 - wants_pct) / 30)
    stability_part = max(0, 15 - 5 * len(anomalies))
    score = round(savings_part + budget_part + wants_part + stability_part)
    score = max(0, min(100, score))
    label = "Excellent" if score >= 80 else "Good" if score >= 60 else "Fair" if score >= 40 else "Needs attention"
    return {"score": score, "label": label}


# ---------------------------------------------------------------- dashboard
def build_dashboard(txns, budgets, goals, month, today: date, cur="₹"):
    summary = month_summary(txns, month)
    prev = month_summary(txns, shift_month(month, -1))
    summary["expense_change_pct"] = (
        round((summary["expense"] - prev["expense"]) / prev["expense"] * 100, 1) if prev["expense"] > 0 else None
    )

    breakdown = category_breakdown(txns, month)
    budget_rows = budget_status(txns, budgets, month)
    anomalies = detect_anomalies(txns, month)
    recurring = detect_recurring(txns)
    fc = forecast(txns, month, today)
    suggestions, potential = generate_suggestions(txns, month, summary, breakdown, budget_rows, anomalies, recurring, fc, cur)
    plan = savings_plan(txns, goals, month, today, summary)

    return {
        "month": month,
        "summary": summary,
        "breakdown": breakdown,
        "trend": monthly_trend(txns, month),
        "daily": daily_spend(txns, month),
        "budgets": budget_rows,
        "anomalies": anomalies,
        "recurring": recurring,
        "forecast": fc,
        "suggestions": suggestions,
        "potential_monthly_saving": potential,
        "plan": plan,
        "health": health_score(summary, plan, budget_rows, anomalies),
    }
