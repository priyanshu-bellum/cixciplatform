"""Approval and publishing of studio posts (BR-MKT-005).

A post goes out only when a person approved exactly what is sent: approval stores a digest of the
caption, link, images, accounts and products, and any later change clears it. CIXCI keeps the
schedule; a worker claims a due post (one claim at a time), checks everything again and sends it
to the provider at once. A lost answer becomes Status unknown and is never sent again by itself.
"""
import hashlib
import json
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import access, ayrshare, facts
from .secrets import seal, unseal  # noqa: F401  (used by the API through this module)
from .http import ProviderError
from .models import Post, PostResult, PostStatus, SocialAccount, SocialProfile, StudioAsset

LEASE = timedelta(minutes=3)
# A scheduled post that could not start within this time is held, not sent late (developer assumption).
LATE_TOLERANCE = timedelta(minutes=30)
MAX_ATTEMPTS = 4
EDITABLE = (PostStatus.DRAFT, PostStatus.REVIEW_REQUIRED, PostStatus.APPROVED, PostStatus.SCHEDULED)
OPEN = EDITABLE + (PostStatus.FAILED, PostStatus.CANCELLED)
# Facebook takes several images or one video, never both; the same rule is kept for every network.
ONE_VIDEO = "A video goes out on its own. Remove the other images, or remove the video."

provider = ayrshare


def full_caption(post):
    return post.caption.strip() + (("\n\n" + post.link.strip()) if post.link.strip() else "")


def digest(post):
    """Fingerprint of everything the public would see and where it goes."""
    assets = {str(pk): str(media) for pk, media in StudioAsset.objects.filter(
        pk__in=post.asset_ids, buyer_entity_reference=post.buyer_entity_reference).values_list("pk", "media_asset")}
    content = {"caption": post.caption, "link": post.link, "networks": sorted(post.networks),
               "media": [assets.get(str(pk), "") for pk in post.asset_ids], "products": sorted(map(str, post.product_ids))}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def is_approved(post):
    return bool(post.approved_digest) and post.approved_version == post.version and post.approved_digest == digest(post)


def public_media_url(media_asset_id):
    from apps.media.utils import uuid_to_b62
    base = (getattr(settings, "MEDIA_BASE_URL", "") or getattr(settings, "FRONTEND_URL", "")).rstrip("/")
    return f"{base}/api/img/{uuid_to_b62(media_asset_id)}"


def connected_accounts(entity_id):
    return {account.network: account for account in SocialAccount.objects.filter(
        profile__buyer_entity_reference=entity_id, profile__is_disabled=False, state="connected")}


def content_problems(post):
    """What stops this post from being approved or sent, apart from accounts; empty when nothing."""
    problems = []
    if not post.caption.strip():
        problems.append("Write a caption.")
    if not post.networks:
        problems.append("Choose at least one account.")
    kinds = list(StudioAsset.objects.filter(pk__in=post.asset_ids, buyer_entity_reference=post.buyer_entity_reference).values_list("kind", flat=True))
    if not post.asset_ids:
        problems.append("Add an image or a video.")
    elif len(kinds) != len(set(map(str, post.asset_ids))):
        problems.append("An image of this post was deleted.")
    elif "video" in kinds and len(kinds) > 1:
        problems.append(ONE_VIDEO)
    if post.link and not post.link.startswith("https://"):
        problems.append("The link must start with https://.")
    return problems


def fact_problems(post, entity):
    """Product changes since the post was written. Nothing is swapped or rewritten silently."""
    if not post.product_ids:
        return []
    now = {row["id"]: row for row in facts.snapshot(entity, post.product_ids)["products"]}
    problems = []
    for before in (post.fact_snapshot or {}).get("products", []):
        current = now.get(before["id"])
        if current is None:
            problems.append(f"{before['name']} is no longer in your active products.")
        elif post.show_price and current["msrp"] != before["msrp"]:
            problems.append(f"The MSRP of {before['name']} changed.")
        elif current["name"] != before["name"]:
            problems.append(f"{before['name']} was renamed.")
    return problems


def dispatch_problems(post, entity):
    reason = access.closed_reason(entity)
    if reason:
        return [reason]
    problems = content_problems(post) + fact_problems(post, entity)
    if not is_approved(post):
        problems.append("The post changed after it was approved.")
    accounts = connected_accounts(entity.id)
    for network in pending_networks(post):
        if network not in accounts:
            problems.append(f"The {network.title()} account is not connected.")
    if not provider.configured():
        problems.append("Publishing is not set up yet.")
    if any(not public_media_url(media).startswith("https://") for media in _media_ids(post)):
        problems.append("Images are not reachable over https from this environment.")
    return problems


def pending_networks(post):
    done = set(post.results.filter(status="published").values_list("network", flat=True))
    return [network for network in post.networks if network not in done]


def _media_ids(post):
    by_id = dict(StudioAsset.objects.filter(pk__in=post.asset_ids).values_list("pk", "media_asset"))
    return [by_id[uuid.UUID(str(pk))] for pk in post.asset_ids if uuid.UUID(str(pk)) in by_id]


def _video(post):
    """The post's video, when it carries one."""
    return StudioAsset.objects.filter(pk__in=post.asset_ids, buyer_entity_reference=post.buyer_entity_reference, kind="video").first()


def _entity(post):
    from apps.tenant.models import CompanyEntity
    return CompanyEntity.objects.select_related("company").get(pk=post.buyer_entity_reference)


def _notify(post, title, body):
    from apps.notification.broadcast import broadcast_notification
    from apps.notification.models import InAppNotification
    row = InAppNotification.objects.create(
        recipient_id=post.created_by, company_scope_reference=post.company_scope_reference,
        event_type="marketing.post.attention", classification="CONFIGURABLE_OPERATIONAL", title=title, body=body,
        source_module="marketing", source_record_id=post.pk, link=f"/studio/posts?post={post.pk}", audit_reference={})
    payload = {"id": str(row.pk), "title": row.title, "body": row.body, "event_type": row.event_type,
               "link": row.link, "is_read": False, "created_at": row.created_at.isoformat()}
    transaction.on_commit(lambda: broadcast_notification(post.created_by, payload))


def hold(post, entity, reasons):
    post.status, post.hold_reason = PostStatus.REVIEW_REQUIRED, " ".join(reasons)[:500]
    post.lease_token = post.lease_expires_at = None
    post.save(update_fields=["status", "hold_reason", "lease_token", "lease_expires_at", "updated_at"])
    access.audit("post.held", entity, None, "Post", post.pk, status="blocked", reasons=reasons)
    _notify(post, "A post was held for review", post.hold_reason)


def enqueue(post_id):
    from .tasks import publish_post
    transaction.on_commit(lambda: publish_post.delay(str(post_id)))


def dispatch(post_id):
    """Claim one due post, check it again and send it. Safe to call twice at once."""
    token = uuid.uuid4()
    with transaction.atomic():
        post = Post.objects.select_for_update().filter(pk=post_id).first()
        now = timezone.now()
        if post is None or post.status != PostStatus.SCHEDULED or (post.scheduled_at and post.scheduled_at > now):
            return
        if post.lease_expires_at and post.lease_expires_at > now:
            return
        entity = _entity(post)
        if post.scheduled_at and now - post.scheduled_at > LATE_TOLERANCE and post.attempt_count == 0:
            return hold(post, entity, ["The scheduled time passed before this post could be sent."])
        problems = dispatch_problems(post, entity)
        if problems:
            return hold(post, entity, problems)
        networks = pending_networks(post)
        profile = SocialProfile.objects.get(buyer_entity_reference=entity.id)
        accounts = connected_accounts(entity.id)
        post.status, post.lease_token, post.lease_expires_at = PostStatus.PROCESSING, token, now + LEASE
        post.attempt_count += 1
        post.provider = provider.NAME
        # Same content and same targets always give the same key, so a repeat cannot post twice.
        post.idempotency_key = hashlib.sha256(f"{post.pk}:{post.approved_digest}:{','.join(sorted(networks))}".encode()).hexdigest()[:48]
        post.save()
        video = _video(post)
        request = {"caption": full_caption(post), "media_urls": [public_media_url(media) for media in _media_ids(post)],
                   "networks": networks, "idempotency_key": post.idempotency_key,
                   "video_ms": video.duration_ms if video else 0,
                   "linked_account_ids": {network: accounts[network].linked_account_id for network in networks}}
        profile_key = unseal(profile.encrypted_profile_key)
    try:
        outcome, error = provider.publish(profile_key, **request), None
    except ProviderError as failure:
        outcome, error = None, failure
    with transaction.atomic():
        post = Post.objects.select_for_update().get(pk=post_id)
        if post.lease_token != token or post.status != PostStatus.PROCESSING:
            return
        post.lease_token = post.lease_expires_at = None
        if error is not None:
            _failed_call(post, entity, error)
        else:
            _record(post, entity, outcome)


def _failed_call(post, entity, error):
    duplicate_key = "idempot" in error.message.casefold()
    if error.uncertain or duplicate_key:
        post.status = PostStatus.STATUS_UNKNOWN
        post.hold_reason = "No answer came back from the publishing service. Check your accounts before sending again."
        _notify(post, "A post needs checking", post.hold_reason)
    elif error.retryable and post.attempt_count < MAX_ATTEMPTS:
        post.status = PostStatus.SCHEDULED
        post.lease_expires_at = timezone.now() + timedelta(seconds=error.retry_after or min(900, 30 * 2 ** post.attempt_count))
    else:
        post.status = PostStatus.FAILED
        post.hold_reason = (error.message or "The publishing service refused the post.")[:500]
        _notify(post, "A post was not published", post.hold_reason)
    post.save()
    access.audit("post.dispatch_failed", entity, None, "Post", post.pk, status="failed", code=error.code,
                 http_status=error.status, outcome=post.status)


def _record(post, entity, outcome):
    for result in outcome["results"]:
        PostResult.objects.update_or_create(post=post, network=result["network"], defaults={
            key: result[key] for key in ("status", "provider_post_id", "post_url", "error_code", "error_message")})
        if result["status"] == "failed" and provider.needs_relink(result["error_code"]):
            SocialAccount.objects.filter(profile__buyer_entity_reference=entity.id, network=result["network"]).update(state="reconnect_required")
    states = {network: state for network, state in post.results.values_list("network", "status")}
    wanted = [states.get(network) for network in post.networks]
    post.provider_post_id = outcome["provider_post_id"] or post.provider_post_id
    if all(state == "published" for state in wanted):
        post.status, post.published_at, post.hold_reason = PostStatus.PUBLISHED, timezone.now(), ""
    elif any(state == "published" for state in wanted):
        post.status, post.published_at = PostStatus.PARTIALLY_PUBLISHED, timezone.now()
        post.hold_reason = "Some accounts did not accept the post."
    elif any(state == "pending" for state in wanted):
        # Accepted but not confirmed; shown as Processing until a result is known.
        post.status = PostStatus.PROCESSING
    else:
        post.status = PostStatus.FAILED
        post.hold_reason = next((row.error_message for row in post.results.all() if row.error_message), "The post was not accepted.")[:500]
    post.save()
    if post.status in (PostStatus.FAILED, PostStatus.PARTIALLY_PUBLISHED):
        _notify(post, "A post was not published everywhere", post.hold_reason)
    access.audit("post.dispatched", entity, None, "Post", post.pk, outcome=post.status,
                 networks=states, provider_post_id=post.provider_post_id, version=post.approved_version)


def publish_due():
    """Beat entry: send posts whose time has come and release claims that never finished."""
    now = timezone.now()
    for post in Post.objects.filter(status=PostStatus.PROCESSING, lease_expires_at__lt=now):
        with transaction.atomic():
            stuck = Post.objects.select_for_update().get(pk=post.pk)
            if stuck.status == PostStatus.PROCESSING and stuck.lease_expires_at and stuck.lease_expires_at < now:
                stuck.status, stuck.lease_token, stuck.lease_expires_at = PostStatus.STATUS_UNKNOWN, None, None
                stuck.hold_reason = "Sending did not finish. Check your accounts before sending again."
                stuck.save()
                _notify(stuck, "A post needs checking", stuck.hold_reason)
    for post in Post.objects.filter(status=PostStatus.PROCESSING, lease_expires_at__isnull=True).exclude(provider_post_id="")[:100]:
        reconcile(post.pk)
    due = Post.objects.filter(status=PostStatus.SCHEDULED, scheduled_at__lte=now).values_list("pk", flat=True)[:200]
    for post_id in due:
        dispatch(post_id)


def reconcile(post_id):
    """Ask the provider what became of a post it accepted but had not confirmed."""
    post = Post.objects.filter(pk=post_id, status=PostStatus.PROCESSING).first()
    profile = SocialProfile.objects.filter(buyer_entity_reference=post.buyer_entity_reference).first() if post else None
    if post is None or profile is None:
        return
    try:
        outcome = provider.post_status(unseal(profile.encrypted_profile_key), post.provider_post_id, pending_networks(post))
    except ProviderError:
        outcome = None
    with transaction.atomic():
        post = Post.objects.select_for_update().get(pk=post_id)
        if post.status != PostStatus.PROCESSING or post.lease_token is not None:
            return
        if outcome is not None:
            _record(post, _entity(post), outcome)
        if post.status == PostStatus.PROCESSING and post.scheduled_at and timezone.now() - post.scheduled_at > timedelta(hours=24):
            post.status = PostStatus.STATUS_UNKNOWN
            post.hold_reason = "The publishing service never confirmed this post. Check your accounts."
            post.save()
            _notify(post, "A post needs checking", post.hold_reason)

