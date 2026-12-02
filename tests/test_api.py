import io


def post(client, path, **kw):
    return client.post(path, **kw)


def test_health_and_index(client):
    assert client.get("/api/health").json == {"status": "ok"}
    page = client.get("/")
    assert page.status_code == 200 and b"SmartSpend" in page.data
    assert client.get("/api/nope").status_code == 404


def test_add_transaction_auto_categorises(client):
    r = post(client, "/api/transactions", json={"amount": 320, "description": "Swiggy dinner", "date": "2026-12-03"})
    assert r.status_code == 201 and r.json["category"] == "Food & Dining"
    listed = client.get("/api/transactions?month=2026-12").json["transactions"]
    assert len(listed) == 1


def test_validation(client):
    bad = [{"amount": -5}, {"amount": "abc"}, {"amount": 10, "date": "31-12-2026"},
           {"amount": 10, "type": "gift"}, {"amount": 10, "category": "Made up"}, {"amount": float("inf")}]
    for payload in bad:
        assert post(client, "/api/transactions", json=payload).status_code == 400, payload
    assert post(client, "/api/transactions", data="not json").status_code == 400


def test_delete_transaction(client):
    tid = post(client, "/api/transactions", json={"amount": 10, "description": "tea"}).json["id"]
    assert client.delete(f"/api/transactions/{tid}").status_code == 200
    assert client.delete(f"/api/transactions/{tid}").status_code == 404


def test_budgets_roundtrip_and_removal(client):
    assert client.put("/api/budgets", json={"category": "Transport", "monthly_limit": 3000}).json["budgets"] == {"Transport": 3000}
    assert client.put("/api/budgets", json={"category": "Transport", "monthly_limit": 0}).json["budgets"] == {}
    assert client.put("/api/budgets", json={"category": "Nope", "monthly_limit": 5}).status_code == 400


def test_goals_crud(client):
    g = post(client, "/api/goals", json={"name": "Bike", "target_amount": 50000, "deadline": "2027-06-01"})
    assert g.status_code == 201
    gid = g.json["id"]
    updated = client.patch(f"/api/goals/{gid}", json={"add_amount": 2500})
    assert updated.json["saved_amount"] == 2500
    assert client.patch("/api/goals/999", json={}).status_code == 404
    assert post(client, "/api/goals", json={"name": "", "target_amount": 5}).status_code == 400
    assert client.delete(f"/api/goals/{gid}").status_code == 200


def test_csv_import_export_and_formula_injection(client):
    csv_body = ("date,amount,type,category,description\n"
                "2026-12-01,50000,income,Salary,Pay\n"
                "2026-12-02,250,expense,,Zomato lunch\n"
                "2026-12-03,99,expense,,=HYPERLINK(\"http://evil\")\n"
                "bad-date,10,expense,,oops\n")
    r = post(client, "/api/import", data={"file": (io.BytesIO(csv_body.encode()), "t.csv")}, content_type="multipart/form-data")
    assert r.json["imported"] == 3 and r.json["skipped"] == 1
    exported = client.get("/api/export").data.decode()
    assert "'=HYPERLINK" in exported and ",=HYPERLINK" not in exported
    assert post(client, "/api/import", data={"file": (io.BytesIO(b"a,b\n1,2\n"), "x.csv")},
                content_type="multipart/form-data").status_code == 400


def test_demo_data_and_dashboard(client):
    assert post(client, "/api/demo-data?today=2026-12-15").status_code == 200
    assert post(client, "/api/demo-data?today=2026-12-15").status_code == 409  # only into an empty DB
    d = client.get("/api/dashboard?month=2026-12&today=2026-12-15").json
    assert d["has_data"] and d["suggestions"] and d["currency"] == "₹"
    # junk month falls back to the current one instead of erroring
    assert client.get("/api/dashboard?month=garbage&today=2026-12-15").json["month"] == "2026-12"


def test_clear_requires_confirmation(client):
    post(client, "/api/transactions", json={"amount": 10})
    assert post(client, "/api/clear", json={}).status_code == 400
    assert post(client, "/api/clear", json={"confirm": "DELETE"}).status_code == 200
    assert client.get("/api/dashboard").json["has_data"] is False


def test_chat_local_fallback(client):
    post(client, "/api/demo-data?today=2026-12-15")
    r = post(client, "/api/chat?today=2026-12-15", json={"message": "How can I save more?"})
    assert r.status_code == 200 and r.json["source"] == "local" and r.json["reply"]
    assert post(client, "/api/chat", json={"message": "  "}).status_code == 400


def test_chat_falls_back_when_claude_unreachable(app, client, monkeypatch):
    from ai_engine import advisor

    def boom(*a, **k):
        raise advisor.CoachError("offline")
    monkeypatch.setattr(advisor, "ask_claude", boom)
    app.config["ANTHROPIC_API_KEY"] = "dummy"
    r = post(client, "/api/chat", json={"message": "hello"})
    assert r.json["source"] == "local" and "note" in r.json
