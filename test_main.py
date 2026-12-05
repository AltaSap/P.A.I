import os
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ["TRUSTPAY_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "test.sqlite3")
os.environ.pop("STRIPE_SECRET_KEY", None)

import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture()
def client():
    main.init_db()
    with main.db() as c:
        c.execute("DELETE FROM transactions")
        c.execute("DELETE FROM agents")
    with TestClient(main.app) as c:
        yield c


def agent(client, **extra):
    payload = {"name": "Demo agent", "owner_id": "user-1", "max_amount": 2_000_000,
               "allowed_currencies": ["usd"], "verified": True, "require_verified": True}
    payload.update(extra)
    response = client.post("/agents", json=payload)
    assert response.status_code == 201
    result = response.json()
    return result, {"X-Agent-Key": result["agent_key"]}


def payment(client, headers, amount, key, **extra):
    body = {"amount": amount, "currency": "usd", "payment_method": "pm_card_visa",
            "customer_id": "cus_demo", "idempotency_key": key}
    body.update(extra)
    return client.post("/transactions", headers=headers, json=body)


def stripe_mock(method, path, data=None, idem=None):
    if path == "/payment_intents":
        return {"id": "pi_" + ("manual" if data["capture_method"] == "manual" else "automatic"),
                "status": "requires_capture" if data["capture_method"] == "manual" else "succeeded"}
    if path.endswith("/capture"):
        return {"status": "succeeded"}
    if path.endswith("/cancel"):
        return {"status": "canceled"}
    raise AssertionError((method, path))


def test_health_agent_auth_and_identity(client):
    assert client.get("/health").status_code == 200
    assert client.get("/agents/me").status_code == 401
    item, headers = agent(client)
    assert item["id"].startswith("agt_") and item["agent_key"].startswith("tp_agent_")
    me = client.get("/agents/me", headers=headers)
    assert me.status_code == 200 and me.json()["policy"]["max_amount"] == 2_000_000
    assert client.get("/agents/me", headers={"X-Agent-Key": "wrong"}).status_code == 401


def test_agent_can_update_per_purchase_policy(client):
    _, headers = agent(client, max_amount=10_000)
    response = client.patch("/agents/me/policy", headers=headers,
                            json={"max_amount": 5_000})
    assert response.status_code == 200 and response.json()["policy"]["max_amount"] == 5_000
    current = client.get("/agents/me", headers=headers).json()["policy"]
    assert current["max_amount"] == 5_000 and "daily_limit" not in current
    assert client.patch("/agents/me/policy", headers=headers, json={"max_amount": 0}).status_code == 422
    assert client.patch("/agents/me/policy", headers=headers,
                        json={"max_amount": 5_000, "daily_limit": 12_000}).status_code == 422


def test_per_purchase_limit_is_the_only_spend_cap(client):
    _, headers = agent(client, max_amount=10_000, allowed_currencies=["eur"])
    with patch.object(main, "stripe_request", side_effect=stripe_mock) as stripe:
        first = payment(client, headers, 8_500, "purchase-cap-first01", currency="eur").json()
        second = payment(client, headers, 8_500, "purchase-cap-second1", currency="eur").json()
    assert first["decision"] == second["decision"] == "APPROVED"
    assert first["amount"] + second["amount"] > 10_000
    assert first["status"] == second["status"] == "succeeded"
    assert stripe.call_count == 2


def test_dashboard_stats_are_calculated_from_sqlite(client):
    _, headers = agent(client, max_amount=30_000, allowed_currencies=["eur"])
    with patch.object(main, "PAYMENT_MODE", "demo"), patch.object(main, "stripe_request", side_effect=stripe_mock):
        approved = payment(client, headers, 5_000, "dashboard-approved-01", currency="eur").json()
        product = {"product_id": 102, "title": "Review product", "price": 250.0, "currency": "eur",
                   "seller_verified": False, "merchant_name": "Nova Gadgets (new seller)"}
        with patch.object(main, "catalog_product", return_value=sample_product(product_id=102)), \
             patch.object(main, "public_product", return_value=product):
            pending = client.post("/purchases", headers=headers,
                json={"product_id": 102, "idempotency_key": "dashboard-pending-001"}).json()
        blocked = payment(client, headers, 600_001, "dashboard-blocked-01", currency="eur").json()
        dashboard = client.get("/dashboard", headers=headers)
    data = dashboard.json()
    assert dashboard.status_code == 200
    assert data["active_agents"] == 1
    assert data["total_spending"] == {"eur": 5_000}
    assert "today_spending" not in data
    assert data["approved_transactions"] == 1
    assert data["pending_approvals"] == 1
    assert data["blocked_transactions"] == 1
    assert data["recent_transactions"][0]["id"] in {approved["id"], pending["id"], blocked["id"]}


def test_policy_validation_and_block_does_not_call_stripe(client):
    item, headers = agent(client, max_amount=500_000)
    assert client.post("/transactions", headers=headers, json={"amount": 0}).status_code == 422
    denied_currency = payment(client, headers, 100, "bad-currency", currency="eur")
    assert denied_currency.status_code == 201 and denied_currency.json()["decision"] == "BLOCKED"
    over_limit = payment(client, headers, 2_000_001, "over-limit")
    assert over_limit.status_code == 201 and over_limit.json()["decision"] == "BLOCKED"
    with patch.object(main, "stripe_request", side_effect=AssertionError("blocked must not call Stripe")):
        response = payment(client, headers, 600_001, "blocked-key")
    assert response.status_code == 201
    assert response.json()["decision"] == "BLOCKED"
    assert response.json()["stripe_payment_intent_id"] is None


def test_approved_auto_capture_and_idempotency(client):
    _, headers = agent(client)
    with patch.object(main, "stripe_request", side_effect=stripe_mock) as stripe:
        result = payment(client, headers, 5_000, "approved-key")
        repeated = payment(client, headers, 5_000, "approved-key")
    assert result.status_code == 201 and result.json()["decision"] == "APPROVED"
    assert result.json()["status"] == "succeeded"
    assert repeated.json()["id"] == result.json()["id"]
    assert stripe.call_count == 1
    assert stripe.call_args_list[0].args[1] == "/payment_intents"
    payment_intent_data = stripe.call_args_list[0].args[2]
    assert payment_intent_data["automatic_payment_methods[enabled]"] == "true"
    assert payment_intent_data["automatic_payment_methods[allow_redirects]"] == "never"


def test_manual_approval_captures_once_and_history(client):
    _, headers = agent(client, max_amount=30_000, verified=False, require_verified=False)
    with patch.object(main, "stripe_request", side_effect=stripe_mock) as stripe:
        created = payment(client, headers, 25_000, "approval-key").json()
        assert created["decision"] == "NEEDS_APPROVAL" and created["status"] == "pending_approval"
        bad = client.post(f"/transactions/{created['id']}/approve", headers={"X-Approval-Token": "wrong"})
        assert bad.status_code == 403
        approved = client.post(f"/transactions/{created['id']}/approve", headers={"X-Approval-Token": created["approval_token"]})
        duplicate = client.post(f"/transactions/{created['id']}/approve", headers={"X-Approval-Token": created["approval_token"]})
        item = client.get(f"/transactions/{created['id']}", headers=headers)
        history = client.get("/transactions", headers=headers)
    assert approved.status_code == 200 and approved.json()["status"] == "succeeded"
    assert duplicate.status_code == 409
    assert item.status_code == 200 and "approval_hash" not in item.json()
    assert len(history.json()["items"]) == 1
    assert stripe.call_count == 2  # create manual intent, then capture once
    assert stripe.call_args_list[1].args[1].endswith("/capture")


def test_rejection_cancels_and_cannot_be_repeated(client):
    _, headers = agent(client, max_amount=30_000, verified=False, require_verified=False)
    with patch.object(main, "stripe_request", side_effect=stripe_mock) as stripe:
        created = payment(client, headers, 25_001, "reject-key").json()
        rejected = client.post(f"/transactions/{created['id']}/reject", headers={"X-Approval-Token": created["approval_token"]})
        duplicate = client.post(f"/transactions/{created['id']}/reject", headers={"X-Approval-Token": created["approval_token"]})
        missing = client.get("/transactions/txn_missing", headers=headers)
        paged = client.get("/transactions?limit=1&offset=0", headers=headers)
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    assert duplicate.status_code == 409
    assert missing.status_code == 404
    assert paged.status_code == 200 and paged.json()["limit"] == 1
    assert stripe.call_count == 2
    assert stripe.call_args_list[1].args[1].endswith("/cancel")


def test_stripe_missing_key_is_explicit_server_error(client):
    _, headers = agent(client)
    with patch.object(main, "STRIPE_SECRET_KEY", ""), patch.object(main, "PAYMENT_MODE", "stripe"):
        response = payment(client, headers, 25_000, "no-key-001")
    assert response.status_code == 503
    assert "STRIPE_SECRET_KEY" in response.json()["detail"]


def test_local_dashboard_and_simulated_end_to_end(client):
    with patch.object(main, "PAYMENT_MODE", "demo"):
        dashboard = client.get("/")
        assert dashboard.status_code == 200
        assert "What do you want to buy?" in dashboard.text
        assert "themeToggle" in dashboard.text
        assert 'id="dashboardView"' in dashboard.text
        assert 'id="shoppingView"' in dashboard.text
        assert 'data-view="dashboardView"' in dashboard.text and 'aria-label="Dashboard"' in dashboard.text
        assert 'data-view="historyView"' in dashboard.text and 'aria-label="Transactions"' in dashboard.text
        assert 'id="shoppingView" class="view"' in dashboard.text
        assert 'id="deliveryLimit"' not in dashboard.text
        assert 'id="categoryFilters"' in dashboard.text and 'id="verifiedFilter"' in dashboard.text
        assert 'id="allowedCategories"' in dashboard.text
        assert 'id="agentMax"' in dashboard.text and 'id="applyPolicy"' in dashboard.text
        assert 'id="loadingPanel"' in dashboard.text
        assert 'id="minBudget"' not in dashboard.text and 'id="maxBudget"' not in dashboard.text
        assert 'body[data-theme="light"] .brand-name' in dashboard.text
        assert 'currency:"EUR"' in dashboard.text or "currency:String(currency||'eur').toUpperCase()" in dashboard.text
        assert "/obp/banks" in dashboard.text
        assert client.get("/assets/headphones.png").status_code == 200
        assert client.get("/health").json()["payment_mode"] == "demo"
        _, headers = agent(client, max_amount=30_000, allowed_currencies=["eur"])
        product = {"product_id": 102, "title": "Review product", "price": 250.0, "currency": "eur",
                   "seller_verified": False, "merchant_name": "Nova Gadgets (new seller)"}
        with patch.object(main, "stripe_request", wraps=main.stripe_request) as gateway:
            approved = payment(client, headers, 5000, "sim-approved-1", currency="eur").json()
            with patch.object(main, "catalog_product", return_value=sample_product(product_id=102)), \
                 patch.object(main, "public_product", return_value=product):
                review = client.post("/purchases", headers=headers,
                    json={"product_id": 102, "idempotency_key": "sim-review-001"}).json()
            blocked = payment(client, headers, 600001, "sim-blocked-1", currency="eur").json()
            settled = client.post(f"/transactions/{review['id']}/approve", headers={"X-Approval-Token": review["approval_token"]})
    assert approved["payment_provider"] == "simulated" and approved["status"] == "succeeded"
    assert review["payment_provider"] == "simulated" and review["status"] == "pending_approval"
    assert blocked["decision"] == "BLOCKED" and blocked["payment_provider"] is None
    assert settled.status_code == 200 and settled.json()["status"] == "succeeded"
    assert gateway.call_count == 3  # approved PI, manual PI, one capture; blocked has no gateway call


def sample_product(product_id=101, price=99.99, shipping="Ships in 1-2 business days"):
    return {"id": product_id, "title": "Sample Headphones", "description": "Comfortable wireless headphones",
            "brand": "SampleBrand", "category": "audio", "price": price, "rating": 4.5,
            "stock": 9, "thumbnail": "https://cdn.example.test/item.jpg", "shippingInformation": shipping,
            "warrantyInformation": "1 year", "returnPolicy": "30 days"}


def catalog_get_mock(url, params=None, timeout=None):
    class FakeResponse:
        status_code = 200
        def raise_for_status(self): pass
        def json(self):
            if "/products/search" in url:
                return {"products": [sample_product()]}
            return sample_product()
    return FakeResponse()


def test_recommendations_validation_and_rules_catalog_fallback(client):
    _, headers = agent(client)
    with patch.object(main, "GEMINI_API_KEY", ""), patch.object(main, "OPENAI_API_KEY", ""), \
         patch.object(main.httpx, "get", side_effect=catalog_get_mock), \
         patch.object(main, "usd_to_eur_rate", return_value=(1.08, "2026-12-04")):
        response = client.post("/recommendations", headers=headers, json={"query": "wireless headphones", "min_budget": 50,
                                                         "max_budget": 600, "delivery_days": 7})
        search_response = client.get("/products/search", headers=headers, params={"q": "wireless headphones", "min_budget": 50,
                                                                  "max_budget": 600, "delivery_days": 7})
    assert response.status_code == 200
    assert search_response.status_code == 200
    assert search_response.json()["suggestions"][0]["currency"] == "eur"
    result = response.json()
    assert result["ai_enabled"] is False and result["ranking_source"] == "rules_demo"
    assert result["suggestions"][0]["currency"] == "eur"
    assert any(item["price"] == 92.58 for item in result["suggestions"])
    assert len(result["suggestions"]) > 4
    assert client.post("/recommendations", headers=headers, json={"query": "x", "min_budget": 600, "max_budget": 50,
                                                 "delivery_days": 7}).status_code == 422


def test_catalog_uses_labeled_demo_fx_fallback_when_ecb_is_unavailable(monkeypatch):
    monkeypatch.setattr(main, "_FX_CACHE", {"rate": None, "date": None, "cached_at": 0.0})
    with patch.object(main.httpx, "get", side_effect=main.httpx.ConnectError("offline")):
        rate, rate_date = main.usd_to_eur_rate()
        product = main.public_product(sample_product())
    assert rate == 1.08 and rate_date == "demo fallback"
    assert product["exchange_rate_source"] == "demo fallback"


def test_recommendations_show_products_above_cap_but_checkout_still_blocks_them(client):
    _, headers = agent(client, max_amount=5_000, allowed_currencies=["eur"])
    with patch.object(main, "GEMINI_API_KEY", ""), patch.object(main, "OPENAI_API_KEY", ""), \
         patch.object(main.httpx, "get", side_effect=catalog_get_mock), \
         patch.object(main, "usd_to_eur_rate", return_value=(1.08, "2026-12-04")):
        response = client.post("/recommendations", headers=headers,
            json={"query": "headphones", "min_budget": 1, "max_budget": 20_000, "delivery_days": 7})
    assert response.status_code == 200
    assert response.json()["suggestions"]
    product = next(item for item in response.json()["suggestions"] if item["product_id"] == 101)
    assert product["price"] == 92.58
    with patch.object(main, "catalog_product", return_value=sample_product(price=99.99)), \
         patch.object(main, "stripe_request") as stripe:
        purchase = client.post("/purchases", headers=headers,
            json={"product_id": product["product_id"], "idempotency_key": "discovered-over-cap-01"})
    assert purchase.status_code == 201
    assert purchase.json()["decision"] == "BLOCKED"
    assert purchase.json()["stripe_payment_intent_id"] is None
    stripe.assert_not_called()


def test_unverified_merchant_is_the_risk_factor_within_the_purchase_cap(client):
    item, _ = agent(client, max_amount=20_000, allowed_currencies=["eur"])
    with main.db() as c:
        row = c.execute("SELECT * FROM agents WHERE id=?", (item["id"],)).fetchone()
    request = main.PaymentCreate(amount=10_001, currency="eur", payment_method="pm_card_visa",
                                 customer_id="cus_demo", idempotency_key="risk-explanation-01")
    score, factors = main.evaluate(row, request, seller_verified=False)
    assert score == 20
    assert not any("100.00" in f["reason"] for f in factors)
    assert any("merchant is not verified" in f["reason"].lower() and f["points"] == 20 for f in factors)
    assert all(f["factor"] != "policy_violation" for f in factors)


def test_amount_within_agent_cap_does_not_add_risk_points(client):
    item, _ = agent(client, max_amount=10_000, allowed_currencies=["eur"])
    with main.db() as c:
        row = c.execute("SELECT * FROM agents WHERE id=?", (item["id"],)).fetchone()
    request = main.PaymentCreate(amount=8_500, currency="eur", payment_method="pm_card_visa",
                                 customer_id="cus_demo", idempotency_key="risk-relative-cap01")
    score, factors = main.evaluate(row, request, seller_verified=True)
    assert score == 0
    assert factors == []


def test_synthetic_catalog_uses_named_trusted_and_new_merchants():
    with patch.object(main, "usd_to_eur_rate", return_value=(1.08, "2026-12-04")):
        trusted = main.public_product(sample_product(product_id=100))
        new_seller = main.public_product(sample_product(product_id=103))
    assert trusted["merchant_name"] == "Milano Digital Store" and trusted["seller_verified"] is True
    assert new_seller["merchant_name"] == "Nova Gadgets (new seller)" and new_seller["seller_verified"] is False


def test_recommendations_calls_server_side_openai_and_validates_result(client):
    _, headers = agent(client)
    class FakeResponse:
        is_error = False
        def json(self):
            return {"output_text": main.RecommendationResponse(suggestions=[
                {"product_id": 101, "why_it_fits": "Matches your budget and use case.",
                 "watch_out": "This is synthetic sample inventory."}],
                note="Ranked from synthetic sample products.").model_dump_json()}
    body = {"query": "wireless headphones", "min_budget": 50, "max_budget": 600, "delivery_days": 7}
    with patch.object(main, "AI_PROVIDER_SETTING", "openai"), patch.object(main, "OPENAI_API_KEY", "test-server-only"), patch.object(main, "GEMINI_API_KEY", ""), \
         patch.object(main.httpx, "get", side_effect=catalog_get_mock), \
         patch.object(main, "usd_to_eur_rate", return_value=(1.08, "2026-12-04")), \
         patch.object(main.httpx, "post", return_value=FakeResponse()) as upstream:
        response = client.post("/recommendations", headers=headers, json=body)
    assert response.status_code == 200
    assert len(response.json()["suggestions"]) > 1
    assert response.json()["suggestions"][0]["product_id"] == 101
    assert response.json()["suggestions"][0]["ai_ranked"] is True
    assert sum(item["ai_ranked"] for item in response.json()["suggestions"]) == 1
    assert "test-server-only" not in response.text
    assert upstream.call_args.kwargs["headers"]["Authorization"] == "Bearer test-server-only"
    assert upstream.call_args.kwargs["json"]["text"]["format"]["type"] == "json_schema"


def test_gemini_key_uses_google_interactions_api(client):
    _, headers = agent(client)
    class FakeResponse:
        is_error = False
        def json(self):
            text = main.RecommendationResponse(suggestions=[{"product_id": 101,
                "why_it_fits": "Matches this budget.", "watch_out": "Sample catalog only."}],
                note="Ranked from sample products.").model_dump_json()
            return {"steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}]}
    with patch.object(main, "GEMINI_API_KEY", "gemini-server-only"), patch.object(main, "OPENAI_API_KEY", ""), \
         patch.object(main.httpx, "get", side_effect=catalog_get_mock), \
         patch.object(main, "usd_to_eur_rate", return_value=(1.08, "2026-12-04")), \
         patch.object(main.httpx, "post", return_value=FakeResponse()) as upstream:
        response = client.post("/recommendations", headers=headers, json={"query": "headphones", "min_budget": 50,
                                                           "max_budget": 600, "delivery_days": 7})
    assert response.status_code == 200 and response.json()["ranking_source"] == "gemini"
    assert "gemini-server-only" not in response.text
    assert upstream.call_args.kwargs["headers"]["x-goog-api-key"] == "gemini-server-only"
    assert upstream.call_args.args[0] == main.GEMINI_API_URL


def test_ai_provider_outage_uses_labeled_rules_fallback(client):
    _, headers = agent(client)
    class FakeResponse:
        is_error = True
        status_code = 503
    with patch.object(main, "GEMINI_API_KEY", "configured-server-key"), \
         patch.object(main, "AI_PROVIDER_SETTING", "gemini"), \
         patch.object(main.httpx, "get", side_effect=catalog_get_mock), \
         patch.object(main, "usd_to_eur_rate", return_value=(1.08, "2026-12-04")), \
         patch.object(main.httpx, "post", return_value=FakeResponse()):
        response = client.post("/recommendations", headers=headers, json={"query": "wireless headphones", "min_budget": 50,
                                                         "max_budget": 600, "delivery_days": 7})
    assert response.status_code == 200
    assert response.json()["ai_enabled"] is False
    assert response.json()["ranking_source"] == "rules_fallback_http_503"
    assert "HTTP 503" not in response.json()["note"]
    assert "Showing all matching products" in response.json()["note"]


def test_protected_purchase_revalidates_catalog_blocks_unknown_seller_and_approves_once(client):
    _, headers = agent(client, allowed_currencies=["eur"])
    product = {"id": 101, "title": "Sample Headphones", "price": 85.0, "stock": 4,
               "seller_verified": False, "merchant_name": "P.A.I. Demo Marketplace"}
    with patch.object(main, "catalog_product", return_value=sample_product(price=99.99)), \
         patch.object(main, "public_product", return_value=product), \
         patch.object(main, "stripe_request", side_effect=stripe_mock) as stripe:
        created = client.post("/purchases", headers=headers,
            json={"product_id": 101, "idempotency_key": "eur-purchase-0001"}).json()
        duplicate = client.post(f"/transactions/{created['id']}/approve",
            headers={"X-Approval-Token": created["approval_token"]})
        repeated = client.post(f"/transactions/{created['id']}/approve",
            headers={"X-Approval-Token": created["approval_token"]})
    assert created["amount"] == 8500 and created["currency"] == "eur"
    assert created["decision"] == "NEEDS_APPROVAL" and created["product_title"] == "Sample Headphones"
    assert duplicate.status_code == 200 and duplicate.json()["status"] == "succeeded"
    assert repeated.status_code == 409
    assert stripe.call_count == 2 and stripe.call_args_list[1].args[1].endswith("/capture")


def test_purchase_over_agent_limit_is_blocked_without_payment_intent(client):
    _, headers = agent(client, max_amount=5000, allowed_currencies=["eur"])
    product = {"id": 101, "title": "Sample Headphones", "price": 99.99, "stock": 5,
               "seller_verified": False, "merchant_name": "P.A.I. Demo Marketplace"}
    with patch.object(main, "catalog_product", return_value=sample_product()), \
         patch.object(main, "public_product", return_value=product), \
         patch.object(main, "stripe_request", side_effect=AssertionError("blocked must not call Stripe")):
        response = client.post("/purchases", headers=headers,
            json={"product_id": 101, "idempotency_key": "eur-blocked-0001"})
    assert response.status_code == 201
    assert response.json()["decision"] == "BLOCKED"
    assert response.json()["stripe_payment_intent_id"] is None


def test_obp_public_bank_directory_uses_sandbox_and_filters_fields(client):
    class FakeResponse:
        def raise_for_status(self): pass
        def json(self):
            return {"banks": [{"id": "demo-bank", "short_name": "Demo", "full_name": "Demo Bank",
                               "private_field": "not returned"}]}
    with patch.object(main.httpx, "get", return_value=FakeResponse()) as upstream:
        response = client.get("/obp/banks?limit=1")
    assert response.status_code == 200
    assert response.json()["customer_data_accessed"] is False
    assert response.json()["banks"] == [{"id": "demo-bank", "short_name": "Demo", "full_name": "Demo Bank"}]
    assert "private_field" not in response.text
    assert upstream.call_args.args[0].endswith("/obp/v5.1.0/banks")


def test_catalog_returns_every_matching_product_and_category_counts_on_ai_429(client):
    _, headers = agent(client, max_amount=50_000, allowed_currencies=["eur"])
    products = [sample_product(product_id=500+i, price=40+i,
        shipping="Ships in 1-2 business days") for i in range(7)]
    for i, product in enumerate(products):
        product["title"] = f"Wireless Headphones {i}"
        product["category"] = "headphones" if i < 5 else "audio"
    class CatalogResponse:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"products": products}
    class RateLimited:
        status_code = 429
        is_error = True
    with patch.object(main, "AI_PROVIDER_SETTING", "openai"), \
         patch.object(main, "OPENAI_API_KEY", "server-side-test-key"), \
         patch.object(main, "GEMINI_API_KEY", ""), \
         patch.object(main.httpx, "get", return_value=CatalogResponse()), \
         patch.object(main, "usd_to_eur_rate", return_value=(1.08, "2026-12-04")), \
         patch.object(main.httpx, "post", return_value=RateLimited()):
        response = client.post("/recommendations", headers=headers,
            json={"query": "wireless headphones", "delivery_days": 14})
    assert response.status_code == 200
    data = response.json()
    assert len(data["suggestions"]) > 7
    assert data["total_matches"] == len(data["suggestions"])
    assert data["category_counts"]["headphones"] >= 16
    assert data["category_counts"]["audio"] == 2
    assert data["ai_ranked_count"] == 0
    assert "HTTP 429" not in data["note"]
    assert "temporarily unavailable" not in data["note"]
    assert "all matching products" in data["note"]


def test_allowed_categories_are_persisted_and_block_disallowed_purchase_before_stripe(client):
    agent_data, headers = agent(client, max_amount=50_000, allowed_currencies=["eur"])
    saved = client.patch("/agents/me/policy", headers=headers,
        json={"allowed_categories": ["smartphones"]})
    assert saved.status_code == 200
    assert saved.json()["policy"]["allowed_categories"] == ["smartphones"]
    assert client.get("/agents/me", headers=headers).json()["policy"]["allowed_categories"] == ["smartphones"]
    product = sample_product(product_id=515, price=40)
    product["category"] = "headphones"
    with patch.object(main, "catalog_product", return_value=product), \
         patch.object(main, "usd_to_eur_rate", return_value=(1.08, "2026-12-04")), \
         patch.object(main, "stripe_request") as stripe:
        response = client.post("/purchases", headers=headers,
            json={"product_id": 515, "idempotency_key": "category-denied-001"})
    assert response.status_code == 201
    assert response.json()["decision"] == "BLOCKED"
    assert "category 'headphones' is not allowed" in response.json()["policy_violations"][0].lower()
    stripe.assert_not_called()
