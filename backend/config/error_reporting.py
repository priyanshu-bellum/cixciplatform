"""Error reporting to the self-hosted GlitchTip (errors.cixci.com).

GlitchTip speaks the Sentry protocol, so the Sentry SDK is the client. Nothing is sent
unless GLITCHTIP_DSN is set, which keeps local development and tests silent.

What leaves the application is deliberately small: the exception, its stack trace
(without local variable values), the URL path and method, and the environment name.
Request bodies, cookies, credentials, customer names/addresses and user identity are
not sent; see ``scrub_event`` for the last check before an event goes out.
"""
import re

FILTERED = "[Filtered]"
# Header and query-string names that carry credentials.
SENSITIVE_NAME = re.compile(r"key|token|secret|password|passwd|authorization|cookie|signature|credential", re.IGNORECASE)
# A company API key anywhere in free text (exception messages, URLs).
API_KEY = re.compile(r"cixci_key_[0-9a-fA-F]+")
BEARER = re.compile(r"(?i)\b(bearer|api-key)\s+[A-Za-z0-9._~+/=-]{8,}")


def scrub_text(value):
    """Mask credentials that can appear inside a message or a URL."""
    if not isinstance(value, str):
        return value
    return BEARER.sub(lambda match: f"{match.group(1)} {FILTERED}", API_KEY.sub("cixci_key_" + FILTERED, value))


def scrub_query(query):
    """Mask the value of credential-like parameters in a query string (text or pairs)."""
    if isinstance(query, str):
        parts = []
        for pair in query.split("&"):
            name, separator, value = pair.partition("=")
            parts.append(f"{name}{separator}{FILTERED}" if separator and SENSITIVE_NAME.search(name) else scrub_text(pair))
        return "&".join(parts)
    if isinstance(query, (list, tuple)):
        return [[name, FILTERED if SENSITIVE_NAME.search(str(name)) else scrub_text(value)] for name, value in query]
    if isinstance(query, dict):
        return {name: FILTERED if SENSITIVE_NAME.search(str(name)) else scrub_text(value) for name, value in query.items()}
    return query


def scrub_event(event, hint=None):
    """Last check before an event is sent: no bodies, cookies, credentials or user identity."""
    request = event.get("request")
    if isinstance(request, dict):
        request.pop("data", None)       # request body: may hold customer names and addresses
        request.pop("cookies", None)
        request.pop("env", None)        # server environment, client IP
        headers = request.get("headers")
        if isinstance(headers, dict):
            request["headers"] = {name: FILTERED if SENSITIVE_NAME.search(str(name)) else value for name, value in headers.items()}
        if "query_string" in request:
            request["query_string"] = scrub_query(request["query_string"])
        if "url" in request:
            request["url"] = scrub_text(request["url"])
    event.pop("user", None)
    for entry in (event.get("exception") or {}).get("values") or []:
        if isinstance(entry, dict) and "value" in entry:
            entry["value"] = scrub_text(entry["value"])
    if isinstance(event.get("message"), str):
        event["message"] = scrub_text(event["message"])
    logentry = event.get("logentry")
    if isinstance(logentry, dict):
        for field in ("message", "formatted"):
            if field in logentry:
                logentry[field] = scrub_text(logentry[field])
        logentry.pop("params", None)
    for crumb in (event.get("breadcrumbs") or {}).get("values") or [] if isinstance(event.get("breadcrumbs"), dict) else []:
        if isinstance(crumb, dict):
            if "message" in crumb:
                crumb["message"] = scrub_text(crumb["message"])
            crumb.pop("data", None)     # SQL parameters, outgoing request details
    return event


def scrub_transaction(event, hint=None):
    """A performance trace: scrubbed like an error; the query string and span details (query
    parameters, request and response data) are dropped; paths, span names and timings stay."""
    event = scrub_event(event, hint)
    request = event.get("request")
    if isinstance(request, dict):
        request.pop("query_string", None)   # search text (names, emails) is not needed for timings
    for span in event.get("spans") or []:
        if isinstance(span, dict):
            span.pop("data", None)
    return event


def traces_rate(value):
    """GLITCHTIP_TRACES_SAMPLE_RATE as a fraction 0..1 (0 = no performance tracing)."""
    try:
        rate = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return min(max(rate, 0.0), 1.0)


def init_error_reporting(dsn, environment, release="", traces_sample_rate=0.0):
    """Start the SDK. Called from settings in every process (web, Celery worker, beat).

    traces_sample_rate > 0 also sends that share of web requests as performance traces, so slow
    endpoints and their slow queries show in GlitchTip; they are scrubbed like errors.
    """
    if not dsn:
        return False
    import sentry_sdk

    sentry_sdk.init(
        dsn=dsn,
        environment=environment or "unknown",
        release=release or None,
        send_default_pii=False,
        include_local_variables=False,    # variable values can hold customer data and credentials
        max_request_body_size="never",
        traces_sample_rate=traces_rate(traces_sample_rate),   # 0 unless GLITCHTIP_TRACES_SAMPLE_RATE is set
        auto_session_tracking=False,      # GlitchTip does not support sessions
        before_send=scrub_event,
        before_send_transaction=scrub_transaction,
    )
    return True
