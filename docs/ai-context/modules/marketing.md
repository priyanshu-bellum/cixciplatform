# Marketing Studio

Purpose: a buyer company turns products it has added into social posts: an image made in
an editor, a caption (written by hand, from product facts, or drafted by a language model),
approval by a person, then publishing through a provider (Ayrshare). Feature MKT-001,
built in TASK-111 from the client brief "Ayrshare Integration Review" v1.1 and the user's
request of 2026-12-30. It is a separate module: nothing outside it reads its tables.
Status: partial. Built and tested: switches, products, image editor, brand profile,
captions, approval, scheduling, dispatch, admin keys. Not verified against a real Ayrshare
account or a real language model key; no webhooks, analytics or video (see ISSUE-027..029).

## Entry points, workflow and files

Backend [apps/marketing](../../../backend/apps/marketing/models.py):
[access.py](../../../backend/apps/marketing/access.py) (the three gates and audit helper),
[facts.py](../../../backend/apps/marketing/facts.py) (what a post may say about a product),
[captions.py](../../../backend/apps/marketing/captions.py) (model call, templates, fact check),
[publishing.py](../../../backend/apps/marketing/publishing.py) (approval digest, checks, dispatch),
[ayrshare.py](../../../backend/apps/marketing/ayrshare.py) (provider adapter),
[http.py](../../../backend/apps/marketing/http.py) (pinned HTTPS JSON calls),
[secrets.py](../../../backend/apps/marketing/secrets.py) (encrypted keys),
[tasks.py](../../../backend/apps/marketing/tasks.py) (Celery: `marketing.publish_post`,
`marketing.publish_due` every minute) and [api.py](../../../backend/apps/marketing/api.py).

Frontend [pages/studio](../../../frontend/src/pages/studio/StudioApp.tsx): its own
full-screen place at `/studio/*`, outside AppLayout, with its own stylesheet
([studio.css](../../../frontend/src/pages/studio/studio.css)), splash, top bar and bottom
dock. Views: Create (products and looks), Editor (canvas image editor,
[engine.ts](../../../frontend/src/pages/studio/editor/engine.ts),
[looks.ts](../../../frontend/src/pages/studio/editor/looks.ts)), Compose, Posts, Images,
Brand, Accounts. Buyers enter from the highlighted sidebar entry, shown only while the
studio is open for their company. CIXCI admins manage it in Settings, tab Marketing Studio
([MarketingStudioPanel](../../../frontend/src/pages/settings/MarketingStudioPanel.tsx)).
A sample-data preview without a backend: `npm run dev`, then `/tests/studio-preview.html`
([harness](../../../frontend/tests/studio-preview-harness.tsx)).

Flow: pick added products, choose a look and size, edit the image (layers: product image,
text, shapes, uploads; move, resize, turn, shadow, light, remove a plain background),
save (JPEG plus the editable document), write the caption, choose accounts, approve,
publish now or schedule. The worker claims a due post, checks everything again and sends
it; results are kept per network.

## API, entities and dependencies

[API](../reference/api/marketing.md): `/api/v1/marketing/` status, admin, products, media,
assets, brand, captions, posts (+ approve, schedule, unschedule, cancel, resolve, retry,
duplicate), connections (+ link, refresh, disconnect).
[Schema](../reference/schema/marketing.md): StudioSettings (one row: platform switch,
caption model, encrypted provider keys), StudioEntitlement (per buyer company),
BrandProfile, StudioAsset, Post, PostResult, SocialProfile, SocialAccount, GenerationRecord.
Images are media.MediaAsset rows with owner_module "marketing" (asset_type other), served
by the public image proxy; product masters are never changed.

Reads from other modules (never writes): catalog Product and BuyerProductExportDate
(products the entity added), media assets and readiness formats, devices names, tenant
companies/entities/capabilities. Uses audit records, in-app notifications, the integration
key ring and pinned HTTPS transport. Settings: MARKETING_LLM_PROVIDER / _API_KEY / _MODEL /
_BASE_URL and AYRSHARE_API_KEY are fallbacks; values saved by an admin win.

## Rules, security, tests and precautions

BR-MKT-001..006, BR-TEN-003, BR-PRC-008, BR-EXP-002. Tests:
[test_marketing_studio.py](../../../backend/tests/test_marketing_studio.py) (16).

- Every buyer call goes through `access.studio_entity` (buyer company, platform switch,
  company entitlement, capability). A capability alone is not the switch.
- A language model receives only public product facts and the brand profile. Never add
  vendor names, wholesale prices, commissions, stock or customer data to `captions.build_brief`.
- Provider keys and profile keys are stored encrypted and never returned by the API, logged
  or audited. Changing the Ayrshare account orphans existing buyer profiles.
- Approval binds caption, link, images, accounts and products (`publishing.digest`). Any
  change to them must go through `_changed`, which clears approval and the schedule.
- A lost provider answer is Status unknown and is never resent by itself.
- Do not delete an Ayrshare profile to disconnect a buyer: that deletes its posts.
- Local copy: Celery is not running, so a scheduled post stays Scheduled there.
- The studio must keep working with no model key and no Ayrshare key (templates, download).
