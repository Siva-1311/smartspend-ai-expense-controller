# SmartSpend – AI Expense Controller & Smart Savings System

A self-hosted web app that tracks your income and spending, shows a live dashboard, and gives
personalised, rupee-accurate suggestions to cut expenses and save more.

## Features

| Area | What it does |
|---|---|
| **Dashboard** | KPIs (income, spent, saved, projected spend, health score), category doughnut, 6-month income-vs-spend chart, daily spend line |
| **Auto-categorisation** | Merchant/keyword rules (Swiggy, Uber, Netflix…) **plus** a Naive Bayes model that learns from *your own* labelled history |
| **Budgets** | Per-category monthly limits with ok / warning (80%) / over status |
| **AI suggestions** | Ranked tips with an estimated monthly saving: over-budget categories, spending spikes vs your 3-month average, biggest flexible expense, unused subscriptions, savings-rate gap |
| **Anomaly detection** | Flags one-off charges far above your normal for that category |
| **Subscription finder** | Detects monthly recurring payments and shows their yearly cost |
| **Forecast** | Month-end projection (blends current pace with recent months) and a safe daily budget |
| **Savings plan** | 50/30/20 breakdown, "what if I cut X by 10/20%" scenarios |
| **Goals** | Progress, months-to-goal and required monthly amount for a deadline |
| **AI coach chat** | Ask questions in plain English. Uses a Claude model if you set `ANTHROPIC_API_KEY`; otherwise a built-in advisor answers offline |
| **Import / Export** | CSV in and out (export is protected against spreadsheet formula injection) |

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python seed_data.py                # optional: load ~6 months of demo data
python app.py                      # open http://127.0.0.1:5000
```

No data yet? Click **Load demo data** in the top bar, or add your first transaction.

### Docker

```bash
docker compose up --build          # http://localhost:5000, data kept in a volume
```

## Configuration (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_PATH` | `data/expenses.db` | SQLite file location |
| `CURRENCY_SYMBOL` | `₹` | Symbol shown everywhere |
| `ANTHROPIC_API_KEY` | *(empty)* | Optional – enables the Claude-powered coach |
| `ANTHROPIC_MODEL` | `claude-sonnet-5-5` | Model used by the coach |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | Dev-server bind address |

When the API key is set, only a compact summary of your totals (no raw transaction list)
is sent to Anthropic with your question. Without a key nothing leaves your machine
(apart from the Chart.js script loaded from a CDN by the browser).

## Project layout

```
app.py                  Flask app factory + JSON API
config.py               Settings from environment
database.py             SQLite data layer (parameterised queries)
seed_data.py            Demo data generator / CSV writer
ai_engine/
  categorizer.py        Rules + Naive Bayes categoriser
  insights.py           Analytics, forecast, anomalies, suggestions, score (pure functions)
  advisor.py            Claude-backed coach with offline fallback
templates/index.html    Dashboard page
static/css/style.css    Responsive light/dark styling
static/js/app.js        Dashboard logic (Chart.js)
tests/                  25 pytest tests (engine + API)
sample_data/            Example CSV for the import button
Dockerfile, docker-compose.yml, .github/workflows/tests.yml
```

## API (JSON)

| Method & path | Purpose |
|---|---|
| `GET /api/dashboard?month=YYYY-MM` | Everything the dashboard shows |
| `GET/POST /api/transactions`, `DELETE /api/transactions/<id>` | List month / add / delete |
| `POST /api/categorize` | `{description}` → predicted category |
| `GET/PUT /api/budgets` | `{category, monthly_limit}` (0 removes) |
| `GET/POST /api/goals`, `PATCH/DELETE /api/goals/<id>` | Savings goals (`add_amount` tops up) |
| `POST /api/import`, `GET /api/export` | CSV (columns: `date,amount,type,category,description`) |
| `POST /api/chat` | `{message}` → coach reply |
| `POST /api/demo-data`, `POST /api/clear` | Demo data / wipe (`{"confirm":"DELETE"}`) |

## Tests

```bash
pytest -q
```

## Notes & limits

* Single-user, no login – run it locally or behind your own authentication/reverse proxy.
  Don't expose it to the public internet as is.
* Suggestions are rule- and statistics-based estimates, not professional financial advice.
* For offline use, download `chart.umd.min.js` into `static/js/` and point the `<script>` tag in
  `templates/index.html` at it.

## Ideas to extend

Multi-user accounts, bank/UPI SMS or statement parsing, receipt OCR, recurring-transaction
reminders, email/WhatsApp budget alerts, a mobile PWA, and investment suggestions.
