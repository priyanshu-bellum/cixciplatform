"""Marketing Studio (TASK-111, BR-MKT-001..006): access switches, facts, captions, approval, publishing."""
import io
import uuid
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditRecord
from apps.catalog.models import BuyerProductExportDate, Product
from apps.marketing import captions, publishing
from apps.marketing.http import ProviderError
from apps.marketing.models import Post, SocialAccount, SocialProfile, StudioEntitlement, StudioSettings
from apps.tenant.models import Company, CompanyEntity, CompanyStatus, CompanyType, User
from tests.assortment import give_ready_image

pytestmark = pytest.mark.django_db
API = "/api/v1/marketing/"
CAPS = ["marketing.studio.view", "marketing.studio.create", "marketing.studio.approve",
        "marketing.studio.publish", "marketing.studio.connect", "marketing.studio.brand"]


def jpeg(size=(1080, 1080)):
    from PIL import Image
    data = io.BytesIO()
    Image.new("RGB", size, (20, 30, 60)).save(data, "JPEG")
    data.seek(0)
    data.name = "creative.jpg"
    return data


def product(vendor_company, name, sku, **extra):
    row = Product.objects.create(
        name=name, sku=sku, brand="ZIZO", product_category="Cases", status="draft", selling_status="for_sale",
        vendor_company_reference=vendor_company.id, company_scope_reference=vendor_company.id,
        launch_date=timezone.now().date(), msrp=Decimal("29.99"), vendor_wholesale_price_amount=Decimal("11.11"), **extra)
    Product.objects.filter(pk=row.pk).update(status="active", compatibility_status="complete")
    row.refresh_from_db()
    return row


def add_for(user, row, device_id=None):
    BuyerProductExportDate.objects.create(
        buyer_reference=user.id, company_scope_reference=user.entity.company_id, buyer_entity_reference=user.entity_id,
        product=row, device_reference=device_id, exported_at=timezone.now())


@pytest.fixture
def studio(buyer_user, buyer_client, admin_client, cap_factory, vendor_company, settings, tmp_path):
    """An open studio for the buyer with one added product and its image."""
    from cryptography.fernet import Fernet
    settings.MEDIA_ROOT = str(tmp_path)
    settings.MEDIA_BASE_URL = "https://test.cixci.example"
    settings.VENDOR_CATALOG_ENCRYPTION_KEYS = [Fernet.generate_key().decode()]
    settings.MARKETING_LLM_API_KEY = ""
    for code in CAPS:
        buyer_user.capabilities.add(cap_factory(code))
    assert admin_client.post(API + "admin/", {"enabled": True}, format="json").status_code == 200
    assert admin_client.post(API + "admin/", {"enabled": True, "company_id": str(buyer_user.entity.company_id)}, format="json").status_code == 200
    item = product(vendor_company, "Bolt Case", "ZZ-BOLT-1", short_description="Slim, tough case.")
    give_ready_image(item)
    add_for(buyer_user, item)
    return SimpleNamespace(user=buyer_user, client=buyer_client, product=item, entity=buyer_user.entity)


def other_buyer_client(name="Other Buyer"):
    company = Company.objects.create(name=name, company_type=CompanyType.BUYER, status=CompanyStatus.ACTIVE, slug=name.lower().replace(" ", "-"))
    entity = CompanyEntity.objects.filter(company=company).first()
    user = User.objects.create_user(email=f"{uuid.uuid4().hex[:8]}@other.test", entity=entity, password="x-Password-1")
    client = APIClient()
    client.force_authenticate(user)
    return company, user, client


class FakeProvider:
    NAME, NETWORKS = "fake", ("facebook", "instagram", "linkedin")

    def __init__(self):
        self.sent, self.answer = [], None

    def configured(self):
        return True

    def needs_relink(self, code):
        return str(code) == "161"

    def publish(self, profile_key, **request):
        self.sent.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        failed = self.answer or {}
        return {"provider_post_id": "ayr-1", "results": [{
            "network": network, "status": "failed" if network in failed else "published",
            "provider_post_id": "" if network in failed else f"{network}-1",
            "post_url": "" if network in failed else f"https://social.example/{network}/1",
            "error_code": failed.get(network, ""), "error_message": "Refused" if network in failed else "",
        } for network in request["networks"]]}


@pytest.fixture
def provider(studio, monkeypatch):
    fake = FakeProvider()
    monkeypatch.setattr(publishing, "provider", fake)
    profile = SocialProfile.objects.create(company_scope_reference=studio.entity.company_id, buyer_entity_reference=studio.entity.id,
                                           provider="fake", encrypted_profile_key=publishing.seal("profile-key"))
    for network in ("facebook", "instagram"):
        SocialAccount.objects.create(profile=profile, network=network, display_name=network, linked_account_id=network + "-id")
    return fake


def approved_post(studio, networks=("facebook", "instagram"), **extra):
    asset = studio.client.post(API + "assets/", {"file": jpeg(), "name": "Bolt", "product_ids": f'["{studio.product.id}"]'}, format="multipart")
    assert asset.status_code == 201, asset.data
    created = studio.client.post(API + "posts/", {
        "product_ids": [str(studio.product.id)], "asset_ids": [asset.data["id"]], "caption": "Bolt Case is here.",
        "networks": list(networks), **extra}, format="json")
    assert created.status_code == 201, created.data
    approved = studio.client.post(f"{API}posts/{created.data['id']}/approve/")
    assert approved.status_code == 200, approved.data
    return approved.data


def test_studio_is_closed_until_cixci_switches_it_on(buyer_user, buyer_client, admin_client, vendor_client, cap_factory):
    for code in CAPS:
        buyer_user.capabilities.add(cap_factory(code))
    status = buyer_client.get(API + "status/").data
    assert status["available"] is False and "switched off" in status["reason"]
    assert buyer_client.get(API + "posts/").status_code == 403
    # Only a CIXCI admin changes the switches.
    assert buyer_client.post(API + "admin/", {"enabled": True}, format="json").status_code == 403
    assert buyer_client.get(API + "admin/").status_code == 403

    assert admin_client.post(API + "admin/", {"enabled": True}, format="json").status_code == 200
    assert buyer_client.get(API + "status/").data["available"] is False   # platform on, company not yet
    listing = admin_client.post(API + "admin/", {"enabled": True, "company_id": str(buyer_user.entity.company_id)}, format="json")
    assert [row["enabled"] for row in listing.data["buyers"] if row["company_id"] == str(buyer_user.entity.company_id)] == [True]
    assert buyer_client.get(API + "status/").data["available"] is True
    assert buyer_client.get(API + "posts/").status_code == 200
    assert AuditRecord.objects.filter(event_code="marketing.entitlement.enabled", company_scope_reference=buyer_user.entity.company_id).exists()

    # Another buyer company stays closed; vendors and admins have no studio.
    _, _, stranger = other_buyer_client()
    assert stranger.get(API + "posts/").status_code == 403
    assert vendor_client.get(API + "posts/").status_code == 403
    assert admin_client.get(API + "posts/").status_code == 403

    # Switching the company off closes it again and keeps its records.
    admin_client.post(API + "admin/", {"enabled": False, "company_id": str(buyer_user.entity.company_id)}, format="json")
    assert buyer_client.get(API + "posts/").status_code == 403
    assert StudioEntitlement.objects.filter(company_reference=buyer_user.entity.company_id, is_enabled=False).exists()
    assert StudioSettings.objects.get(pk=1).is_enabled is True


def test_approving_needs_its_own_capability(studio, cap_factory):
    viewer = User.objects.create_user(email="viewer@buyer.test", entity=studio.entity, password="x-Password-1")
    viewer.capabilities.add(cap_factory("marketing.studio.view"))
    client = APIClient()
    client.force_authenticate(viewer)
    assert client.get(API + "products/").status_code == 200
    made = client.post(API + "posts/", {"caption": "x"}, format="json")      # view and create are company defaults
    assert made.status_code == 201
    assert client.post(f"{API}posts/{made.data['id']}/approve/").status_code == 403
    assert client.put(API + "brand/", {"ai_assist": True}, format="json").status_code == 403
    can = client.get(API + "status/").data["can"]
    assert can["create"] is True and can["approve"] is False and can["publish"] is False


def test_only_added_active_products_with_public_facts(studio, vendor_company):
    not_added = product(vendor_company, "Hidden Case", "ZZ-HID-1")
    inactive = product(vendor_company, "Old Case", "ZZ-OLD-1")
    add_for(studio.user, inactive)
    Product.objects.filter(pk=inactive.pk).update(status="inactive")
    rows = studio.client.get(API + "products/").data["results"]
    assert [row["sku"] for row in rows] == ["ZZ-BOLT-1"]
    row = rows[0]
    assert row["msrp"] == "29.99" and len(row["images"]) == 1
    text = str(row)
    assert "11.11" not in text and "vendor" not in text.casefold() and "wholesale" not in text.casefold()
    # A post cannot name a product the buyer has not added.
    refused = studio.client.post(API + "posts/", {"product_ids": [str(not_added.id)]}, format="json")
    assert refused.status_code == 400


def test_template_captions_use_facts_only(studio):
    response = studio.client.post(API + "captions/", {"product_ids": [str(studio.product.id)], "goal": "product_awareness",
                                                     "show_price": True}, format="json")
    assert response.status_code == 200, response.data
    assert response.data["source"] == "template" and len(response.data["variants"]) == 3
    assert all("Bolt Case" in variant["caption"] for variant in response.data["variants"])
    assert "$29.99" in response.data["variants"][0]["caption"]
    hidden = studio.client.post(API + "captions/", {"product_ids": [str(studio.product.id)]}, format="json")
    assert all("$" not in variant["caption"] for variant in hidden.data["variants"])
    # An offer goal needs the buyer's own words; nothing is invented.
    assert studio.client.post(API + "captions/", {"product_ids": [str(studio.product.id)], "goal": "buyer_offer"}, format="json").status_code == 400


def test_ai_captions_get_public_facts_and_are_fact_checked(studio, settings, monkeypatch):
    settings.MARKETING_LLM_API_KEY = "test-key"
    seen = {}

    def fake_ask(cfg, brief):
        seen["cfg"], seen["brief"] = cfg, brief
        return ('{"variants": [{"caption": "Bolt Case, now $19.99!", "hashtags": ["deal"]},'
                ' {"caption": "Bolt Case keeps your phone safe. $29.99", "hashtags": ["#Bolt Case", "bolt case"]},'
                ' {"caption": "Bolt Case: 20% off today", "hashtags": []}]}', 120, 60)

    monkeypatch.setattr(captions, "_ask", fake_ask)
    body = {"product_ids": [str(studio.product.id)], "show_price": True}
    # Without the buyer's opt-in the model is not called.
    assert studio.client.post(API + "captions/", body, format="json").data["source"] == "template"
    assert not seen
    assert studio.client.put(API + "brand/", {"ai_assist": True, "avoid_words": ["cheap"]}, format="json").status_code == 200
    data = studio.client.post(API + "captions/", body, format="json").data
    assert data["source"] == "ai" and seen["cfg"]["provider"] == "groq"
    brief = str(seen["brief"])
    assert "11.11" not in brief and "Vendor Inc" not in brief and "$29.99" in brief
    found = [variant["caption"] for variant in data["variants"]]
    assert "Bolt Case, now $19.99!" not in found                     # wrong price: dropped
    assert data["variants"][0]["hashtags"] == ["BoltCase"]
    assert any("20% off" in warning for variant in data["variants"] for warning in variant["warnings"])

    # A failing model falls back to fact-based drafts.
    def broken(cfg, brief):
        raise ProviderError("RATE_LIMITED", status=429)
    monkeypatch.setattr(captions, "_ask", broken)
    data = studio.client.post(API + "captions/", body, format="json").data
    assert data["source"] == "template" and data["notice"]


def test_deleting_an_image_takes_it_out_of_drafts_but_not_out_of_approved_posts(studio):
    from apps.marketing.models import Post, StudioAsset
    image = studio.client.post(API + "assets/", {"file": jpeg(), "name": "Bolt square"}, format="multipart").data
    other = studio.client.post(API + "assets/", {"file": jpeg(), "name": "Bolt wide"}, format="multipart").data
    draft = studio.client.post(API + "posts/", {"product_ids": [str(studio.product.id)], "asset_ids": [image["id"], other["id"]]}, format="json").data
    approved = studio.client.post(API + "posts/", {"product_ids": [str(studio.product.id)], "asset_ids": [image["id"]]}, format="json").data
    Post.objects.filter(pk=approved["id"]).update(status="approved")
    use = studio.client.get(f"{API}assets/{image['id']}/").data["used_in"]
    assert use == {"drafts": 1, "held": [{"id": approved["id"], "status": "approved"}]}
    # An approved post keeps its picture, and the message says which kind of post holds it.
    refused = studio.client.delete(f"{API}assets/{image['id']}/")
    assert refused.status_code == 400 and "approved" in str(refused.data)
    assert Post.objects.get(pk=draft["id"]).asset_ids == [image["id"], other["id"]]      # nothing was changed
    # Once only drafts use it, it is deleted and the drafts let go of it.
    assert studio.client.post(f"{API}posts/{approved['id']}/cancel/", {}, format="json").status_code == 200
    removed = studio.client.delete(f"{API}assets/{image['id']}/")
    assert removed.status_code == 200 and removed.data == {"removed_from_drafts": 1}
    assert not StudioAsset.objects.filter(pk=image["id"]).exists()
    assert [str(value) for value in Post.objects.get(pk=draft["id"]).asset_ids] == [other["id"]]
    assert studio.client.delete(f"{API}assets/{other['id']}/").data == {"removed_from_drafts": 1}


def test_drafts_and_cancelled_posts_can_be_deleted_others_cannot(studio):
    from apps.marketing.models import Post
    draft = studio.client.post(API + "posts/", {"product_ids": [str(studio.product.id)], "caption": "Bolt Case is here."}, format="json")
    assert draft.status_code == 201, draft.data
    # Captions drafted for a post do not keep it from being deleted.
    assert studio.client.post(API + "captions/", {"product_ids": [str(studio.product.id)], "post_id": draft.data["id"]}, format="json").status_code == 200
    assert studio.client.delete(f"{API}posts/{draft.data['id']}/").status_code == 204
    assert not Post.objects.filter(pk=draft.data["id"]).exists()
    assert draft.data["id"] not in [row["id"] for row in studio.client.get(API + "posts/").data["results"]]

    kept = studio.client.post(API + "posts/", {"product_ids": [str(studio.product.id)], "caption": "Bolt Case."}, format="json").data
    Post.objects.filter(pk=kept["id"]).update(status="approved")
    assert studio.client.delete(f"{API}posts/{kept['id']}/").status_code == 400
    assert studio.client.post(f"{API}posts/{kept['id']}/cancel/", {}, format="json").status_code == 200
    assert studio.client.delete(f"{API}posts/{kept['id']}/").status_code == 204


def test_one_click_caption_changes_need_ai_and_stay_fact_checked(studio, settings, monkeypatch):
    settings.MARKETING_LLM_API_KEY = "test-key"
    seen = {}

    def fake_ask(cfg, brief):
        seen["brief"] = brief
        return ('{"variants": [{"caption": "Bolt Case. Slim. Tough.", "hashtags": []},'
                ' {"caption": "Bolt Case, only $9.99", "hashtags": []}]}', 80, 20)

    monkeypatch.setattr(captions, "_ask", fake_ask)
    body = {"product_ids": [str(studio.product.id)], "rewrite": "shorter", "current_caption": "The Bolt Case is slim and it is also tough."}
    # Without the buyer's AI opt-in a change is refused: templates cannot change a text.
    refused = studio.client.post(API + "captions/", body, format="json")
    assert refused.status_code == 400 and not seen
    assert studio.client.put(API + "brand/", {"ai_assist": True}, format="json").status_code == 200
    assert studio.client.post(API + "captions/", {**body, "rewrite": "rhyme"}, format="json").status_code == 400
    assert studio.client.post(API + "captions/", {**body, "current_caption": " "}, format="json").status_code == 400
    data = studio.client.post(API + "captions/", body, format="json").data
    assert data["source"] == "ai"
    assert seen["brief"]["current_caption"] == body["current_caption"] and seen["brief"]["change"] == captions.REWRITES["shorter"]
    # The same checks as a new draft: a price that is not the MSRP is dropped.
    assert [variant["caption"] for variant in data["variants"]] == ["Bolt Case. Slim. Tough."]

    # No fallback text for a change: a failing model gives no variants and says so.
    def broken(cfg, brief):
        raise ProviderError("RATE_LIMITED", status=429)
    monkeypatch.setattr(captions, "_ask", broken)
    failed = studio.client.post(API + "captions/", body, format="json").data
    assert failed["variants"] == [] and failed["notice"] == "AI drafting is busy right now."


def test_images_are_private_to_the_entity_and_masters_untouched(studio):
    master = studio.client.get(API + "products/").data["results"][0]["images"][0]["asset_id"]
    made = studio.client.post(API + "assets/", {"file": jpeg(), "name": "Bolt square", "design": '{"layers": []}'}, format="multipart")
    assert made.status_code == 201 and made.data["width"] == 1080 and made.data["media_asset"] != master
    assert studio.client.get(f"{API}media/{made.data['media_asset']}/").status_code == 200
    assert studio.client.get(f"{API}assets/{made.data['id']}/").data["design"] == {"layers": []}
    # Not an image, and another company's buyer.
    bad = io.BytesIO(b"not an image at all" * 20)
    bad.name = "x.jpg"
    assert studio.client.post(API + "assets/", {"file": bad}, format="multipart").status_code == 400
    company, _, stranger = other_buyer_client()
    StudioEntitlement.objects.create(company_reference=company.id, is_enabled=True)
    assert stranger.get(API + "assets/").data["results"] == []
    assert stranger.get(f"{API}assets/{made.data['id']}/").status_code == 404
    assert stranger.get(f"{API}media/{made.data['media_asset']}/").status_code == 404
    assert stranger.get(f"{API}media/{master}/").status_code == 404   # product not added by that buyer


def test_any_change_after_approval_needs_approval_again(studio, provider):
    post = approved_post(studio)
    assert post["status"] == "approved" and post["approved"] is True
    url = f"{API}posts/{post['id']}/"
    # A change that the public would not see keeps the approval.
    assert studio.client.patch(url, {"goal": "accessory_launch"}, format="json").data["approved"] is True
    edited = studio.client.patch(url, {"caption": "Bolt Case is here. Now in blue."}, format="json").data
    assert edited["status"] == "draft" and edited["approved"] is False and edited["version"] == post["version"] + 1
    assert studio.client.post(url + "schedule/", {"now": True}, format="json").status_code == 400
    assert provider.sent == []


def test_publish_now_sends_exactly_what_was_approved(studio, provider, django_capture_on_commit_callbacks):
    post = approved_post(studio, link="https://store.example/p/ZZ-BOLT-1")
    with django_capture_on_commit_callbacks(execute=True):
        response = studio.client.post(f"{API}posts/{post['id']}/schedule/", {"now": True}, format="json")
    assert response.status_code == 200, response.data
    row = studio.client.get(f"{API}posts/{post['id']}/").data
    assert row["status"] == "published"
    assert {result["network"]: result["status"] for result in row["results"]} == {"facebook": "published", "instagram": "published"}
    sent = provider.sent[0]
    assert sent["caption"] == "Bolt Case is here.\n\nhttps://store.example/p/ZZ-BOLT-1"
    assert sent["networks"] == ["facebook", "instagram"] and sent["media_urls"][0].startswith("https://test.cixci.example/api/img/")
    assert sent["linked_account_ids"] == {"facebook": "facebook-id", "instagram": "instagram-id"}
    # A second worker or a repeat finds nothing to send.
    publishing.dispatch(post["id"])
    assert len(provider.sent) == 1
    assert studio.client.patch(f"{API}posts/{post['id']}/", {"caption": "x"}, format="json").status_code == 400
    assert AuditRecord.objects.filter(event_code="marketing.post.dispatched").count() == 1


def test_one_network_failing_keeps_the_other_and_retries_only_it(studio, provider):
    post = approved_post(studio)
    provider.answer = {"instagram": "161"}
    assert studio.client.post(f"{API}posts/{post['id']}/schedule/", {"now": True}, format="json").status_code == 200
    publishing.dispatch(post["id"])
    row = studio.client.get(f"{API}posts/{post['id']}/").data
    assert row["status"] == "partially_published"
    assert {result["network"]: result["status"] for result in row["results"]} == {"facebook": "published", "instagram": "failed"}
    account = SocialAccount.objects.get(network="instagram")
    assert account.state == "reconnect_required"
    # Not sent again while the account needs reconnecting.
    assert studio.client.post(f"{API}posts/{post['id']}/retry/").status_code == 400
    account.state = "connected"
    account.save()
    provider.answer = None
    assert studio.client.post(f"{API}posts/{post['id']}/retry/").status_code == 200
    publishing.dispatch(post["id"])
    assert provider.sent[1]["networks"] == ["instagram"]
    assert provider.sent[1]["idempotency_key"] != provider.sent[0]["idempotency_key"]
    assert Post.objects.get(pk=post["id"]).status == "published"


def test_lost_answer_is_status_unknown_and_never_resent(studio, provider):
    post = approved_post(studio)
    provider.answer = ProviderError("NETWORK_UNAVAILABLE", uncertain=True)
    studio.client.post(f"{API}posts/{post['id']}/schedule/", {"now": True}, format="json")
    publishing.dispatch(post["id"])
    assert Post.objects.get(pk=post["id"]).status == "status_unknown"
    publishing.dispatch(post["id"])
    publishing.publish_due()
    assert len(provider.sent) == 1
    assert studio.client.post(f"{API}posts/{post['id']}/resolve/", {"published": True}, format="json").data["status"] == "published"


def test_busy_provider_is_tried_again_later(studio, provider):
    post = approved_post(studio)
    provider.answer = ProviderError("RATE_LIMITED", status=429, retry_after=120)
    studio.client.post(f"{API}posts/{post['id']}/schedule/", {"now": True}, format="json")
    publishing.dispatch(post["id"])
    row = Post.objects.get(pk=post["id"])
    assert row.status == "scheduled" and row.lease_expires_at > timezone.now() + timedelta(seconds=100)
    publishing.dispatch(post["id"])            # too early
    assert len(provider.sent) == 1
    Post.objects.filter(pk=row.pk).update(lease_expires_at=timezone.now() - timedelta(seconds=1))
    provider.answer = None
    publishing.publish_due()
    assert Post.objects.get(pk=post["id"]).status == "published" and len(provider.sent) == 2


def test_scheduled_post_is_held_when_facts_or_access_change(studio, provider, admin_client):
    when = (timezone.now() + timedelta(hours=2)).isoformat()
    first = approved_post(studio, show_price=True)
    assert studio.client.post(f"{API}posts/{first['id']}/schedule/", {"scheduled_at": when}, format="json").data["status"] == "scheduled"
    publishing.publish_due()
    assert provider.sent == []                 # not due yet
    Post.objects.filter(pk=first["id"]).update(scheduled_at=timezone.now() - timedelta(minutes=1))
    Product.objects.filter(pk=studio.product.pk).update(msrp=Decimal("34.99"))
    publishing.publish_due()
    held = Post.objects.get(pk=first["id"])
    assert held.status == "review_required" and "MSRP" in held.hold_reason and provider.sent == []

    second = approved_post(studio)
    studio.client.post(f"{API}posts/{second['id']}/schedule/", {"scheduled_at": when}, format="json")
    Post.objects.filter(pk=second["id"]).update(scheduled_at=timezone.now() - timedelta(minutes=1))
    Product.objects.filter(pk=studio.product.pk).update(status="inactive")
    publishing.publish_due()
    assert "no longer" in Post.objects.get(pk=second["id"]).hold_reason
    Product.objects.filter(pk=studio.product.pk).update(status="active")

    third = approved_post(studio)
    studio.client.post(f"{API}posts/{third['id']}/schedule/", {"scheduled_at": when}, format="json")
    Post.objects.filter(pk=third["id"]).update(scheduled_at=timezone.now() - timedelta(minutes=1))
    admin_client.post(API + "admin/", {"enabled": False, "company_id": str(studio.entity.company_id)}, format="json")
    publishing.publish_due()
    assert "not switched on" in Post.objects.get(pk=third["id"]).hold_reason

    admin_client.post(API + "admin/", {"enabled": True, "company_id": str(studio.entity.company_id)}, format="json")
    late = approved_post(studio)
    studio.client.post(f"{API}posts/{late['id']}/schedule/", {"scheduled_at": when}, format="json")
    Post.objects.filter(pk=late["id"]).update(scheduled_at=timezone.now() - timedelta(hours=2))
    publishing.publish_due()
    assert "time passed" in Post.objects.get(pk=late["id"]).hold_reason
    assert provider.sent == []


def test_cancelled_and_unconnected_posts_are_not_sent(studio, provider):
    post = approved_post(studio)
    when = (timezone.now() + timedelta(hours=1)).isoformat()
    studio.client.post(f"{API}posts/{post['id']}/schedule/", {"scheduled_at": when}, format="json")
    assert studio.client.post(f"{API}posts/{post['id']}/cancel/").data["status"] == "cancelled"
    Post.objects.filter(pk=post["id"]).update(scheduled_at=timezone.now() - timedelta(minutes=1))
    publishing.publish_due()
    assert provider.sent == []
    # LinkedIn is not connected, so the post cannot be scheduled at all.
    other = approved_post(studio, networks=("linkedin",))
    refused = studio.client.post(f"{API}posts/{other['id']}/schedule/", {"now": True}, format="json")
    assert refused.status_code == 400 and "Linkedin" in str(refused.data)
    # Another company's buyer cannot see or act on the post.
    company, _, stranger = other_buyer_client()
    StudioEntitlement.objects.create(company_reference=company.id, is_enabled=True)
    assert stranger.get(f"{API}posts/{other['id']}/").status_code == 404
    assert stranger.get(API + "posts/").data["results"] == []


def test_ayrshare_answers_are_normalized():
    from apps.marketing import ayrshare
    wrapped = {"status": "success", "posts": [{"status": "success", "errors": [], "id": "abc", "postIds": [
        {"status": "success", "id": "1", "postUrl": "https://fb.example/1", "platform": "facebook"}]}]}
    result = ayrshare.normalize_post(wrapped, ["facebook"])
    assert result == {"provider_post_id": "abc", "results": [{"network": "facebook", "status": "published",
                      "provider_post_id": "1", "post_url": "https://fb.example/1", "error_code": "", "error_message": ""}]}
    mixed = {"status": "error", "id": "abc", "postIds": [{"status": "success", "id": "1", "postUrl": "https://fb.example/1", "platform": "facebook"}],
             "errors": [{"action": "post", "status": "error", "code": 161, "message": "Relink", "platform": "instagram"}]}
    states = {row["network"]: (row["status"], row["error_code"]) for row in ayrshare.normalize_post(mixed, ["facebook", "instagram"])["results"]}
    assert states == {"facebook": ("published", ""), "instagram": ("failed", "161")}
    assert ayrshare.needs_relink("161") and not ayrshare.needs_relink("137")
    general = ayrshare.normalize_post({"status": "error", "errors": [{"code": 137, "message": "Duplicate"}], "postIds": []}, ["facebook", "linkedin"])
    assert [row["status"] for row in general["results"]] == ["failed", "failed"]


def test_connections_need_the_publishing_service(studio, settings):
    settings.AYRSHARE_API_KEY = ""
    listing = studio.client.get(API + "connections/").data
    assert listing["configured"] is False and [row["state"] for row in listing["networks"]] == ["disconnected"] * 3
    refused = studio.client.post(API + "connections/link/")
    assert refused.status_code == 400 and "not set up" in str(refused.data)


def test_admin_sets_provider_keys_without_ever_reading_them_back(studio, admin_client, settings, monkeypatch):
    settings.AYRSHARE_API_KEY = ""
    assert captions.config() is None
    # Buyers cannot reach the keys.
    assert studio.client.put(API + "admin/", {"llm_api_key": "gsk_buyer_tries_this_0000"}, format="json").status_code == 403
    saved = admin_client.put(API + "admin/", {"llm_provider": "openai", "llm_model": "gpt-test",
                                              "llm_api_key": "sk-secret-llm-key-1234", "ayrshare_api_key": "AYR-SECRET-KEY-9876"}, format="json")
    assert saved.status_code == 200, saved.data
    text = str(saved.data)
    assert "sk-secret-llm-key-1234" not in text and "AYR-SECRET-KEY-9876" not in text
    assert saved.data["ai"]["has_saved_key"] and saved.data["ai"]["key_hint"] == "1234" and saved.data["ai"]["provider"] == "openai"
    assert saved.data["publishing"]["configured"] and saved.data["publishing"]["key_hint"] == "9876"
    row = StudioSettings.objects.get(pk=1)
    assert "sk-secret" not in row.encrypted_llm_api_key and "AYR-SECRET" not in row.encrypted_ayrshare_api_key
    cfg = captions.config()
    assert cfg["key"] == "sk-secret-llm-key-1234" and cfg["model"] == "gpt-test" and cfg["source"] == "settings"
    from apps.marketing import ayrshare
    assert ayrshare.api_key() == "AYR-SECRET-KEY-9876"
    audit = AuditRecord.objects.filter(event_code="marketing.settings.updated").latest("created_at")
    assert "sk-secret" not in audit.event_description and "AYR-SECRET" not in audit.event_description
    assert studio.client.get(API + "status/").data["publishing_configured"] is True

    # The test button reports the provider's answer in words.
    monkeypatch.setattr(captions, "_ask", lambda cfg, brief: ("{}", 1, 1))
    assert admin_client.patch(API + "admin/", {"target": "ai"}, format="json").data["ok"] is True

    def refused(cfg, brief):
        raise ProviderError("AUTHENTICATION_FAILED", status=401)
    monkeypatch.setattr(captions, "_ask", refused)
    answer = admin_client.patch(API + "admin/", {"target": "ai"}, format="json").data
    assert answer["ok"] is False and "refused" in answer["message"]

    # A bad value is refused; removing a key falls back to the environment (none here).
    assert admin_client.put(API + "admin/", {"llm_api_key": "short"}, format="json").status_code == 400
    assert admin_client.put(API + "admin/", {"llm_provider": "skynet"}, format="json").status_code == 400
    cleared = admin_client.put(API + "admin/", {"clear_llm_api_key": True, "clear_ayrshare_api_key": True}, format="json").data
    assert cleared["ai"]["available"] is False and cleared["publishing"]["configured"] is False
    assert captions.config() is None and ayrshare.api_key() == ""


# ── Videos ────────────────────────────────────────────────────────────────────

def mp4(seconds=6, size=(1080, 1920), codec=b"avc1", name="video.mp4"):
    """The smallest file with the index a studio video has: length, picture size and codec."""
    import struct

    def box(kind, *parts):
        body = b"".join(parts)
        return struct.pack(">I4s", 8 + len(body), kind) + body

    matrix = struct.pack(">9I", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)
    mvhd = box(b"mvhd", bytes(12), struct.pack(">II", 1000, int(seconds * 1000)), bytes(80))
    tkhd = box(b"tkhd", bytes(40), matrix, struct.pack(">II", size[0] << 16, size[1] << 16))
    hdlr = box(b"hdlr", bytes(8), b"vide", bytes(12), b"VideoHandler\0")
    stsd = box(b"stsd", bytes(4), struct.pack(">I", 1), box(codec, bytes(78)))
    moov = box(b"moov", mvhd, box(b"trak", tkhd, box(b"mdia", hdlr, box(b"minf", box(b"stbl", stsd)))))
    data = io.BytesIO(box(b"ftyp", b"isom", bytes(4), b"isomavc1") + moov + box(b"mdat", bytes(64)))
    data.name = name
    return data


def video_asset(studio, **extra):
    return studio.client.post(API + "assets/", {"file": mp4(), "poster": jpeg((1080, 1920)), "kind": "video", "name": "Bolt reel",
                                               "design": '{"layers": []}', **extra}, format="multipart")


def test_a_video_is_read_from_the_file_and_kept_with_its_still(studio):
    made = video_asset(studio)
    assert made.status_code == 201, made.data
    row = made.data
    assert row["is_video"] is True and row["kind"] == "video" and row["duration_ms"] == 6000
    assert (row["width"], row["height"]) == (1080, 1920) and row["has_design"] is True
    served = studio.client.get(f"{API}media/{row['media_asset']}/")
    assert served.status_code == 200 and served["Content-Type"] == "video/mp4"
    from apps.marketing.models import StudioAsset
    from apps.media.models import MediaAsset
    asset = StudioAsset.objects.get(pk=row["id"])
    assert asset.poster_asset and asset.poster_asset != asset.media_asset
    assert studio.client.get(f"{API}media/{asset.poster_asset}/")["Content-Type"] == "image/jpeg"
    # The list shows the still picture, not the video file.
    from apps.media.utils import uuid_to_b62
    assert row["url"].endswith(uuid_to_b62(asset.poster_asset))
    # Another company's buyer reaches neither file.
    company, _, stranger = other_buyer_client()
    StudioEntitlement.objects.create(company_reference=company.id, is_enabled=True)
    assert stranger.get(f"{API}media/{row['media_asset']}/").status_code == 404
    assert stranger.get(f"{API}media/{asset.poster_asset}/").status_code == 404
    # A video is not overwritten; deleting it retires both files.
    assert studio.client.post(f"{API}assets/{row['id']}/replace/", {"file": jpeg()}, format="multipart").status_code == 400
    assert studio.client.delete(f"{API}assets/{row['id']}/").status_code == 204
    assert set(MediaAsset.objects.filter(pk__in=[asset.media_asset, asset.poster_asset]).values_list("status", flat=True)) == {"archived"}


def test_only_a_short_h264_mp4_is_taken_as_a_video(studio):
    def refused(file, poster=True):
        body = {"file": file, "kind": "video"}
        if poster:
            body["poster"] = jpeg()
        response = studio.client.post(API + "assets/", body, format="multipart")
        assert response.status_code == 400, response.data
        return str(response.data)

    junk = io.BytesIO(b"\0\0\0\x18ftypisom" + b"not a movie" * 40)
    junk.name = "video.mp4"
    assert "not a video" in refused(junk)
    assert "not a video" in refused(jpeg())
    assert "not a video" in refused(mp4(codec=b"hvc1"))
    assert "seconds" in refused(mp4(seconds=61))
    assert "seconds" in refused(mp4(seconds=0))
    assert "pixels" in refused(mp4(size=(3840, 2160)))
    assert "still picture" in refused(mp4(), poster=False)
    from apps.marketing.models import StudioAsset
    assert not StudioAsset.objects.filter(kind="video").exists()


def test_a_video_post_goes_out_alone_and_is_sent_as_a_video(studio, provider, django_capture_on_commit_callbacks):
    video = video_asset(studio).data
    image = studio.client.post(API + "assets/", {"file": jpeg(), "name": "Bolt"}, format="multipart").data
    mixed = studio.client.post(API + "posts/", {"asset_ids": [video["id"], image["id"]], "caption": "x", "networks": ["instagram"]}, format="json")
    assert mixed.status_code == 400 and "on its own" in str(mixed.data)
    post = studio.client.post(API + "posts/", {"product_ids": [str(studio.product.id)], "asset_ids": [video["id"]], "caption": "Bolt Case in motion.",
                                              "networks": ["facebook", "instagram"]}, format="json").data
    assert post["assets"][0]["is_video"] is True
    assert studio.client.post(f"{API}posts/{post['id']}/approve/").status_code == 200
    with django_capture_on_commit_callbacks(execute=True):
        assert studio.client.post(f"{API}posts/{post['id']}/schedule/", {"now": True}, format="json").status_code == 200
    assert studio.client.get(f"{API}posts/{post['id']}/").data["status"] == "published"
    sent = provider.sent[0]
    from apps.media.utils import uuid_to_b62
    assert sent["video_ms"] == 6000 and sent["media_urls"] == ["https://test.cixci.example/api/img/" + uuid_to_b62(video["media_asset"])]
    # An image post says nothing about video.
    still = approved_post(studio)
    with django_capture_on_commit_callbacks(execute=True):
        studio.client.post(f"{API}posts/{still['id']}/schedule/", {"now": True}, format="json")
    assert provider.sent[1]["video_ms"] == 0


def test_ayrshare_is_told_when_the_media_is_a_video(monkeypatch, settings):
    from apps.marketing import ayrshare
    settings.AYRSHARE_API_KEY = "test-key-for-ayrshare"
    bodies = []

    def fake_call(base, method, path, headers=None, body=None, accepted=(200,)):
        bodies.append(body)
        return {"status": "success", "id": "abc", "postIds": []}

    monkeypatch.setattr(ayrshare, "call", fake_call)
    monkeypatch.setattr("apps.marketing.secrets.stored_settings", lambda: None)
    common = {"caption": "x", "media_urls": ["https://cixci.example/api/img/abc"], "idempotency_key": "k"}
    ayrshare.publish("profile", networks=["facebook", "instagram"], video_ms=6000, **common)
    ayrshare.publish("profile", networks=["linkedin"], video_ms=6000, **common)
    ayrshare.publish("profile", networks=["instagram"], **common)
    assert bodies[0]["isVideo"] is True and bodies[0]["instagramOptions"] == {"shareReelsFeed": True, "thumbNailOffset": 5700}
    assert bodies[1]["isVideo"] is True and "instagramOptions" not in bodies[1]
    assert "isVideo" not in bodies[2] and "instagramOptions" not in bodies[2]
