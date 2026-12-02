"""Auto-categorisation of expenses.

Two layers, no external ML libraries needed:

1. A keyword / merchant dictionary (tuned for Indian merchants, easy to extend).
2. A tiny Naive Bayes model trained on the user's *own* labelled history, so the app learns
   that "Raju store" means Groceries after you've labelled it a few times.

The user's own history wins when the model is confident; otherwise the dictionary is used.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

KEYWORDS = {
    "Food & Dining": [
        "swiggy", "zomato", "restaurant", "cafe", "coffee", "starbucks", "dominos", "pizza", "burger",
        "kfc", "mcdonalds", "mcdonald", "biryani", "tea", "lunch", "dinner", "breakfast", "dining",
        "eatery", "bakery", "food", "snacks", "juice", "haldirams", "barbeque", "dessert",
    ],
    "Groceries": [
        "bigbasket", "blinkit", "zepto", "grocery", "groceries", "supermarket", "dmart", "vegetable",
        "vegetables", "fruits", "fruit", "milk", "kirana", "provision", "instamart", "jiomart", "eggs",
    ],
    "Transport": [
        "uber", "ola", "rapido", "petrol", "diesel", "fuel", "metro", "bus", "auto", "taxi", "cab",
        "irctc", "fastag", "parking", "train", "toll", "rickshaw",
    ],
    "Shopping": [
        "amazon", "flipkart", "myntra", "ajio", "meesho", "nykaa", "mall", "clothes", "shoes",
        "shopping", "decathlon", "ikea", "croma", "electronics", "headphones", "gadget", "furniture",
    ],
    "Bills & Utilities": [
        "electricity", "water", "gas", "broadband", "wifi", "internet", "recharge", "airtel", "jio",
        "vodafone", "bsnl", "bill", "tneb", "tangedco", "dth", "postpaid", "prepaid", "fiber",
    ],
    "Rent": ["rent", "landlord", "maintenance", "pg", "hostel"],
    "Entertainment": [
        "movie", "movies", "cinema", "pvr", "inox", "bookmyshow", "concert", "game", "gaming", "steam",
        "playstation", "bowling", "club", "party", "event",
    ],
    "Subscriptions": [
        "netflix", "spotify", "prime", "hotstar", "disney", "icloud", "chatgpt", "claude",
        "subscription", "membership", "gym", "sonyliv", "zee5", "audible", "youtube", "gaana",
    ],
    "Health": [
        "pharmacy", "apollo", "medplus", "doctor", "hospital", "clinic", "medicine", "medicines",
        "medical", "diagnostic", "dental", "1mg", "pharmeasy", "insurance", "checkup",
    ],
    "Education": [
        "course", "udemy", "coursera", "tuition", "school", "college", "fees", "book", "books", "exam",
        "coaching", "byjus", "stationery",
    ],
    "Travel": [
        "flight", "hotel", "makemytrip", "goibibo", "airbnb", "resort", "trip", "vacation", "indigo",
        "oyo", "cleartrip", "holiday", "hostel stay", "visa",
    ],
}

CATEGORIES = list(KEYWORDS.keys()) + ["Other"]
INCOME_CATEGORIES = ["Salary", "Freelance", "Investments", "Gift", "Other Income"]

_TOKEN_RE = re.compile(r"[a-z0-9&]+")


def tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall((text or "").lower())


def rule_based(text: str) -> tuple[str | None, int]:
    """Return (best_category, number_of_matching_keywords) or (None, 0)."""
    toks = set(tokens(text))
    best, best_score = None, 0
    for category, words in KEYWORDS.items():
        score = sum(1 for w in words if w in toks)
        if score > best_score:
            best, best_score = category, score
    return best, best_score


class LearnedCategorizer:
    """Multinomial Naive Bayes over description tokens, trained on the user's labelled expenses."""

    def __init__(self, history):
        self.token_counts: dict[str, Counter] = defaultdict(Counter)
        self.doc_counts: Counter = Counter()
        self.vocab: set[str] = set()
        for description, category in history or []:
            toks = tokens(description)
            if not toks:
                continue
            self.doc_counts[category] += 1
            for t in toks:
                self.token_counts[category][t] += 1
                self.vocab.add(t)

    def predict(self, text: str) -> tuple[str | None, float]:
        known = [t for t in tokens(text) if t in self.vocab]
        total_docs = sum(self.doc_counts.values())
        if not known or total_docs < 3:
            return None, 0.0
        log_scores = {}
        for category, docs in self.doc_counts.items():
            denom = sum(self.token_counts[category].values()) + len(self.vocab)
            score = math.log(docs / total_docs)
            for t in known:
                score += math.log((self.token_counts[category][t] + 1) / denom)
            log_scores[category] = score
        top = max(log_scores.values())
        exp = {c: math.exp(s - top) for c, s in log_scores.items()}
        norm = sum(exp.values())
        best = max(exp, key=exp.get)
        return best, exp[best] / norm


def categorize(description: str, history=None) -> dict:
    """Return {"category", "confidence" (0-1), "method"}."""
    description = (description or "").strip()
    if not description:
        return {"category": "Other", "confidence": 0.0, "method": "none"}

    learned_cat, learned_conf = LearnedCategorizer(history).predict(description)
    rule_cat, rule_score = rule_based(description)

    if learned_cat and learned_conf >= 0.75:
        return {"category": learned_cat, "confidence": round(learned_conf, 2), "method": "learned"}
    if rule_cat:
        return {"category": rule_cat, "confidence": round(min(0.6 + 0.15 * rule_score, 0.95), 2), "method": "rules"}
    if learned_cat and learned_conf >= 0.5:
        return {"category": learned_cat, "confidence": round(learned_conf, 2), "method": "learned"}
    return {"category": "Other", "confidence": 0.0, "method": "none"}
