# P.A.I. · The Trust Layer for AI Commerce

**Let AI buy. Keep humans in control.**

P.A.I. provides an AI shopping agent backed by authenticated agent identity, user-set spending policies, deterministic risk checks, and human approval before payment.

## Dashboard

The product search is the first screen and shows the request field and agent maximum per purchase. Save the limit there; P.A.I. applies a standard delivery window automatically. Search shows matching catalog options across price points, regardless of the agent's purchase ceiling. The ceiling is enforced by the backend only when the agent requests a purchase, so over-limit items can be discovered but their payment requests are blocked. After a search, category counts, minimum price, rating, verified-seller, and sorting filters appear. The P.A.I. logo returns to search. Compact header icons open separate Dashboard and Transactions views. The dashboard reads activity from SQLite and lets the owner set allowed product categories. An empty category allowlist means all categories are permitted; non-empty allowlists are checked on the backend before any PaymentIntent is created.

## Run on Windows

Double-click `Start-PAI.bat` to launch P.A.I. It prepares the Python environment, chooses a free local port, starts the API, waits for health, and opens the dashboard. Use `Stop-PAI.bat` to stop the server. Keep `.env` beside the app; do not put API keys in the frontend.

```powershell
Copy-Item .env.example .env
notepad .env
```

For Google AI Studio, add a newly created key as `GEMINI_API_KEY=...`. OpenAI is also supported through `OPENAI_API_KEY=...`. Keep keys only in `.env`; the API key used in the AI request never goes to the browser. The app auto-selects Gemini first, then OpenAI; `PAI_AI_PROVIDER` can be `auto`, `gemini`, or `openai`.

For the OBP sandbox, keep its credentials in the same server-side `.env`: `OBP_CONSUMER_KEY` and `OBP_CONSUMER_SECRET`. Direct Login also needs the sandbox customer values in `OBP_DIRECT_LOGIN_USERNAME` and `OBP_DIRECT_LOGIN_PASSWORD`. `OBP_API_BASE_URL` should remain `https://apisandbox.openbankproject.com`. OBP account access is not connected to the purchase flow yet; the current prototype uses its own synthetic merchant catalog and policy limits.

The app also reads the public OBP sandbox bank directory at `GET /obp/banks` without authentication or customer data. Account and transaction access needs a separate sandbox login and consent/authentication flow; those credentials are not used by this public directory route.

The launcher uses demo mode unless `.env` explicitly sets `PAI_PAYMENT_MODE=stripe` with a valid `sk_test_...` key. The legacy `TRUSTPAY_PAYMENT_MODE` variable is still read for backward compatibility.

## Product and currency data

- Search results come from the DummyJSON sample catalog. Its records, stock, sellers, prices, and delivery text are synthetic test data; they are not live retailer listings.
- Price limits and the checkout amount are in EUR. Sample USD prices use the latest available ECB USD/EUR daily reference rate when reachable; if ECB is offline, search continues with the clearly labeled demo conversion rate (`PAI_FX_FALLBACK_USD_PER_EUR`, default 1.08). The interface labels which rate source was used.
- Products with an explicitly listed delivery estimate beyond the selected window are filtered out. Missing delivery estimates are shown as missing and are not represented as a promise.
- When AI is configured, Gemini or OpenAI ranks up to 20 relevant product IDs from the catalog. The UI shows every product that the catalog search returned, with AI-ranked picks first; it does not truncate the visible list to the model's ranked subset. If the AI provider temporarily fails or returns HTTP 429, all catalog matches remain visible and are ordered by relevance, seller verification, rating and price. Related terms (for example smartphone, mobile accessories, phone cases, screen protectors and chargers) broaden searches only within the sample catalog. Category counts reflect actual returned records, not estimated marketplace inventory.
- The demo agent's per-purchase ceiling defaults to €100 (`PAI_DEMO_MAX_PURCHASE_EUR`). The local fallback seller profiles are synthetic and deliberately provide one trusted-seller, one new-seller, and one over-limit example when the search results contain them.
- Product cards show named synthetic demo merchants. Verified demo merchants can pass automatically whenever the purchase is within the agent cap and allowed category; a new seller routes for human approval, and a purchase above the cap or outside the category allowlist is blocked before Stripe.
- The user can change the agent's per-purchase ceiling in the dashboard. The backend saves this rule and blocks requests above it before requesting a PaymentIntent.
- The agent's per-purchase ceiling is a hard block only when exceeded. An amount that is within the ceiling does not add risk points by itself; there is no separate fixed €100 threshold or daily spending limit.
- Risk points are a deterministic score contribution (0–100), not money. Hard policy failures are returned separately as `policy_violations`; they do not add a fake `+100` risk factor.

## Protected purchase flow

1. The browser requests products and sends only the selected product ID when the user chooses one.
2. The backend reloads the catalog product and derives its current sample price; the browser cannot set the checkout amount.
3. Agent Identity and Policy Engine enforce agent status, allowed currency, and per-purchase ceiling. Risk Engine adds explainable deterministic factors such as unverified identity, missing customer context, and an unverified sample merchant.
4. `APPROVED` creates an automatic-capture PaymentIntent. `NEEDS_APPROVAL` creates a manual-capture PaymentIntent and shows approve/reject controls. `BLOCKED` is stored in history without creating a PaymentIntent.
5. In demo mode, payment operations are simulated locally. In Stripe Test Mode they create real Stripe test PaymentIntents and captures, but never move real money.

For Stripe Test Mode, set these in `.env`:

```dotenv
PAI_PAYMENT_MODE=stripe
STRIPE_SECRET_KEY=sk_test_...
```

Restart the launcher. It will stay in demo mode if the test key is absent or still the example placeholder. Do not use production Stripe keys for this hackathon demo.

## API

- `GET /health`
- `GET /dashboard` (requires the agent key; SQLite-backed dashboard statistics)
- `GET /obp/banks` (public OBP sandbox bank directory)
- `GET /products/search?q=headphones&min_budget=30&max_budget=600&delivery_days=14`
- `POST /recommendations`
- `POST /agents`, `GET /agents/me`
- `PATCH /agents/me/policy` (change maximum per purchase in cents)
- `POST /purchases` (product ID only; backend revalidates the sample catalog price)
- `POST /transactions`, transaction history, `POST /transactions/{id}/approve`, `POST /transactions/{id}/reject`
- `GET /docs`

## Verification

Run the API test suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tests cover dashboard aggregates, agent authentication and policies, the per-purchase-only spending cap, deterministic risk explanations tied to the agent's cap, recommendations that show options above the purchase cap while checkout still blocks over-limit purchases, approval and rejection, duplicate captures, and OBP. They mock Gemini/OpenAI and Stripe. The catalog and ECB rate can be checked live when the network is available. The catalog is deliberately marked synthetic; OBP account-level consent/login and a production merchant feed remain future work.
