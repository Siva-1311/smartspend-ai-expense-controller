"""Tiny SQLite data layer (standard library only). All queries are parameterised."""
import os
import sqlite3

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS transactions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    date        TEXT NOT NULL,                       -- ISO yyyy-mm-dd
    amount      REAL NOT NULL CHECK (amount > 0),
    type        TEXT NOT NULL CHECK (type IN ('expense', 'income')),
    category    TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_txn_date ON transactions(date);

CREATE TABLE IF NOT EXISTS budgets (
    category      TEXT PRIMARY KEY,
    monthly_limit REAL NOT NULL CHECK (monthly_limit > 0)
);

CREATE TABLE IF NOT EXISTS goals (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    target_amount REAL NOT NULL CHECK (target_amount > 0),
    saved_amount  REAL NOT NULL DEFAULT 0 CHECK (saved_amount >= 0),
    deadline      TEXT                               -- ISO yyyy-mm-dd or NULL
);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_app(app):
    path = app.config["DATABASE"]
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    app.teardown_appcontext(close_db)
    with app.app_context():
        get_db().executescript(SCHEMA)


# ---------------------------------------------------------------- transactions
def all_transactions():
    rows = get_db().execute(
        "SELECT id, date, amount, type, category, description FROM transactions ORDER BY date, id"
    ).fetchall()
    return [dict(r) for r in rows]


def transactions_for_month(month):
    rows = get_db().execute(
        "SELECT id, date, amount, type, category, description FROM transactions "
        "WHERE substr(date, 1, 7) = ? ORDER BY date DESC, id DESC",
        (month,),
    ).fetchall()
    return [dict(r) for r in rows]


def insert_transaction(date, amount, ttype, category, description):
    cur = get_db().execute(
        "INSERT INTO transactions (date, amount, type, category, description) VALUES (?, ?, ?, ?, ?)",
        (date, amount, ttype, category, description),
    )
    get_db().commit()
    return cur.lastrowid


def insert_many_transactions(rows):
    get_db().executemany(
        "INSERT INTO transactions (date, amount, type, category, description) VALUES (?, ?, ?, ?, ?)",
        [(r["date"], r["amount"], r["type"], r["category"], r["description"]) for r in rows],
    )
    get_db().commit()


def delete_transaction(txn_id):
    cur = get_db().execute("DELETE FROM transactions WHERE id = ?", (txn_id,))
    get_db().commit()
    return cur.rowcount > 0


def labelled_history(limit=2000):
    """(description, category) pairs the user has already labelled; used to personalise the categoriser."""
    rows = get_db().execute(
        "SELECT description, category FROM transactions "
        "WHERE type = 'expense' AND category != 'Other' AND description != '' "
        "ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [(r["description"], r["category"]) for r in rows]


# --------------------------------------------------------------------- budgets
def get_budgets():
    rows = get_db().execute("SELECT category, monthly_limit FROM budgets").fetchall()
    return {r["category"]: r["monthly_limit"] for r in rows}


def set_budget(category, limit):
    db = get_db()
    if limit <= 0:
        db.execute("DELETE FROM budgets WHERE category = ?", (category,))
    else:
        db.execute(
            "INSERT INTO budgets (category, monthly_limit) VALUES (?, ?) "
            "ON CONFLICT(category) DO UPDATE SET monthly_limit = excluded.monthly_limit",
            (category, limit),
        )
    db.commit()


# ----------------------------------------------------------------------- goals
def get_goals():
    rows = get_db().execute(
        "SELECT id, name, target_amount, saved_amount, deadline FROM goals ORDER BY id"
    ).fetchall()
    return [dict(r) for r in rows]


def get_goal(goal_id):
    row = get_db().execute(
        "SELECT id, name, target_amount, saved_amount, deadline FROM goals WHERE id = ?", (goal_id,)
    ).fetchone()
    return dict(row) if row else None


def insert_goal(name, target, saved, deadline):
    cur = get_db().execute(
        "INSERT INTO goals (name, target_amount, saved_amount, deadline) VALUES (?, ?, ?, ?)",
        (name, target, saved, deadline),
    )
    get_db().commit()
    return cur.lastrowid


def update_goal(goal_id, name, target, saved, deadline):
    cur = get_db().execute(
        "UPDATE goals SET name = ?, target_amount = ?, saved_amount = ?, deadline = ? WHERE id = ?",
        (name, target, saved, deadline, goal_id),
    )
    get_db().commit()
    return cur.rowcount > 0


def delete_goal(goal_id):
    cur = get_db().execute("DELETE FROM goals WHERE id = ?", (goal_id,))
    get_db().commit()
    return cur.rowcount > 0


def clear_all():
    db = get_db()
    db.executescript("DELETE FROM transactions; DELETE FROM budgets; DELETE FROM goals;")
    db.commit()
