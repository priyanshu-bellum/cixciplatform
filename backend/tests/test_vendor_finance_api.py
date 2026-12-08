"""Vendor Financial API (TASK-061): a vendor reads its own issued statements and lines and
confirms or disputes them, by login or company API key; nothing else can reach them."""
import secrets
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditRecord
from apps.integration.models import CompanyAPIKey
from apps.invoicing.models import Invoice, VendorStatementResponse
from apps.tenant.models import Company, CompanyEntity, CompanyStatus, CompanyType, User
from tests.test_accepted_order_purchase_lines import exported_product, place
from tests.test_invoice_auto_generation import deliver, generate

pytestmark = pytest.mark.django_db

STATEMENTS = "/api/v1/vendor-finance/statements/"


def rows(response):
    return response.data.get("results", response.data) if isinstance(response.data, dict) else response.data


@pytest.fixture
def second_vendor(db):
    company = Company.objects.create(name="Second Vendor", company_type=CompanyType.VENDOR, status=CompanyStatus.ACTIVE, slug="second-vendor")
    entity = CompanyEntity.objects.create(company=company, name="Second Vendor HQ", status="active")
    user = User.objects.create_user(email="second@vendor.test", entity=entity, password="secondvendor123")
    client = APIClient()
    client.force_authenticate(user=user)
    return {"company": company, "client": client}


@pytest.fixture
def statements(settings, buyer_client, buyer_user, buyer_company, vendor_company, vendor_user, second_vendor, admin_client):
    """One delivered two-vendor order; a statement for each vendor, both still drafts."""
    settings.MEDIA_READINESS_ENFORCE_BUYER = False
    mine = exported_product(buyer_user, buyer_company, vendor_company, "MINE-1", "810000000010")
    theirs = exported_product(buyer_user, buyer_company, second_vendor["company"], "THEIRS-1", "810000000011")
    order = place(buyer_client, "TWO-VENDORS", [{"sku": mine.sku, "quantity": 2}, {"sku": theirs.sku, "quantity": 3}])
    for suborder in order.routed_suborders.all():
        deliver(suborder)
    created = {}
    for name, company in (("mine", vendor_company), ("theirs", second_vendor["company"])):
        response = generate(admin_client, company, "vendor_statement")
        assert response.status_code == 201, response.data
        created[name] = Invoice.objects.get(pk=response.data["id"])
    assert generate(admin_client, buyer_company).status_code == 201  # the buyer invoice exists too
    return created


def issue(admin_client, statement):
    assert admin_client.post(f"/api/v1/invoicing/invoices/{statement.pk}/transition/", {"status": "ready"}, format="json").status_code == 200
    assert admin_client.post(f"/api/v1/invoicing/invoices/{statement.pk}/issue/").status_code == 200
    statement.refresh_from_db()


def test_vendor_sees_a_statement_only_after_it_is_issued(statements, vendor_client, admin_client):
    assert rows(vendor_client.get(STATEMENTS)) == []
    assert vendor_client.get(f"{STATEMENTS}{statements['mine'].pk}/").status_code == 404
    issue(admin_client, statements["mine"])
    listed = rows(vendor_client.get(STATEMENTS))
    assert [row["id"] for row in listed] == [str(statements["mine"].pk)]
    today = timezone.localdate().isoformat()
    row = listed[0]
    assert (row["status"], row["period_start"], row["period_end"], row["currency"], row["line_count"]) == ("issued", today, today, "USD", 1)
    assert (Decimal(row["subtotal"]), Decimal(row["vendor_commission_total"]), Decimal(row["grand_total"])) == (
        Decimal("10.00"), Decimal("0"), Decimal("10.00"))
    assert row["latest_response"] is None and row["issued_at"]


def test_statement_lines_carry_vendor_wholesale_and_nothing_of_the_buyer_price(statements, vendor_client, admin_client):
    issue(admin_client, statements["mine"])
    response = vendor_client.get(f"{STATEMENTS}{statements['mine'].pk}/lines/")
    assert response.status_code == 200
    [line] = rows(response)
    assert (line["sku"], line["upc"], line["quantity"], line["buyer_order_number"]) == ("MINE-1", "810000000010", 2, "TWO-VENDORS")
    assert (Decimal(line["unit_price"]), Decimal(line["line_total"]), line["currency"]) == (Decimal("5.00"), Decimal("10.00"), "USD")
    assert line["suborder"] and line["delivered_date"] == timezone.localdate().isoformat()
    everything = str(response.data) + str(vendor_client.get(f"{STATEMENTS}{statements['mine'].pk}/").data)
    for leak in ("7.8", "15.6", "THEIRS-1", "commission_percentage", "buyer_pricing_mode", "pricing_snapshot"):
        assert leak not in everything


def test_a_vendor_cannot_reach_another_vendors_statement(statements, vendor_client, second_vendor, admin_client):
    issue(admin_client, statements["mine"])
    issue(admin_client, statements["theirs"])
    theirs = statements["theirs"].pk
    assert [row["id"] for row in rows(vendor_client.get(STATEMENTS))] == [str(statements["mine"].pk)]
    assert vendor_client.get(f"{STATEMENTS}{theirs}/").status_code == 404
    assert vendor_client.get(f"{STATEMENTS}{theirs}/lines/").status_code == 404
    assert vendor_client.post(f"{STATEMENTS}{theirs}/responses/", {"response": "confirmed"}, format="json").status_code == 404
    assert not VendorStatementResponse.objects.exists()
    assert [row["id"] for row in rows(second_vendor["client"].get(STATEMENTS))] == [str(theirs)]


def test_buyers_and_anonymous_callers_get_nothing(statements, buyer_client, admin_client):
    issue(admin_client, statements["mine"])
    assert buyer_client.get(STATEMENTS).status_code == 403
    assert buyer_client.get(f"{STATEMENTS}{statements['mine'].pk}/lines/").status_code == 403
    assert buyer_client.post(f"{STATEMENTS}{statements['mine'].pk}/responses/", {"response": "confirmed"}, format="json").status_code == 403
    assert APIClient().get(STATEMENTS).status_code in (401, 403)
    # CIXCI admins read every statement, drafts included, but do not answer for a vendor.
    assert len(rows(admin_client.get(STATEMENTS))) == 2
    assert admin_client.post(f"{STATEMENTS}{statements['mine'].pk}/responses/", {"response": "confirmed"}, format="json").status_code == 403


def test_vendor_confirms_or_disputes_without_changing_the_statement(statements, vendor_client, vendor_user, vendor_company, admin_client):
    statement = statements["mine"]
    issue(admin_client, statement)
    url = f"{STATEMENTS}{statement.pk}/responses/"
    assert vendor_client.post(url, {"response": "disputed"}, format="json").status_code == 400       # a dispute says why
    assert vendor_client.post(url, {"response": "approved"}, format="json").status_code == 400
    assert vendor_client.post(url, {"response": "confirmed", "references": "INV-1"}, format="json").status_code == 400

    disputed = vendor_client.post(url, {"response": "disputed", "note": "Quantity should be 3.", "references": ["INV-9001"]}, format="json")
    assert disputed.status_code == 201, disputed.data
    confirmed = vendor_client.post(url, {"response": "confirmed"}, format="json")
    assert confirmed.status_code == 201, confirmed.data

    answers = list(VendorStatementResponse.objects.filter(statement=statement).order_by("created_at"))
    assert [(row.response, row.note, row.references) for row in answers] == [("disputed", "Quantity should be 3.", ["INV-9001"]), ("confirmed", "", [])]
    assert {(row.vendor_company_reference, row.responded_by, row.statement_status, row.statement_grand_total) for row in answers} == {
        (vendor_company.id, vendor_user.id, "issued", Decimal("10.00"))}
    with pytest.raises(ValueError):
        answers[0].save()

    before = (statement.status, statement.grand_total, statement.updated_at)
    statement.refresh_from_db()
    assert (statement.status, statement.grand_total, statement.updated_at) == before
    assert vendor_client.get(f"{STATEMENTS}{statement.pk}/").data["latest_response"]["response"] == "confirmed"
    codes = list(AuditRecord.objects.filter(source_record_id=statement.pk, event_code__startswith="invoicing.vendor_statement.")
                 .order_by("created_at").values_list("event_code", "company_scope_reference"))
    assert codes == [("invoicing.vendor_statement.disputed", vendor_company.id), ("invoicing.vendor_statement.confirmed", vendor_company.id)]


def test_a_vendor_company_api_key_reaches_the_same_statements(statements, vendor_user, vendor_company, second_vendor, admin_client, client):
    issue(admin_client, statements["mine"])
    issue(admin_client, statements["theirs"])
    key = CompanyAPIKey.objects.create(company_scope_reference=vendor_company.id, label="Finance", token=f"cixci_key_{secrets.token_hex(24)}")
    listed = client.get(STATEMENTS, HTTP_X_API_KEY=key.token)
    assert listed.status_code == 200, listed.content
    body = listed.json()
    assert [row["id"] for row in body.get("results", body)] == [str(statements["mine"].pk)]
    lines = client.get(f"{STATEMENTS}{statements['mine'].pk}/lines/", HTTP_X_API_KEY=key.token)
    assert lines.status_code == 200 and "MINE-1" in lines.content.decode()
    assert client.get(f"{STATEMENTS}{statements['theirs'].pk}/", HTTP_X_API_KEY=key.token).status_code == 404
    answer = client.post(f"{STATEMENTS}{statements['mine'].pk}/responses/", {"response": "confirmed"},
                         content_type="application/json", HTTP_X_API_KEY=key.token)
    assert answer.status_code == 201, answer.content
    assert VendorStatementResponse.objects.get().statement_id == statements["mine"].pk
