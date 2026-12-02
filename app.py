"""SmartSpend - AI expense controller & smart savings system (Flask app + JSON API)."""
from __future__ import annotations

import csv
import io
import math
import re
from datetime import date

from flask import Flask, Response, jsonify, render_template, request

import database as db
from ai_engine import advisor, categorizer, insights
from config import Config

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
CSV_FIELDS = ["date", "amount", "type", "category", "description"]
MAX_IMPORT_ROWS = 5000


def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)
    db.init_app(app)
    register_routes(app)
    return app


# ------------------------------------------------------------------ helpers
def _err(message, status=400):
    return jsonify(error=message), status


def _month_arg(default: str) -> str:
    value = request.args.get("month", "")
    return value if MONTH_RE.match(value) else default


def _today_arg() -> date:
    """The browser sends its own local date so server/client time zones can't disagree."""
    raw = request.args.get("today", "")
    try:
        return date.fromisoformat(raw) if raw else date.today()
    except ValueError:
        return date.today()


def _number(value, field, allow_zero=False, maximum=1e9):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a number")
    if not math.isfinite(number) or number < 0 or (number == 0 and not allow_zero) or number > maximum:
        raise ValueError(f"{field} must be a positive number")
    return round(number, 2)


def _iso_date(value, field="date"):
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise ValueError(f"{field} must be YYYY-MM-DD")


def clean_transaction(payload: dict, history) -> dict:
    """Validate one transaction; auto-categorise expenses when no category is given."""
    ttype = str(payload.get("type", "expense")).lower()
    if ttype not in ("expense", "income"):
        raise ValueError("type must be 'expense' or 'income'")
    amount = _number(payload.get("amount"), "amount")
    when = _iso_date(payload.get("date") or date.today().isoformat())
    description = str(payload.get("description") or "").strip()[:200]
    category = str(payload.get("category") or "").strip()[:40]

    if ttype == "expense":
        if not category:
            category = categorizer.categorize(description, history)["category"]
        elif category not in categorizer.CATEGORIES:
            raise ValueError("unknown category")
    else:
        category = category or "Other Income"
    return {"date": when, "amount": amount, "type": ttype, "category": category, "description": description}


def _csv_safe(value) -> str:
    """Neutralise spreadsheet formula injection when exporting."""
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def build_dashboard_payload(app, month, today):
    data = insights.build_dashboard(db.all_transactions(), db.get_budgets(), db.get_goals(), month, today,
                                    cur=app.config["CURRENCY"])
    data["currency"] = app.config["CURRENCY"]
    data["categories"] = categorizer.CATEGORIES
    data["income_categories"] = categorizer.INCOME_CATEGORIES
    data["has_data"] = bool(db.get_db().execute("SELECT 1 FROM transactions LIMIT 1").fetchone())
    return data


# ------------------------------------------------------------------- routes
def register_routes(app: Flask):
    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        return resp

    @app.errorhandler(404)
    def not_found(_e):
        return _err("not found", 404) if request.path.startswith("/api/") else ("Not found", 404)

    @app.errorhandler(405)
    def bad_method(_e):
        return _err("method not allowed", 405)

    @app.errorhandler(413)
    def too_large(_e):
        return _err("file too large (max 2 MB)", 413)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/health")
    def health():
        return jsonify(status="ok")

    # ---- dashboard
    @app.get("/api/dashboard")
    def dashboard():
        today = _today_arg()
        month = _month_arg(insights.month_of_date(today))
        return jsonify(build_dashboard_payload(app, month, today))

    # ---- transactions
    @app.get("/api/transactions")
    def list_transactions():
        month = _month_arg(insights.month_of_date(_today_arg()))
        return jsonify(transactions=db.transactions_for_month(month))

    @app.post("/api/transactions")
    def add_transaction():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return _err("JSON body required")
        try:
            txn = clean_transaction(payload, db.labelled_history())
        except ValueError as exc:
            return _err(str(exc))
        txn["id"] = db.insert_transaction(txn["date"], txn["amount"], txn["type"], txn["category"], txn["description"])
        return jsonify(txn), 201

    @app.delete("/api/transactions/<int:txn_id>")
    def remove_transaction(txn_id):
        return (jsonify(ok=True) if db.delete_transaction(txn_id) else _err("not found", 404))

    @app.post("/api/categorize")
    def categorize():
        payload = request.get_json(silent=True) or {}
        description = str(payload.get("description", ""))[:200]
        return jsonify(categorizer.categorize(description, db.labelled_history()))

    # ---- budgets
    @app.get("/api/budgets")
    def list_budgets():
        return jsonify(budgets=db.get_budgets())

    @app.put("/api/budgets")
    def put_budget():
        payload = request.get_json(silent=True) or {}
        category = payload.get("category")
        if category not in categorizer.CATEGORIES:
            return _err("unknown category")
        try:
            limit = _number(payload.get("monthly_limit", 0), "monthly_limit", allow_zero=True)
        except ValueError as exc:
            return _err(str(exc))
        db.set_budget(category, limit)  # 0 removes the budget
        return jsonify(budgets=db.get_budgets())

    # ---- goals
    @app.get("/api/goals")
    def list_goals():
        return jsonify(goals=db.get_goals())

    @app.post("/api/goals")
    def add_goal():
        payload = request.get_json(silent=True) or {}
        name = str(payload.get("name", "")).strip()[:80]
        if not name:
            return _err("name is required")
        try:
            target = _number(payload.get("target_amount"), "target_amount")
            saved = _number(payload.get("saved_amount", 0), "saved_amount", allow_zero=True)
            deadline = _iso_date(payload["deadline"], "deadline") if payload.get("deadline") else None
        except ValueError as exc:
            return _err(str(exc))
        goal_id = db.insert_goal(name, target, saved, deadline)
        return jsonify(db.get_goal(goal_id)), 201

    @app.patch("/api/goals/<int:goal_id>")
    def patch_goal(goal_id):
        goal = db.get_goal(goal_id)
        if not goal:
            return _err("not found", 404)
        payload = request.get_json(silent=True) or {}
        try:
            name = str(payload.get("name", goal["name"])).strip()[:80] or goal["name"]
            target = _number(payload.get("target_amount", goal["target_amount"]), "target_amount")
            saved = goal["saved_amount"]
            if "saved_amount" in payload:
                saved = _number(payload["saved_amount"], "saved_amount", allow_zero=True)
            if "add_amount" in payload:
                saved = round(saved + _number(payload["add_amount"], "add_amount"), 2)
            deadline = goal["deadline"]
            if "deadline" in payload:
                deadline = _iso_date(payload["deadline"], "deadline") if payload["deadline"] else None
        except ValueError as exc:
            return _err(str(exc))
        db.update_goal(goal_id, name, target, saved, deadline)
        return jsonify(db.get_goal(goal_id))

    @app.delete("/api/goals/<int:goal_id>")
    def remove_goal(goal_id):
        return (jsonify(ok=True) if db.delete_goal(goal_id) else _err("not found", 404))

    # ---- CSV import / export
    @app.get("/api/export")
    def export_csv():
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(CSV_FIELDS)
        for t in db.all_transactions():
            writer.writerow([t["date"], t["amount"], t["type"], _csv_safe(t["category"]), _csv_safe(t["description"])])
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=transactions.csv"})

    @app.post("/api/import")
    def import_csv():
        upload = request.files.get("file")
        if not upload:
            return _err("attach a CSV file in the 'file' field")
        try:
            text = upload.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            return _err("file must be UTF-8 encoded")
        reader = csv.DictReader(io.StringIO(text))
        if not reader.fieldnames or not {"date", "amount"} <= {f.strip().lower() for f in reader.fieldnames}:
            return _err("CSV needs at least 'date' and 'amount' columns")

        history = db.labelled_history()
        good, errors = [], []
        for line_no, row in enumerate(reader, start=2):
            if len(good) + len(errors) >= MAX_IMPORT_ROWS:
                errors.append(f"stopped after {MAX_IMPORT_ROWS} rows")
                break
            row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            try:
                good.append(clean_transaction(row, history))
            except ValueError as exc:
                if len(errors) < 10:
                    errors.append(f"line {line_no}: {exc}")
        if good:
            db.insert_many_transactions(good)
        return jsonify(imported=len(good), skipped=len(errors), errors=errors)

    # ---- demo data / reset
    @app.post("/api/demo-data")
    def demo_data():
        import seed_data
        if db.all_transactions():
            return _err("demo data can only be loaded into an empty database", 409)
        seed_data.load_into_db(seed_data.generate(_today_arg()))
        return jsonify(ok=True)

    @app.post("/api/clear")
    def clear():
        payload = request.get_json(silent=True) or {}
        if payload.get("confirm") != "DELETE":
            return _err("send {\"confirm\": \"DELETE\"} to wipe all data")
        db.clear_all()
        return jsonify(ok=True)

    # ---- AI coach
    @app.post("/api/chat")
    def chat():
        payload = request.get_json(silent=True) or {}
        question = str(payload.get("message", "")).strip()[:500]
        if not question:
            return _err("message is required")
        today = _today_arg()
        month = payload.get("month") if MONTH_RE.match(str(payload.get("month", ""))) else insights.month_of_date(today)
        dash = build_dashboard_payload(app, month, today)
        return jsonify(advisor.answer(question, dash, app.config["CURRENCY"],
                                      app.config["ANTHROPIC_API_KEY"], app.config["ANTHROPIC_MODEL"]))


if __name__ == "__main__":
    import os
    create_app().run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 5000)),
                     debug=os.environ.get("FLASK_DEBUG") == "1")
