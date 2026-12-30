"""Ayrshare REST adapter: the studio's social publishing provider.

Contract read from the Ayrshare documentation on 2026-12-30 (apis/overview, profiles/create-profile,
profiles/create-link-session, user/profile-details, profiles/unlink-social-network, post/post):
- Base https://api.ayrshare.com/api; ``Authorization: Bearer <primary API key>`` on every call and
  ``Profile-Key: <profile key>`` to act for one User Profile.
- POST /profiles {title} -> {refId, profileKey}; the profile key cannot be read again.
- POST /profiles/link-sessions (Profile-Key header) -> {url, expiresAt}; the URL opens in a new
  tab, never an iframe, and lasts five minutes by default.
- GET /user -> accounts[{platform, linkedAccountId, displayName}], displayNames[{platform,
  displayName, userImage, profileUrl}], activeSocialAccounts[].
- DELETE /profiles/social {platform}.
- POST /post {post, platforms, mediaUrls, idempotencyKey, linkedAccountIds}; with a Profile-Key the
  answer is wrapped in posts[0]; a 400 carries errors[{platform, code, message}] next to postIds[].
- A video (post/post, social-networks/instagram and /facebook, read 2026-12-30): one video URL in
  mediaUrls with isVideo true when the URL does not end in .mp4; "Videos require a paid plan".
  Instagram posts a single video as a Reel; instagramOptions.shareReelsFeed lets it show in the
  feed too and thumbNailOffset (milliseconds) picks the cover frame. Facebook takes several images
  or one video, never both; without faceBookOptions.reels it is a normal Page video, which is
  what is sent here (Reels need 9:16 and answer in their own way).
Not verified against a live account: no Ayrshare key was available when this was written.

Campaign logic never reads provider payloads; it gets the normalized values returned here.
"""
from django.conf import settings

from .http import ProviderError, call

API_BASE = "https://api.ayrshare.com/api"
NAME = "ayrshare"
# First release (developer assumption, BR-MKT-006).
NETWORKS = ("facebook", "instagram", "linkedin")
# Provider codes that mean the account must be linked again.
RELINK_CODES = {156, 161}


def api_key():
    """The primary API key: the one a CIXCI admin saved in Settings, else the environment's."""
    from .secrets import stored_settings, unseal
    saved = stored_settings()
    return (unseal(saved.encrypted_ayrshare_api_key) if saved else "") or getattr(settings, "AYRSHARE_API_KEY", "") or ""


def verify():
    """Cheapest authenticated read with the primary key; raises ProviderError when it is refused."""
    return _call("GET", "/user")


def configured():
    return bool(api_key())


def _headers(profile_key=None):
    headers = {"Authorization": "Bearer " + api_key()}
    if profile_key:
        headers["Profile-Key"] = profile_key
    return headers


def _call(method, path, *, profile_key=None, body=None, accepted=(200,)):
    if not configured():
        raise ProviderError("NOT_CONFIGURED", status=503)
    return call(API_BASE, method, path, headers=_headers(profile_key), body=body, accepted=accepted)


def create_profile(title):
    data = _call("POST", "/profiles", body={"title": title[:100]})
    if not data.get("profileKey"):
        raise ProviderError("INVALID_RESPONSE", status=502)
    return {"ref": str(data.get("refId") or ""), "key": str(data["profileKey"])}


def link_url(profile_key):
    """A short-lived page where the buyer signs in to its social accounts."""
    data = _call("POST", "/profiles/link-sessions", profile_key=profile_key,
                 body={"logout": True, "allowedSocial": list(NETWORKS)})
    url = str(data.get("url") or "")
    if not url.startswith("https://"):
        raise ProviderError("INVALID_RESPONSE", status=502)
    return {"url": url, "expires_at": data.get("expiresAt")}


def accounts(profile_key):
    """Accounts linked to the profile, as [{network, display_name, profile_url, image_url, linked_account_id}]."""
    data = _call("GET", "/user", profile_key=profile_key)
    active = {str(value) for value in data.get("activeSocialAccounts") or [] if isinstance(value, str)}
    ids = {row.get("platform"): row for row in data.get("accounts") or [] if isinstance(row, dict)}
    shown = {row.get("platform"): row for row in data.get("displayNames") or [] if isinstance(row, dict)}
    result = []
    for network in sorted(active | set(ids)):
        if network not in NETWORKS:
            continue
        name, link = shown.get(network, {}), ids.get(network, {})
        result.append({
            "network": network,
            "display_name": str(name.get("displayName") or link.get("displayName") or "")[:200],
            "profile_url": _https(name.get("profileUrl"))[:500], "image_url": _https(name.get("userImage"))[:1000],
            "linked_account_id": str(link.get("linkedAccountId") or "")[:120],
        })
    return result


def unlink(profile_key, network):
    _call("DELETE", "/profiles/social", profile_key=profile_key, body={"platform": network})


def publish(profile_key, *, caption, media_urls, networks, idempotency_key, linked_account_ids=None, video_ms=0):
    """Send now. Returns {provider_post_id, results: [{network, status, provider_post_id, post_url,
    error_code, error_message}]} with one result per requested network. video_ms is the length of
    the video when the one media URL is a video, else 0."""
    body = {"post": caption, "platforms": list(networks), "mediaUrls": list(media_urls), "idempotencyKey": idempotency_key}
    if video_ms:
        # CIXCI media addresses carry no file ending, so the kind is stated.
        body["isVideo"] = True
        if "instagram" in networks:
            # A studio video ends on the finished design; that frame is the cover, not the empty first one.
            body["instagramOptions"] = {"shareReelsFeed": True, "thumbNailOffset": max(0, video_ms - 300)}
    linked = {network: value for network, value in (linked_account_ids or {}).items() if value and network in networks}
    if linked:
        body["linkedAccountIds"] = linked
    try:
        data = _call("POST", "/post", profile_key=profile_key, body=body)
    except ProviderError as error:
        # A rejected post still says what happened per network.
        if error.status == 400 and isinstance(error.payload, dict) and (error.payload.get("errors") or error.payload.get("posts")):
            data = error.payload
        else:
            raise
    return normalize_post(data, networks)


def post_status(profile_key, provider_post_id, networks):
    """GET /post/{id}: the same per-network shape as a publish answer."""
    from urllib.parse import quote
    return normalize_post(_call("GET", "/post/" + quote(provider_post_id, safe=""), profile_key=profile_key), networks)


def normalize_post(data, networks):
    posts = data.get("posts")
    if isinstance(posts, list) and posts and isinstance(posts[0], dict):
        data = posts[0]
    results = {}
    for row in data.get("postIds") or []:
        if not isinstance(row, dict) or row.get("platform") not in networks:
            continue
        state = "published" if row.get("status") == "success" else "failed" if row.get("status") == "error" else "pending"
        results[row["platform"]] = {
            "network": row["platform"], "status": state, "provider_post_id": str(row.get("id") or "")[:200],
            "post_url": _https(row.get("postUrl"))[:1000], "error_code": "", "error_message": ""}
    general = None
    for row in data.get("errors") or []:
        if not isinstance(row, dict):
            continue
        failure = {"status": "failed", "provider_post_id": "", "post_url": "",
                   "error_code": str(row.get("code") or "")[:60], "error_message": str(row.get("message") or "")[:500]}
        if row.get("platform") in networks:
            results.setdefault(row["platform"], {"network": row["platform"], **failure})
        elif general is None:
            general = failure
    if general is None and not results and data.get("status") == "error":
        general = {"status": "failed", "provider_post_id": "", "post_url": "",
                   "error_code": str(data.get("code") or "")[:60], "error_message": str(data.get("message") or "")[:500]}
    for network in networks:
        if network not in results:
            results[network] = {"network": network, **(general or {
                "status": "pending", "provider_post_id": "", "post_url": "", "error_code": "", "error_message": ""})}
    return {"provider_post_id": str(data.get("id") or "")[:120], "results": [results[network] for network in networks]}


def needs_relink(error_code):
    return str(error_code).isdigit() and int(error_code) in RELINK_CODES


def _https(value):
    return value if isinstance(value, str) and value.startswith("https://") else ""
