"""Every generated document must pass the official XML schema and Schematron rules.

These tests need the official artefacts: run `python -m einvoice fetch-rules` once.
"""
from decimal import Decimal

import pytest
from conftest import base

from einvoice import official
from einvoice.formats import FORMATS
from einvoice.service import check_xml, convert

pytestmark = pytest.mark.skipif(not all(official.available().values()),
                                reason="official rules not installed (python -m einvoice fetch-rules)")

SCENARIOS = {
    "domestic-standard": base(),
    "multi-rate-discounts-shipping": base(
        lines=[
            {"name": "Laptop", "quantity": 2, "unit_price": "899.99", "vat_rate": 21, "seller_item_id": "LP-1"},
            {"name": "Book", "quantity": 3, "unit_price": "12.45", "vat_rate": 6, "allowance_amount": "3.00",
             "allowance_reason": "Bulk discount"},
            {"name": "Cable", "quantity": 1, "unit_price": "250", "base_quantity": 100, "unit_code": "MTR",
             "vat_rate": 21, "charge_amount": 1, "charge_reason": "Cutting"},
        ],
        allowances_charges=[
            {"amount": "15.00", "charge": True, "reason": "Shipping", "vat_rate": 21},
            {"amount": "20.00", "reason": "Loyalty discount", "reason_code": "95", "vat_rate": 21},
        ],
        prepaid_amount="100.00",
    ),
    "credit-note": base(type="credit_note", preceding_invoice="T-0", preceding_invoice_date="2026-11-01"),
    "reverse-charge-eu-services": base(
        buyer={"name": "Kunde GmbH", "vat_id": "DE136695976", "endpoint": {"scheme": "9930", "id": "DE136695976"},
               "address": {"city": "Berlin", "postal_code": "10115", "country": "DE"}},
        lines=[{"name": "Consulting", "quantity": 8, "unit_code": "HUR", "unit_price": 120,
                "vat_category": "AE", "vat_rate": 0}],
    ),
    "intra-community-goods": base(
        delivery_date="2026-11-28",
        buyer={"name": "Client SARL", "vat_id": "FR40303265045", "endpoint": {"scheme": "0009", "id": "30326504500003"},
               "address": {"city": "Paris", "postal_code": "75001", "country": "FR"}},
        lines=[{"name": "Pallet", "quantity": 4, "unit_price": 310, "vat_category": "K", "vat_rate": 0}],
    ),
    "export-outside-eu": base(
        buyer={"name": "Client Inc", "endpoint": {"scheme": "0060", "id": "123456789"},
               "address": {"city": "Austin", "postal_code": "73301", "country": "US"}},
        lines=[{"name": "Machine", "quantity": 1, "unit_price": 5000, "vat_category": "G", "vat_rate": 0}],
    ),
    "exempt": base(
        lines=[{"name": "Medical service", "quantity": 1, "unit_price": 80, "vat_category": "E", "vat_rate": 0}],
        exemption_reasons={"E": "Exempt under Article 132 of Directive 2006/112/EC"},
    ),
    "mixed-standard-and-zero": base(lines=[
        {"name": "Service", "quantity": 1, "unit_price": "100", "vat_rate": 21},
        {"name": "Newspaper", "quantity": 5, "unit_price": "2.20", "vat_category": "Z", "vat_rate": 0},
    ]),
    "not-subject-to-vat": {
        **base(lines=[{"name": "Donation receipt", "quantity": 1, "unit_price": 50, "vat_category": "O"}]),
        "seller": {**base()["seller"], "vat_id": None, "legal_id": "0123456749", "legal_id_scheme": "0208"},
        "buyer": {**base()["buyer"], "vat_id": None},
    },
    "usd-rounding-and-negative-line": base(
        currency="USD",
        lines=[{"name": "Subscription", "quantity": 12, "unit_price": "9.999", "vat_rate": 21},
               {"name": "Returned item", "quantity": -1, "unit_price": "15.50", "vat_rate": 21}],
        rounding_amount="0.01",
    ),
}


@pytest.mark.parametrize("fmt", list(FORMATS))
@pytest.mark.parametrize("name", list(SCENARIOS))
def test_generated_documents_pass_official_rules(name, fmt):
    report = convert(SCENARIOS[name], fmt)
    problems = [(i["code"], i["source"], i["message"]) for i in report["issues"] if i["severity"] == "error"]
    assert report["valid"], problems
    assert report["official"]["schema_checked"]
    assert set(report["official"]["rules_run"]) == set(FORMATS[fmt].official_rules)
    assert not [i for i in report["issues"] if i["source"] != "einvoice"], report["issues"]


@pytest.mark.parametrize("fmt", list(FORMATS))
@pytest.mark.parametrize("name", list(SCENARIOS))
def test_round_trip(name, fmt):
    sent = convert(SCENARIOS[name], fmt)
    received = check_xml(sent["xml"].encode())
    assert received["valid"], received["issues"]
    assert received["format"] == fmt or (fmt == "en16931-cii" and received["format"] == "factur-x")
    assert received["totals"]["payable"] == sent["totals"]["payable"]
    assert received["totals"]["tax_total"] == sent["totals"]["tax_total"]
    assert not [i for i in received["issues"] if i["code"].startswith("CALC")]


def test_check_finds_tampered_amount_and_iban():
    xml = convert(base(), "peppol-bis-3")["xml"]
    assert "<cbc:PayableAmount currencyID=\"EUR\">25.41</cbc:PayableAmount>" in xml
    xml = xml.replace(">25.41</cbc:PayableAmount>", ">52.41</cbc:PayableAmount>")
    xml = xml.replace("BE68539007547034", "BE68539007547035")
    report = check_xml(xml.encode())
    assert not report["valid"]
    found = {i["code"] for i in report["issues"]}
    assert {"BR-CO-16", "CALC-PAYABLE", "ID-IBAN"} <= found


def test_check_rejects_schema_violation():
    xml = convert(base(), "peppol-bis-3")["xml"].replace("<cbc:IssueDate>2026-12-01", "<cbc:IssueDate>01/12/2026")
    report = check_xml(xml.encode())
    assert not report["valid"]
    assert any(i["source"] == "xml-schema" for i in report["issues"])


def test_check_handles_garbage():
    assert check_xml(b"not xml")["issues"][0]["code"] == "XML"
    assert check_xml(b"<Order/>")["issues"][0]["code"] == "FORMAT"


def test_xxe_is_not_resolved(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET")
    xml = convert(base(), "peppol-bis-3")["xml"].replace(
        '<?xml version=\'1.0\' encoding=\'UTF-8\'?>',
        f'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY s SYSTEM "file://{secret}">]>').replace(
        "<cbc:Note>", "<cbc:Note>&s;", 1)
    report = check_xml(xml.encode(), official_check=False)
    assert "TOP-SECRET" not in str(report)


def test_amounts_have_two_decimals():
    xml = convert(SCENARIOS["usd-rounding-and-negative-line"], "peppol-bis-3")["xml"]
    assert "<cbc:LineExtensionAmount currencyID=\"USD\">119.99</cbc:LineExtensionAmount>" in xml
    assert Decimal(convert(SCENARIOS["usd-rounding-and-negative-line"], "peppol-bis-3")["totals"]["payable"]) \
        == Decimal("126.44")  # 104.49 + 21.94 VAT + 0.01 rounding
