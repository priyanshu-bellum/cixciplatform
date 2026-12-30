"""Bounded HTTPS JSON calls for the studio's providers (language model, social publishing).

Same safety as the other integrations: HTTPS only, the host is resolved once and pinned, private
addresses are refused, responses are size-capped. No SDK.
"""
import http.client
import json
import ssl

from apps.integration.catalog_transport import (
    CatalogTransportError, PinnedHTTPSConnection, public_target, retry_after_seconds,
)

MAX_RESPONSE = 2 * 1024 * 1024


class ProviderError(Exception):
    def __init__(self, code, *, status=None, retry_after=None, message="", payload=None, uncertain=False):
        self.code, self.status, self.retry_after = code, status, retry_after
        self.message = str(message or "")[:300]
        self.payload = payload
        # The request left and no answer came back: the provider may or may not have acted.
        self.uncertain = uncertain
        super().__init__(code)

    @property
    def retryable(self):
        return self.status is not None and (self.status == 429 or self.status >= 500)


def call(base_url, method, path, *, headers, body=None, timeout=20, accepted=(200, 201)):
    """Returns the decoded JSON object. Raises ProviderError; ``payload`` carries a JSON error body."""
    try:
        host, base_path, addresses = public_target(base_url)
    except CatalogTransportError:
        raise ProviderError("NETWORK_UNAVAILABLE") from None
    encoded = json.dumps(body, separators=(",", ":")).encode() if body is not None else None
    send = {"Accept": "application/json", "Accept-Encoding": "identity", "User-Agent": "CIXCI-Marketing-Studio/1", **headers}
    if encoded is not None:
        send["Content-Type"] = "application/json"
    client = PinnedHTTPSConnection(host, addresses[0])
    client.timeout = timeout
    sent = False
    try:
        client.connect()
        sent = True
        client.request(method, base_path.rstrip("/") + path, body=encoded, headers=send)
        response = client.getresponse()
        raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ProviderError("RESPONSE_TOO_LARGE", status=502)
        try:
            payload = json.loads(raw) if raw else {}
        except ValueError:
            payload = None
        if response.status not in accepted:
            fallback = {401: "AUTHENTICATION_FAILED", 403: "ACCESS_DENIED", 404: "NOT_FOUND", 429: "RATE_LIMITED"}.get(
                response.status, "PROVIDER_UNAVAILABLE" if response.status >= 500 else "PROVIDER_REJECTED")
            raise ProviderError(fallback, status=response.status, payload=payload if isinstance(payload, dict) else None,
                                message=_message(payload), retry_after=retry_after_seconds(response.getheader("Retry-After")))
        if not isinstance(payload, dict):
            raise ProviderError("INVALID_RESPONSE", status=502)
        return payload
    except ProviderError:
        raise
    except (OSError, http.client.HTTPException, ssl.SSLError):
        raise ProviderError("NETWORK_UNAVAILABLE", uncertain=sent) from None
    finally:
        client.close()


def _message(payload):
    if not isinstance(payload, dict):
        return ""
    error = payload.get("error")
    if isinstance(error, dict):
        return error.get("message") or ""
    return payload.get("message") or (error if isinstance(error, str) else "")
