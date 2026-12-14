"""TASK-065: nothing is reported without a DSN, and an event leaves without request bodies,
cookies, credentials, customer values or user identity."""
from copy import deepcopy

from config.error_reporting import FILTERED, init_error_reporting, scrub_event, scrub_query, scrub_text

KEY = "cixci_key_0123456789abcdef0123456789abcdef"

EVENT = {
    "message": f"Dispatch failed for {KEY}",
    "logentry": {"message": "Vendor answered %s", "params": ["Ada Lovelace, 1 Main Street"], "formatted": f"Vendor answered with Bearer bbw_live_secret_token_123"},
    "user": {"id": "42", "email": "ada@example.com", "ip_address": "203.0.113.9"},
    "request": {
        "url": f"https://livenew.cixci.com/api/v1/routing/orders/?api_key={KEY}",
        "method": "POST",
        "data": {"first_name": "Ada", "last_name": "Lovelace", "address1": "1 Main Street"},
        "cookies": {"cixci_sessionid": "cookie-secret"},
        "env": {"REMOTE_ADDR": "203.0.113.9"},
        "headers": {"Authorization": "Bearer jwt-secret", "X-API-Key": KEY, "Cookie": "cixci_sessionid=cookie-secret",
                    "Balaji-Signature": "t=1,v1=abc", "User-Agent": "lovable/1.0", "Content-Type": "application/json"},
        "query_string": f"search=case&token=query-secret&api_key={KEY}",
    },
    "exception": {"values": [{"type": "RuntimeError", "value": f"Vendor refused the order sent with {KEY} (Bearer bbw_live_secret_token_123)"}]},
    "breadcrumbs": {"values": [
        {"category": "query", "message": "SELECT ... WHERE email = %s", "data": {"db.params": ["ada@example.com"]}},
        {"category": "httplib", "message": f"GET https://shop.balajibrands.com/api/v1/items?key={KEY}", "data": {"http.query": "secret"}},
    ]},
}


def test_event_leaves_without_bodies_cookies_credentials_or_user():
    event = scrub_event(deepcopy(EVENT))
    text = str(event)
    for secret in ("0123456789abcdef0123456789abcdef", "bbw_live_secret_token_123", "jwt-secret", "cookie-secret", "query-secret",
                   "Lovelace", "1 Main Street", "ada@example.com", "203.0.113.9", "t=1,v1=abc"):
        assert secret not in text, secret
    request = event["request"]
    assert "data" not in request and "cookies" not in request and "env" not in request and "user" not in event
    # What helps to find the error stays.
    assert request["method"] == "POST" and request["url"].startswith("https://livenew.cixci.com/api/v1/routing/orders/")
    assert request["headers"] == {"Authorization": FILTERED, "X-API-Key": FILTERED, "Cookie": FILTERED, "Balaji-Signature": FILTERED,
                                  "User-Agent": "lovable/1.0", "Content-Type": "application/json"}
    assert request["query_string"] == f"search=case&token={FILTERED}&api_key={FILTERED}"
    assert event["exception"]["values"][0]["value"] == f"Vendor refused the order sent with cixci_key_{FILTERED} (Bearer {FILTERED})"
    assert event["exception"]["values"][0]["type"] == "RuntimeError"
    assert [crumb["category"] for crumb in event["breadcrumbs"]["values"]] == ["query", "httplib"]
    assert all("data" not in crumb for crumb in event["breadcrumbs"]["values"])


def test_query_strings_in_every_shape_the_sdk_sends():
    assert scrub_query("page=2&search=iphone") == "page=2&search=iphone"
    assert scrub_query([["api_key", "abc"], ["search", "case"], ["token", "x"]]) == [["api_key", FILTERED], ["search", "case"], ["token", FILTERED]]
    assert scrub_query({"password": "p", "q": "case"}) == {"password": FILTERED, "q": "case"}
    assert scrub_query(None) is None


def test_text_masks_api_keys_and_bearer_tokens_only():
    assert scrub_text(f"key {KEY} and Api-Key abcdefgh12345678") == f"key cixci_key_{FILTERED} and Api-Key {FILTERED}"
    assert scrub_text("Order LINES-1 was refused: Zip code 20176 is in VA, not VT.") == "Order LINES-1 was refused: Zip code 20176 is in VA, not VT."
    assert scrub_text(None) is None


def test_events_without_a_request_or_with_odd_shapes_pass_through():
    assert scrub_event({}) == {}
    assert scrub_event({"request": "not a dict", "exception": None, "breadcrumbs": []}) == {"request": "not a dict", "exception": None, "breadcrumbs": []}


def test_nothing_is_started_without_a_dsn():
    assert init_error_reporting("", "test") is False


def test_reporting_is_off_in_the_test_run(settings):
    import sentry_sdk
    assert settings.GLITCHTIP_DSN == "" or not sentry_sdk.get_client().is_active()


def test_traces_rate_is_a_fraction_and_off_by_default():
    from config.error_reporting import traces_rate
    assert [traces_rate(v) for v in ("", None, "0", "0.05", "7", "-1", "x")] == [0.0, 0.0, 0.0, 0.05, 1.0, 0.0, 0.0]


def test_a_trace_loses_span_details_and_is_scrubbed():
    from config.error_reporting import scrub_transaction
    event = {"type": "transaction", "request": {"query_string": "q=alice@example.com"},
             "spans": [{"op": "db", "description": "SELECT 1", "data": {"db.params": ["secret"]}}]}
    out = scrub_transaction(event)
    assert "data" not in out["spans"][0] and out["spans"][0]["description"] == "SELECT 1"
    assert "alice@example.com" not in str(out)
