# Payment State Recovery Engine

A single-deployable FastAPI + SQLite prototype for the Razorpay AI Buildathon 2026, Track 3: AI Revenue Recovery. It detects payment state drift, reconstructs an evidence timeline, asks an OpenAI-compatible model for a typed diagnosis, and lets deterministic code—not the model—decide whether a repair can execute.

> **Safety boundary:** AI returns only a fixed root-cause label, confidence, explanation, and proposed action. It never writes to SQLite, creates idempotency keys, or executes repairs. The deterministic repair gate validates state, idempotency, and invariants before every side effect.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open `http://localhost:8000`. The dashboard starts with synthetic cases, so the full decision boundary is demoable without credentials.

## Optional live integrations

Copy `.env.example` to `.env` and provide Razorpay test credentials plus an OpenAI-compatible endpoint. The AI adapter uses a strict function/tool-call schema and defaults to `llama-3.3-70b-versatile` when a `gsk_` Groq key is configured. Evaluation refuses to run without a live AI credential; the case viewer may still use its explicitly labeled offline fallback when no key is present. Razorpay webhook verification uses the official SDK signature helper.

```bash
cp .env.example .env
```

For Razorpay webhooks, expose `/webhooks/razorpay` through a tunnel and configure the webhook secret in the Razorpay Test Mode dashboard. Never trust an event before signature verification.

## Endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | Service status and safety boundary |
| `GET /api/cases` | Synthetic and live payment cases |
| `GET /api/cases/{payment_id}` | Reconstructed timeline, drift, diagnosis, and repair status |
| `POST /api/demo/seed` | Create deterministic clean + four fault scenarios |
| `POST /api/cases/{payment_id}/diagnose` | Run the typed AI diagnosis adapter (or deterministic fallback) |
| `POST /api/cases/{payment_id}/repair` | Pass a proposed action through the deterministic gate |
| `POST /api/evaluate` | Run a batch evaluation and return measured metrics |
| `POST /api/orders` | Create a Razorpay Test Mode order when credentials exist |
| `POST /webhooks/razorpay` | Verify and ingest Razorpay webhook events |

## Test suite

```bash
pytest -q
```

The tests cover all invariant functions, all four deterministic fault scenarios, repair blocking, the exact same repair attempted twice, and audit-log outcomes for both executed and blocked repairs.
