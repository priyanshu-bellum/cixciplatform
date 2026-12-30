# marketing — model definition reference

Generated from Django metadata using test settings. No database queried.
This describes checked-in definitions, not applied/deployed schema.

## marketing.BrandProfile

Table: `marketing_brand_profile`. Source: [backend/apps/marketing/models.py](../../../../backend/apps/marketing/models.py).

| Field / column | Django type | Constraints / defaults | Relationship |
|---|---|---|---|
| `id` / `id` | `UUIDField` | `PK; unique; NOT NULL; length=32; default="uuid.uuid4 (callable; not evaluated)"` | `—` |
| `company_scope_reference` / `company_scope_reference` | `UUIDField` | `indexed; NOT NULL; length=32; default="<not set>"` | `—` |
| `buyer_entity_reference` / `buyer_entity_reference` | `UUIDField` | `unique; NOT NULL; length=32; default="<not set>"` | `—` |
| `brand_name` / `brand_name` | `CharField` | `NOT NULL; blank allowed; length=120; default="<not set>"` | `—` |
| `tone` / `tone` | `CharField` | `NOT NULL; blank allowed; length=40; default="friendly"` | `—` |
| `voice_notes` / `voice_notes` | `TextField` | `NOT NULL; blank allowed; default="<not set>"` | `—` |
| `avoid_words` / `avoid_words` | `JSONField` | `NOT NULL; blank allowed; default="builtins.list (callable; not evaluated)"` | `—` |
| `hashtags` / `hashtags` | `JSONField` | `NOT NULL; blank allowed; default="builtins.list (callable; not evaluated)"` | `—` |
| `storefront_url_template` / `storefront_url_template` | `CharField` | `NOT NULL; blank allowed; length=500; default="<not set>"` | `—` |
| `brand_color` / `brand_color` | `CharField` | `NOT NULL; blank allowed; length=9; default="<not set>"` | `—` |
| `logo_asset` / `logo_asset` | `UUIDField` | `NULL; blank allowed; length=32; default="<not set>"` | `—` |
| `timezone` / `timezone` | `CharField` | `NOT NULL; blank allowed; length=64; default="America/New_York"` | `—` |
| `ai_assist` / `ai_assist` | `BooleanField` | `NOT NULL; default=false` | `—` |
| `version` / `version` | `PositiveIntegerField` | `NOT NULL; default=1` | `—` |
| `updated_by` / `updated_by` | `UUIDField` | `NULL; blank allowed; length=32; default="<not set>"` | `—` |
| `created_at` / `created_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now_add; default="<not set>"` | `—` |
| `updated_at` / `updated_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now; default="<not set>"` | `—` |

Indexes: `[]`.

Constraints: `[]`.

Unique together: `[]`. Ordering: `[]`.

## marketing.GenerationRecord

Table: `marketing_generation_record`. Source: [backend/apps/marketing/models.py](../../../../backend/apps/marketing/models.py).

| Field / column | Django type | Constraints / defaults | Relationship |
|---|---|---|---|
| `id` / `id` | `UUIDField` | `PK; unique; NOT NULL; length=32; default="uuid.uuid4 (callable; not evaluated)"` | `—` |
| `company_scope_reference` / `company_scope_reference` | `UUIDField` | `indexed; NOT NULL; length=32; default="<not set>"` | `—` |
| `buyer_entity_reference` / `buyer_entity_reference` | `UUIDField` | `indexed; NOT NULL; length=32; default="<not set>"` | `—` |
| `post` / `post_id` | `ForeignKey` | `indexed; NULL; blank allowed; default="<not set>"` | `marketing.Post; SET_NULL; reverse=generations` |
| `provider` / `provider` | `CharField` | `NOT NULL; length=30; default="<not set>"` | `—` |
| `model` / `model` | `CharField` | `NOT NULL; blank allowed; length=80; default="<not set>"` | `—` |
| `prompt_version` / `prompt_version` | `CharField` | `NOT NULL; length=20; default="<not set>"` | `—` |
| `brand_version` / `brand_version` | `PositiveIntegerField` | `NOT NULL; default=0` | `—` |
| `brief` / `brief` | `JSONField` | `NOT NULL; default="builtins.dict (callable; not evaluated)"` | `—` |
| `output` / `output` | `JSONField` | `NOT NULL; default="builtins.dict (callable; not evaluated)"` | `—` |
| `warnings` / `warnings` | `JSONField` | `NOT NULL; blank allowed; default="builtins.list (callable; not evaluated)"` | `—` |
| `outcome` / `outcome` | `CharField` | `NOT NULL; length=20; default="<not set>"` | `—` |
| `input_tokens` / `input_tokens` | `PositiveIntegerField` | `NOT NULL; default="<redacted>"` | `—` |
| `output_tokens` / `output_tokens` | `PositiveIntegerField` | `NOT NULL; default="<redacted>"` | `—` |
| `created_by` / `created_by` | `UUIDField` | `NOT NULL; length=32; default="<not set>"` | `—` |
| `created_at` / `created_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now_add; default="<not set>"` | `—` |

Indexes: `[]`.

Constraints: `[]`.

Unique together: `[]`. Ordering: `["-created_at"]`.

## marketing.Post

Table: `marketing_post`. Source: [backend/apps/marketing/models.py](../../../../backend/apps/marketing/models.py).

| Field / column | Django type | Constraints / defaults | Relationship |
|---|---|---|---|
| `id` / `id` | `UUIDField` | `PK; unique; NOT NULL; length=32; default="uuid.uuid4 (callable; not evaluated)"` | `—` |
| `company_scope_reference` / `company_scope_reference` | `UUIDField` | `indexed; NOT NULL; length=32; default="<not set>"` | `—` |
| `buyer_entity_reference` / `buyer_entity_reference` | `UUIDField` | `indexed; NOT NULL; length=32; default="<not set>"` | `—` |
| `status` / `status` | `CharField` | `indexed; NOT NULL; length=24; default="draft"` | `—` |
| `goal` / `goal` | `CharField` | `NOT NULL; blank allowed; length=40; default="product_awareness"` | `—` |
| `product_ids` / `product_ids` | `JSONField` | `NOT NULL; blank allowed; default="builtins.list (callable; not evaluated)"` | `—` |
| `device_reference` / `device_reference` | `UUIDField` | `NULL; blank allowed; length=32; default="<not set>"` | `—` |
| `caption` / `caption` | `TextField` | `NOT NULL; blank allowed; default="<not set>"` | `—` |
| `link` / `link` | `CharField` | `NOT NULL; blank allowed; length=500; default="<not set>"` | `—` |
| `show_price` / `show_price` | `BooleanField` | `NOT NULL; default=false` | `—` |
| `asset_ids` / `asset_ids` | `JSONField` | `NOT NULL; blank allowed; default="builtins.list (callable; not evaluated)"` | `—` |
| `networks` / `networks` | `JSONField` | `NOT NULL; blank allowed; default="builtins.list (callable; not evaluated)"` | `—` |
| `ai_generated` / `ai_generated` | `BooleanField` | `NOT NULL; default=false` | `—` |
| `fact_snapshot` / `fact_snapshot` | `JSONField` | `NOT NULL; blank allowed; default="builtins.dict (callable; not evaluated)"` | `—` |
| `version` / `version` | `PositiveIntegerField` | `NOT NULL; default=1` | `—` |
| `approved_version` / `approved_version` | `PositiveIntegerField` | `NULL; blank allowed; default="<not set>"` | `—` |
| `approved_digest` / `approved_digest` | `CharField` | `NOT NULL; blank allowed; length=64; default="<not set>"` | `—` |
| `approved_by` / `approved_by` | `UUIDField` | `NULL; blank allowed; length=32; default="<not set>"` | `—` |
| `approved_at` / `approved_at` | `DateTimeField` | `NULL; blank allowed; default="<not set>"` | `—` |
| `scheduled_at` / `scheduled_at` | `DateTimeField` | `indexed; NULL; blank allowed; default="<not set>"` | `—` |
| `timezone` / `timezone` | `CharField` | `NOT NULL; blank allowed; length=64; default="<not set>"` | `—` |
| `hold_reason` / `hold_reason` | `CharField` | `NOT NULL; blank allowed; length=500; default="<not set>"` | `—` |
| `idempotency_key` / `idempotency_key` | `CharField` | `NOT NULL; blank allowed; length=64; default="<not set>"` | `—` |
| `lease_token` / `lease_token` | `UUIDField` | `NULL; blank allowed; length=32; default="<not set>"` | `—` |
| `lease_expires_at` / `lease_expires_at` | `DateTimeField` | `NULL; blank allowed; default="<not set>"` | `—` |
| `attempt_count` / `attempt_count` | `PositiveIntegerField` | `NOT NULL; default=0` | `—` |
| `provider` / `provider` | `CharField` | `NOT NULL; blank allowed; length=30; default="<not set>"` | `—` |
| `provider_post_id` / `provider_post_id` | `CharField` | `NOT NULL; blank allowed; length=120; default="<not set>"` | `—` |
| `published_at` / `published_at` | `DateTimeField` | `NULL; blank allowed; default="<not set>"` | `—` |
| `created_by` / `created_by` | `UUIDField` | `NOT NULL; length=32; default="<not set>"` | `—` |
| `updated_by` / `updated_by` | `UUIDField` | `NOT NULL; length=32; default="<not set>"` | `—` |
| `created_at` / `created_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now_add; default="<not set>"` | `—` |
| `updated_at` / `updated_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now; default="<not set>"` | `—` |

Choices (stored value → display label):

- `status`: `[["draft","Draft"],["review_required","Review required"],["approved","Approved"],["scheduled","Scheduled"],["processing","Processing"],["published","Published"],["partially_published","Partially published"],["failed","Failed"],["cancelled","Cancelled"],["status_unknown","Status unknown"]]`

Indexes: `[]`.

Constraints: `[]`.

Unique together: `[]`. Ordering: `["-updated_at"]`.

## marketing.PostResult

Table: `marketing_post_result`. Source: [backend/apps/marketing/models.py](../../../../backend/apps/marketing/models.py).

| Field / column | Django type | Constraints / defaults | Relationship |
|---|---|---|---|
| `id` / `id` | `UUIDField` | `PK; unique; NOT NULL; length=32; default="uuid.uuid4 (callable; not evaluated)"` | `—` |
| `post` / `post_id` | `ForeignKey` | `indexed; NOT NULL; default="<not set>"` | `marketing.Post; CASCADE; reverse=results` |
| `network` / `network` | `CharField` | `NOT NULL; length=30; default="<not set>"` | `—` |
| `status` / `status` | `CharField` | `NOT NULL; length=20; default="<not set>"` | `—` |
| `provider_post_id` / `provider_post_id` | `CharField` | `NOT NULL; blank allowed; length=200; default="<not set>"` | `—` |
| `post_url` / `post_url` | `CharField` | `NOT NULL; blank allowed; length=1000; default="<not set>"` | `—` |
| `error_code` / `error_code` | `CharField` | `NOT NULL; blank allowed; length=60; default="<not set>"` | `—` |
| `error_message` / `error_message` | `CharField` | `NOT NULL; blank allowed; length=500; default="<not set>"` | `—` |
| `created_at` / `created_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now_add; default="<not set>"` | `—` |
| `updated_at` / `updated_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now; default="<not set>"` | `—` |

Indexes: `[]`.

Constraints: `[["django.db.models.UniqueConstraint",[],{"name":"marketing_post_result_once","fields":["post","network"]}]]`.

Unique together: `[]`. Ordering: `[]`.

## marketing.SocialAccount

Table: `marketing_social_account`. Source: [backend/apps/marketing/models.py](../../../../backend/apps/marketing/models.py).

| Field / column | Django type | Constraints / defaults | Relationship |
|---|---|---|---|
| `id` / `id` | `UUIDField` | `PK; unique; NOT NULL; length=32; default="uuid.uuid4 (callable; not evaluated)"` | `—` |
| `profile` / `profile_id` | `ForeignKey` | `indexed; NOT NULL; default="<not set>"` | `marketing.SocialProfile; CASCADE; reverse=accounts` |
| `network` / `network` | `CharField` | `NOT NULL; length=30; default="<not set>"` | `—` |
| `display_name` / `display_name` | `CharField` | `NOT NULL; blank allowed; length=200; default="<not set>"` | `—` |
| `profile_url` / `profile_url` | `CharField` | `NOT NULL; blank allowed; length=500; default="<not set>"` | `—` |
| `image_url` / `image_url` | `CharField` | `NOT NULL; blank allowed; length=1000; default="<not set>"` | `—` |
| `linked_account_id` / `linked_account_id` | `CharField` | `NOT NULL; blank allowed; length=120; default="<not set>"` | `—` |
| `state` / `state` | `CharField` | `NOT NULL; length=20; default="connected"` | `—` |
| `verified_at` / `verified_at` | `DateTimeField` | `NULL; blank allowed; default="<not set>"` | `—` |
| `created_at` / `created_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now_add; default="<not set>"` | `—` |
| `updated_at` / `updated_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now; default="<not set>"` | `—` |

Choices (stored value → display label):

- `state`: `[["connected","Connected"],["reconnect_required","Reconnect required"],["disconnected","Disconnected"],["restricted","Restricted"]]`

Indexes: `[]`.

Constraints: `[["django.db.models.UniqueConstraint",[],{"name":"marketing_social_account_once","fields":["profile","network"]}]]`.

Unique together: `[]`. Ordering: `[]`.

## marketing.SocialProfile

Table: `marketing_social_profile`. Source: [backend/apps/marketing/models.py](../../../../backend/apps/marketing/models.py).

| Field / column | Django type | Constraints / defaults | Relationship |
|---|---|---|---|
| `id` / `id` | `UUIDField` | `PK; unique; NOT NULL; length=32; default="uuid.uuid4 (callable; not evaluated)"` | `—` |
| `company_scope_reference` / `company_scope_reference` | `UUIDField` | `indexed; NOT NULL; length=32; default="<not set>"` | `—` |
| `buyer_entity_reference` / `buyer_entity_reference` | `UUIDField` | `unique; NOT NULL; length=32; default="<not set>"` | `—` |
| `provider` / `provider` | `CharField` | `NOT NULL; length=30; default="ayrshare"` | `—` |
| `provider_ref` / `provider_ref` | `CharField` | `NOT NULL; blank allowed; length=120; default="<not set>"` | `—` |
| `encrypted_profile_key` / `encrypted_profile_key` | `TextField` | `NOT NULL; blank allowed; default="<not set>"` | `—` |
| `is_disabled` / `is_disabled` | `BooleanField` | `NOT NULL; default=false` | `—` |
| `created_by` / `created_by` | `UUIDField` | `NULL; blank allowed; length=32; default="<not set>"` | `—` |
| `created_at` / `created_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now_add; default="<not set>"` | `—` |
| `updated_at` / `updated_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now; default="<not set>"` | `—` |

Indexes: `[]`.

Constraints: `[]`.

Unique together: `[]`. Ordering: `[]`.

## marketing.StudioAsset

Table: `marketing_studio_asset`. Source: [backend/apps/marketing/models.py](../../../../backend/apps/marketing/models.py).

| Field / column | Django type | Constraints / defaults | Relationship |
|---|---|---|---|
| `id` / `id` | `UUIDField` | `PK; unique; NOT NULL; length=32; default="uuid.uuid4 (callable; not evaluated)"` | `—` |
| `company_scope_reference` / `company_scope_reference` | `UUIDField` | `indexed; NOT NULL; length=32; default="<not set>"` | `—` |
| `buyer_entity_reference` / `buyer_entity_reference` | `UUIDField` | `indexed; NOT NULL; length=32; default="<not set>"` | `—` |
| `kind` / `kind` | `CharField` | `NOT NULL; length=12; default="creative"` | `—` |
| `name` / `name` | `CharField` | `NOT NULL; blank allowed; length=160; default="<not set>"` | `—` |
| `media_asset` / `media_asset` | `UUIDField` | `NOT NULL; length=32; default="<not set>"` | `—` |
| `poster_asset` / `poster_asset` | `UUIDField` | `NULL; blank allowed; length=32; default="<not set>"` | `—` |
| `duration_ms` / `duration_ms` | `PositiveIntegerField` | `NOT NULL; default=0` | `—` |
| `width` / `width` | `PositiveIntegerField` | `NOT NULL; default=0` | `—` |
| `height` / `height` | `PositiveIntegerField` | `NOT NULL; default=0` | `—` |
| `design` / `design` | `JSONField` | `NULL; blank allowed; default="<not set>"` | `—` |
| `product_ids` / `product_ids` | `JSONField` | `NOT NULL; blank allowed; default="builtins.list (callable; not evaluated)"` | `—` |
| `created_by` / `created_by` | `UUIDField` | `NOT NULL; length=32; default="<not set>"` | `—` |
| `updated_by` / `updated_by` | `UUIDField` | `NOT NULL; length=32; default="<not set>"` | `—` |
| `created_at` / `created_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now_add; default="<not set>"` | `—` |
| `updated_at` / `updated_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now; default="<not set>"` | `—` |

Choices (stored value → display label):

- `kind`: `[["creative","Creative"],["upload","Upload"],["logo","Logo"],["video","Video"]]`

Indexes: `[]`.

Constraints: `[]`.

Unique together: `[]`. Ordering: `["-updated_at"]`.

## marketing.StudioEntitlement

Table: `marketing_studio_entitlement`. Source: [backend/apps/marketing/models.py](../../../../backend/apps/marketing/models.py).

| Field / column | Django type | Constraints / defaults | Relationship |
|---|---|---|---|
| `id` / `id` | `UUIDField` | `PK; unique; NOT NULL; length=32; default="uuid.uuid4 (callable; not evaluated)"` | `—` |
| `company_reference` / `company_reference` | `UUIDField` | `unique; NOT NULL; length=32; default="<not set>"` | `—` |
| `is_enabled` / `is_enabled` | `BooleanField` | `NOT NULL; default=false` | `—` |
| `changed_by` / `changed_by` | `UUIDField` | `NULL; blank allowed; length=32; default="<not set>"` | `—` |
| `changed_at` / `changed_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now; default="<not set>"` | `—` |
| `created_at` / `created_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now_add; default="<not set>"` | `—` |

Indexes: `[]`.

Constraints: `[]`.

Unique together: `[]`. Ordering: `[]`.

## marketing.StudioSettings

Table: `marketing_studio_settings`. Source: [backend/apps/marketing/models.py](../../../../backend/apps/marketing/models.py).

| Field / column | Django type | Constraints / defaults | Relationship |
|---|---|---|---|
| `id` / `id` | `PositiveSmallIntegerField` | `PK; unique; NOT NULL; default=1` | `—` |
| `is_enabled` / `is_enabled` | `BooleanField` | `NOT NULL; default=false` | `—` |
| `llm_provider` / `llm_provider` | `CharField` | `NOT NULL; blank allowed; length=20; default="<not set>"` | `—` |
| `llm_model` / `llm_model` | `CharField` | `NOT NULL; blank allowed; length=80; default="<not set>"` | `—` |
| `encrypted_llm_api_key` / `encrypted_llm_api_key` | `TextField` | `NOT NULL; blank allowed; default="<not set>"` | `—` |
| `llm_key_hint` / `llm_key_hint` | `CharField` | `NOT NULL; blank allowed; length=8; default="<not set>"` | `—` |
| `encrypted_ayrshare_api_key` / `encrypted_ayrshare_api_key` | `TextField` | `NOT NULL; blank allowed; default="<not set>"` | `—` |
| `ayrshare_key_hint` / `ayrshare_key_hint` | `CharField` | `NOT NULL; blank allowed; length=8; default="<not set>"` | `—` |
| `updated_by` / `updated_by` | `UUIDField` | `NULL; blank allowed; length=32; default="<not set>"` | `—` |
| `updated_at` / `updated_at` | `DateTimeField` | `NOT NULL; blank allowed; auto_now; default="<not set>"` | `—` |

Indexes: `[]`.

Constraints: `[]`.

Unique together: `[]`. Ordering: `[]`.

## Migrations

- [backend/apps/marketing/migrations/0001_initial.py](../../../../backend/apps/marketing/migrations/0001_initial.py)
- [backend/apps/marketing/migrations/0002_capabilities.py](../../../../backend/apps/marketing/migrations/0002_capabilities.py)
- [backend/apps/marketing/migrations/0003_studio_video.py](../../../../backend/apps/marketing/migrations/0003_studio_video.py)
