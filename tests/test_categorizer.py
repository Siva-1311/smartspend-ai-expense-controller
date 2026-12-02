from ai_engine.categorizer import LearnedCategorizer, categorize, rule_based


def test_rules_known_merchants():
    assert categorize("Swiggy dinner")["category"] == "Food & Dining"
    assert categorize("Uber ride to office")["category"] == "Transport"
    assert categorize("Netflix subscription")["category"] == "Subscriptions"
    assert categorize("BigBasket order")["category"] == "Groceries"


def test_unknown_and_empty():
    assert categorize("zzzz qqqq")["category"] == "Other"
    assert categorize("")["category"] == "Other"
    assert rule_based("nothing here") == (None, 0)


def test_learns_from_user_history():
    history = [("Raju store", "Groceries")] * 4 + [("Sharma tiffin", "Food & Dining")] * 3
    result = categorize("Raju store purchase", history)
    assert result["category"] == "Groceries"
    assert result["method"] == "learned"


def test_learned_model_needs_enough_data():
    model = LearnedCategorizer([("Raju store", "Groceries")])
    assert model.predict("Raju store") == (None, 0.0)
