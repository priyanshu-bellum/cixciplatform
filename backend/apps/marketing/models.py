"""Marketing Studio: a buyer turns products it added into social posts (TASK-111, BR-MKT-001..006).

A separate module: nothing outside it reads these tables. Tenant references are bare UUIDs as in
the other modules. Images a buyer makes are stored as media assets owned by "marketing"; product
masters are never changed.
"""
import uuid

from django.db import models


class StudioSettings(models.Model):
    """Platform-wide switch and provider keys, one row (pk 1). Keys are stored encrypted and are
    never returned by the API; a value here wins over the environment setting of the same name."""
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    is_enabled = models.BooleanField(default=False)
    llm_provider = models.CharField(max_length=20, blank=True)
    llm_model = models.CharField(max_length=80, blank=True)
    encrypted_llm_api_key = models.TextField(blank=True)
    llm_key_hint = models.CharField(max_length=8, blank=True)
    encrypted_ayrshare_api_key = models.TextField(blank=True)
    ayrshare_key_hint = models.CharField(max_length=8, blank=True)
    updated_by = models.UUIDField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "marketing_studio_settings"


class StudioEntitlement(models.Model):
    """Whether a buyer company may use the studio; changed only by a CIXCI admin (BR-MKT-001)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_reference = models.UUIDField(unique=True)
    is_enabled = models.BooleanField(default=False)
    changed_by = models.UUIDField(null=True, blank=True)
    changed_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "marketing_studio_entitlement"


class BrandProfile(models.Model):
    """A buyer entity's brand voice and post defaults. ``version`` rises on every change."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_scope_reference = models.UUIDField(db_index=True)
    buyer_entity_reference = models.UUIDField(unique=True)
    brand_name = models.CharField(max_length=120, blank=True)
    tone = models.CharField(max_length=40, blank=True, default="friendly")
    voice_notes = models.TextField(blank=True)
    avoid_words = models.JSONField(default=list, blank=True)
    hashtags = models.JSONField(default=list, blank=True)
    # {sku} is replaced by the product SKU; empty means posts carry no link unless one is typed.
    storefront_url_template = models.CharField(max_length=500, blank=True)
    brand_color = models.CharField(max_length=9, blank=True)
    logo_asset = models.UUIDField(null=True, blank=True)
    timezone = models.CharField(max_length=64, blank=True, default="America/New_York")
    ai_assist = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)
    updated_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "marketing_brand_profile"


class StudioAsset(models.Model):
    """An image the buyer made in the studio (creative) or brought in (upload, logo), or a short
    video made from a design (video). A video keeps a still picture of itself as its poster."""
    KINDS = (("creative", "Creative"), ("upload", "Upload"), ("logo", "Logo"), ("video", "Video"))

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_scope_reference = models.UUIDField(db_index=True)
    buyer_entity_reference = models.UUIDField(db_index=True)
    kind = models.CharField(max_length=12, choices=KINDS, default="creative")
    name = models.CharField(max_length=160, blank=True)
    media_asset = models.UUIDField(help_text="media.MediaAsset holding the file")
    poster_asset = models.UUIDField(null=True, blank=True, help_text="media.MediaAsset holding a video's still picture")
    duration_ms = models.PositiveIntegerField(default=0, help_text="Length of a video; 0 for an image")
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    # Editor document, so a creative can be opened and changed again.
    design = models.JSONField(null=True, blank=True)
    product_ids = models.JSONField(default=list, blank=True)
    created_by = models.UUIDField()
    updated_by = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "marketing_studio_asset"
        ordering = ["-updated_at"]


class PostStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    REVIEW_REQUIRED = "review_required", "Review required"
    APPROVED = "approved", "Approved"
    SCHEDULED = "scheduled", "Scheduled"
    PROCESSING = "processing", "Processing"
    PUBLISHED = "published", "Published"
    PARTIALLY_PUBLISHED = "partially_published", "Partially published"
    FAILED = "failed", "Failed"
    CANCELLED = "cancelled", "Cancelled"
    STATUS_UNKNOWN = "status_unknown", "Status unknown"


class Post(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_scope_reference = models.UUIDField(db_index=True)
    buyer_entity_reference = models.UUIDField(db_index=True)
    status = models.CharField(max_length=24, choices=PostStatus.choices, default=PostStatus.DRAFT, db_index=True)
    goal = models.CharField(max_length=40, blank=True, default="product_awareness")
    product_ids = models.JSONField(default=list, blank=True)
    device_reference = models.UUIDField(null=True, blank=True)
    caption = models.TextField(blank=True)
    link = models.CharField(max_length=500, blank=True)
    show_price = models.BooleanField(default=False)
    asset_ids = models.JSONField(default=list, blank=True)
    networks = models.JSONField(default=list, blank=True)
    ai_generated = models.BooleanField(default=False)
    # Product facts as they were when the post was last saved (name, SKU, MSRP, devices).
    fact_snapshot = models.JSONField(default=dict, blank=True)

    version = models.PositiveIntegerField(default=1)
    approved_version = models.PositiveIntegerField(null=True, blank=True)
    approved_digest = models.CharField(max_length=64, blank=True)
    approved_by = models.UUIDField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)

    scheduled_at = models.DateTimeField(null=True, blank=True, db_index=True)
    timezone = models.CharField(max_length=64, blank=True)
    hold_reason = models.CharField(max_length=500, blank=True)

    # Dispatch (one claim at a time; see publishing.py).
    idempotency_key = models.CharField(max_length=64, blank=True)
    lease_token = models.UUIDField(null=True, blank=True)
    lease_expires_at = models.DateTimeField(null=True, blank=True)
    attempt_count = models.PositiveIntegerField(default=0)
    provider = models.CharField(max_length=30, blank=True)
    provider_post_id = models.CharField(max_length=120, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)

    created_by = models.UUIDField()
    updated_by = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "marketing_post"
        ordering = ["-updated_at"]


class PostResult(models.Model):
    """What happened on one network; one network failing never hides another's success."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="results")
    network = models.CharField(max_length=30)
    status = models.CharField(max_length=20)  # published | failed | pending
    provider_post_id = models.CharField(max_length=200, blank=True)
    post_url = models.CharField(max_length=1000, blank=True)
    error_code = models.CharField(max_length=60, blank=True)
    error_message = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "marketing_post_result"
        constraints = [models.UniqueConstraint(fields=["post", "network"], name="marketing_post_result_once")]


class SocialProfile(models.Model):
    """The publishing provider's profile of one buyer entity. The key never leaves the backend."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_scope_reference = models.UUIDField(db_index=True)
    buyer_entity_reference = models.UUIDField(unique=True)
    provider = models.CharField(max_length=30, default="ayrshare")
    provider_ref = models.CharField(max_length=120, blank=True)
    encrypted_profile_key = models.TextField(blank=True)
    is_disabled = models.BooleanField(default=False)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "marketing_social_profile"


class SocialAccount(models.Model):
    STATES = (("connected", "Connected"), ("reconnect_required", "Reconnect required"),
              ("disconnected", "Disconnected"), ("restricted", "Restricted"))

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    profile = models.ForeignKey(SocialProfile, on_delete=models.CASCADE, related_name="accounts")
    network = models.CharField(max_length=30)
    display_name = models.CharField(max_length=200, blank=True)
    profile_url = models.CharField(max_length=500, blank=True)
    image_url = models.CharField(max_length=1000, blank=True)
    linked_account_id = models.CharField(max_length=120, blank=True)
    state = models.CharField(max_length=20, choices=STATES, default="connected")
    verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "marketing_social_account"
        constraints = [models.UniqueConstraint(fields=["profile", "network"], name="marketing_social_account_once")]


class GenerationRecord(models.Model):
    """One caption drafting request: what was asked, by which model, and what came back."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    company_scope_reference = models.UUIDField(db_index=True)
    buyer_entity_reference = models.UUIDField(db_index=True)
    post = models.ForeignKey(Post, null=True, blank=True, on_delete=models.SET_NULL, related_name="generations")
    provider = models.CharField(max_length=30)
    model = models.CharField(max_length=80, blank=True)
    prompt_version = models.CharField(max_length=20)
    brand_version = models.PositiveIntegerField(default=0)
    brief = models.JSONField(default=dict)
    output = models.JSONField(default=dict)
    warnings = models.JSONField(default=list, blank=True)
    outcome = models.CharField(max_length=20)  # ok | fallback | failed
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    created_by = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "marketing_generation_record"
        ordering = ["-created_at"]
