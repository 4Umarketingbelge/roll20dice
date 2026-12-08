from decimal import Decimal

from conftest import base

from einvoice.model import Invoice
from einvoice.service import convert, validate_json


def codes(report):
    return {i["code"] for i in report["issues"] if i["severity"] == "error"}


def test_totals_multi_rate_with_allowances():
    inv = Invoice.from_dict(base(
        lines=[
            {"name": "A", "quantity": 3, "unit_price": "19.99", "vat_rate": 21},
            {"name": "B", "quantity": 1, "unit_price": "100", "vat_rate": 6, "allowance_amount": 10,
             "allowance_reason": "Promo"},
        ],
        allowances_charges=[{"amount": 5, "charge": True, "reason": "Shipping", "vat_rate": 21},
                            {"amount": "2.97", "reason": "Loyalty", "vat_rate": 21}],
        prepaid_amount=20,
    ))
    t = inv.totals()
    assert t.line_total == Decimal("149.97")          # 59.97 + 90.00
    assert t.tax_exclusive == Decimal("152.00")       # - 2.97 + 5
    groups = {(b.category, b.rate): (b.taxable_amount, b.tax_amount) for b in t.breakdown}
    assert groups[("S", Decimal(21))] == (Decimal("62.00"), Decimal("13.02"))
    assert groups[("S", Decimal(6))] == (Decimal("90.00"), Decimal("5.40"))
    assert t.tax_inclusive == Decimal("170.42")
    assert t.payable == Decimal("150.42")


def test_float_input_does_not_lose_cents():
    inv = Invoice.from_dict(base(lines=[{"name": "x", "quantity": 3, "unit_price": 0.1, "vat_rate": 21}]))
    assert inv.totals().line_total == Decimal("0.30")


def test_missing_vat_rate_and_bad_country():
    r = validate_json(base(lines=[{"name": "x", "quantity": 1, "unit_price": 1}],
                           buyer={"name": "B", "address": {"country": "Belgium"}}))
    assert {"BR-CO-04", "BR-11"} <= codes(r)


def test_exempt_needs_reason():
    r = validate_json(base(lines=[{"name": "x", "quantity": 1, "unit_price": 1, "vat_category": "E", "vat_rate": 0}]))
    assert "BR-E-10" in codes(r)


def test_reverse_charge_needs_buyer_vat():
    inv = base(lines=[{"name": "x", "quantity": 1, "unit_price": 1, "vat_category": "AE", "vat_rate": 0}])
    del inv["buyer"]["vat_id"]
    assert "BR-AE-02" in codes(validate_json(inv))


def test_intra_community_needs_delivery_date():
    r = validate_json(base(lines=[{"name": "x", "quantity": 1, "unit_price": 1, "vat_category": "K", "vat_rate": 0}]))
    assert "BR-IC-11" in codes(r)


def test_typo_in_iban_and_vat_is_caught():
    inv = base()
    inv["payment"]["iban"] = "BE68539007547035"
    inv["seller"]["vat_id"] = "BE0123456748"
    assert {"ID-IBAN", "ID-VAT"} <= codes(validate_json(inv))


def test_peppol_needs_endpoints_and_reference():
    inv = base(buyer_reference=None)
    del inv["buyer"]["endpoint"]
    r = convert(inv, "peppol-bis-3", official_check=False)
    assert not r["valid"] and "xml" not in r
    assert {"PEPPOL-EN16931-R010", "PEPPOL-EN16931-R003"} <= codes(r)


def test_xrechnung_needs_seller_contact():
    inv = base()
    del inv["seller"]["contact"]
    r = convert(inv, "xrechnung-ubl", official_check=False)
    assert {"BR-DE-5", "BR-DE-6", "BR-DE-7"} <= codes(r)


def test_bad_input_is_reported_not_raised():
    r = validate_json({"number": "1"})
    assert not r["valid"] and r["issues"][0]["code"] == "INPUT"
    r = validate_json(base(lines=[{"name": "x", "quantity": "abc", "unit_price": 1, "vat_rate": 21}]))
    assert r["issues"][0]["path"] == "lines[0].quantity"


def test_recommended_format_by_buyer_country():
    inv = base()
    inv["buyer"]["address"]["country"] = "DE"
    inv["buyer"]["vat_id"] = "DE136695976"
    assert convert(inv, None, official_check=False)["format"] == "xrechnung-ubl"
