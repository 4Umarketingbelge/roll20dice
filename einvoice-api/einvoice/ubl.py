"""UBL 2.1 Invoice / CreditNote writer (Peppol BIS 3, XRechnung, EN 16931) and reader."""
from __future__ import annotations

from lxml import etree

from .formats import FORMATS
from .model import Invoice, Line, Party, fmt, fmt_money

NS_INV = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
NS_CN = "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"
CAC = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"


def _cac(parent, name):
    return etree.SubElement(parent, f"{{{CAC}}}{name}")


def _cbc(parent, name, text, **attrs):
    if text is None or text == "":
        return None
    el = etree.SubElement(parent, f"{{{CBC}}}{name}", **attrs)
    el.text = str(text)
    return el


def to_ubl(inv: Invoice, fmt_key: str = "peppol-bis-3") -> bytes:
    spec = FORMATS[fmt_key]
    credit = inv.is_credit_note
    root_ns = NS_CN if credit else NS_INV
    root = etree.Element(f"{{{root_ns}}}{'CreditNote' if credit else 'Invoice'}",
                         nsmap={None: root_ns, "cac": CAC, "cbc": CBC})
    totals = inv.totals()
    cur = inv.currency

    _cbc(root, "CustomizationID", spec.customization)
    _cbc(root, "ProfileID", spec.profile)
    _cbc(root, "ID", inv.number)
    _cbc(root, "IssueDate", inv.issue_date.isoformat())
    if not credit and inv.due_date:
        _cbc(root, "DueDate", inv.due_date.isoformat())
    _cbc(root, "CreditNoteTypeCode" if credit else "InvoiceTypeCode", inv.type_code)
    _cbc(root, "Note", inv.note)
    _cbc(root, "DocumentCurrencyCode", cur)
    _cbc(root, "BuyerReference", inv.buyer_reference)
    if inv.order_reference:
        _cbc(_cac(root, "OrderReference"), "ID", inv.order_reference)
    if inv.preceding_invoice:
        ref = _cac(_cac(root, "BillingReference"), "InvoiceDocumentReference")
        _cbc(ref, "ID", inv.preceding_invoice)
        if inv.preceding_invoice_date:
            _cbc(ref, "IssueDate", inv.preceding_invoice_date.isoformat())

    _party(_cac(root, "AccountingSupplierParty"), inv.seller)
    _party(_cac(root, "AccountingCustomerParty"), inv.buyer)

    if inv.delivery_date:
        delivery = _cac(root, "Delivery")
        _cbc(delivery, "ActualDeliveryDate", inv.delivery_date.isoformat())
        if inv.buyer.address.country:
            loc = _cac(_cac(delivery, "DeliveryLocation"), "Address")
            _cbc(_cac(loc, "Country"), "IdentificationCode", inv.buyer.address.country)

    if inv.payment:
        _payment(root, inv, credit)

    for ac in inv.allowances_charges:
        el = _cac(root, "AllowanceCharge")
        _cbc(el, "ChargeIndicator", "true" if ac.charge else "false")
        _cbc(el, "AllowanceChargeReasonCode", ac.reason_code)
        _cbc(el, "AllowanceChargeReason", ac.reason)
        _cbc(el, "Amount", fmt_money(ac.amount), currencyID=cur)
        cat = _cac(el, "TaxCategory")
        _cbc(cat, "ID", ac.vat_category)
        if ac.vat_category != "O":
            _cbc(cat, "Percent", fmt(ac.vat_rate or 0))
        _cbc(_cac(cat, "TaxScheme"), "ID", "VAT")

    tax_total = _cac(root, "TaxTotal")
    _cbc(tax_total, "TaxAmount", fmt_money(totals.tax_total), currencyID=cur)
    for b in totals.breakdown:
        sub = _cac(tax_total, "TaxSubtotal")
        _cbc(sub, "TaxableAmount", fmt_money(b.taxable_amount), currencyID=cur)
        _cbc(sub, "TaxAmount", fmt_money(b.tax_amount), currencyID=cur)
        cat = _cac(sub, "TaxCategory")
        _cbc(cat, "ID", b.category)
        if b.rate is not None:
            _cbc(cat, "Percent", fmt(b.rate))
        _cbc(cat, "TaxExemptionReasonCode", b.exemption_code)
        _cbc(cat, "TaxExemptionReason", b.exemption_reason)
        _cbc(_cac(cat, "TaxScheme"), "ID", "VAT")

    mt = _cac(root, "LegalMonetaryTotal")
    _cbc(mt, "LineExtensionAmount", fmt_money(totals.line_total), currencyID=cur)
    _cbc(mt, "TaxExclusiveAmount", fmt_money(totals.tax_exclusive), currencyID=cur)
    _cbc(mt, "TaxInclusiveAmount", fmt_money(totals.tax_inclusive), currencyID=cur)
    if inv.allowances_charges:
        _cbc(mt, "AllowanceTotalAmount", fmt_money(totals.allowance_total), currencyID=cur)
        _cbc(mt, "ChargeTotalAmount", fmt_money(totals.charge_total), currencyID=cur)
    if totals.prepaid:
        _cbc(mt, "PrepaidAmount", fmt_money(totals.prepaid), currencyID=cur)
    if totals.rounding:
        _cbc(mt, "PayableRoundingAmount", fmt_money(totals.rounding), currencyID=cur)
    _cbc(mt, "PayableAmount", fmt_money(totals.payable), currencyID=cur)

    for line in inv.lines:
        _line(root, line, cur, credit)

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)


def _party(wrapper, p: Party) -> None:
    party = _cac(wrapper, "Party")
    if p.endpoint:
        _cbc(party, "EndpointID", p.endpoint.id, schemeID=p.endpoint.scheme)
    if p.trading_name:
        _cbc(_cac(party, "PartyName"), "Name", p.trading_name)
    addr = _cac(party, "PostalAddress")
    a = p.address
    _cbc(addr, "StreetName", a.street)
    _cbc(addr, "AdditionalStreetName", a.additional_street)
    _cbc(addr, "CityName", a.city)
    _cbc(addr, "PostalZone", a.postal_code)
    _cbc(addr, "CountrySubentity", a.region)
    _cbc(_cac(addr, "Country"), "IdentificationCode", a.country)
    if p.vat_id:
        pts = _cac(party, "PartyTaxScheme")
        _cbc(pts, "CompanyID", p.vat_id)
        _cbc(_cac(pts, "TaxScheme"), "ID", "VAT")
    legal = _cac(party, "PartyLegalEntity")
    _cbc(legal, "RegistrationName", p.name)
    if p.legal_id:
        if p.legal_id_scheme:
            _cbc(legal, "CompanyID", p.legal_id, schemeID=p.legal_id_scheme)
        else:
            _cbc(legal, "CompanyID", p.legal_id)
    c = p.contact
    if c and (c.name or c.phone or c.email):
        contact = _cac(party, "Contact")
        _cbc(contact, "Name", c.name)
        _cbc(contact, "Telephone", c.phone)
        _cbc(contact, "ElectronicMail", c.email)


def _payment(root, inv: Invoice, credit: bool) -> None:
    pay = inv.payment
    assert pay
    if pay.means_code:
        means = _cac(root, "PaymentMeans")
        _cbc(means, "PaymentMeansCode", pay.means_code)
        if credit and inv.due_date:
            _cbc(means, "PaymentDueDate", inv.due_date.isoformat())
        _cbc(means, "PaymentID", pay.reference)
        if pay.iban:
            acct = _cac(means, "PayeeFinancialAccount")
            _cbc(acct, "ID", pay.iban)
            _cbc(acct, "Name", pay.account_name)
            if pay.bic:
                _cbc(_cac(acct, "FinancialInstitutionBranch"), "ID", pay.bic)
    if pay.terms:
        _cbc(_cac(root, "PaymentTerms"), "Note", pay.terms)


def _line(root, line: Line, cur: str, credit: bool) -> None:
    el = _cac(root, "CreditNoteLine" if credit else "InvoiceLine")
    _cbc(el, "ID", line.id)
    _cbc(el, "Note", line.note)
    _cbc(el, "CreditedQuantity" if credit else "InvoicedQuantity", fmt(line.quantity), unitCode=line.unit_code)
    _cbc(el, "LineExtensionAmount", fmt_money(line.net_amount), currencyID=cur)
    for is_charge, amount, reason in ((False, line.allowance_amount, line.allowance_reason),
                                      (True, line.charge_amount, line.charge_reason)):
        if amount:
            ac = _cac(el, "AllowanceCharge")
            _cbc(ac, "ChargeIndicator", "true" if is_charge else "false")
            _cbc(ac, "AllowanceChargeReason", reason or ("Charge" if is_charge else "Discount"))
            _cbc(ac, "Amount", fmt_money(amount), currencyID=cur)
    item = _cac(el, "Item")
    _cbc(item, "Description", line.description)
    _cbc(item, "Name", line.name)
    if line.seller_item_id:
        _cbc(_cac(item, "SellersItemIdentification"), "ID", line.seller_item_id)
    cat = _cac(item, "ClassifiedTaxCategory")
    _cbc(cat, "ID", line.vat_category)
    if line.vat_category != "O":
        _cbc(cat, "Percent", fmt(line.vat_rate or 0))
    _cbc(_cac(cat, "TaxScheme"), "ID", "VAT")
    price = _cac(el, "Price")
    _cbc(price, "PriceAmount", fmt(line.unit_price), currencyID=cur)
    if line.base_quantity is not None:
        _cbc(price, "BaseQuantity", fmt(line.base_quantity), unitCode=line.unit_code)


# ---------------------------------------------------------------------- reader

def from_ubl(root: etree._Element) -> dict:
    """Read a UBL Invoice or CreditNote into the JSON shape accepted by Invoice.from_dict."""
    ns = {"cac": CAC, "cbc": CBC}
    credit = etree.QName(root).localname == "CreditNote"

    def t(node, path):
        if node is None:
            return None
        r = node.find(path, ns)
        return r.text.strip() if r is not None and r.text else None

    def party(wrapper_path):
        p = root.find(f"{wrapper_path}/cac:Party", ns)
        if p is None:
            return {}
        ep = p.find("cbc:EndpointID", ns)
        legal = p.find("cac:PartyLegalEntity/cbc:CompanyID", ns)
        vat = None
        for pts in p.findall("cac:PartyTaxScheme", ns):
            if t(pts, "cac:TaxScheme/cbc:ID") == "VAT":
                vat = t(pts, "cbc:CompanyID")
        out = {
            "name": t(p, "cac:PartyLegalEntity/cbc:RegistrationName") or t(p, "cac:PartyName/cbc:Name"),
            "trading_name": t(p, "cac:PartyName/cbc:Name"),
            "vat_id": vat,
            "legal_id": legal.text if legal is not None else None,
            "legal_id_scheme": legal.get("schemeID") if legal is not None else None,
            "address": {
                "street": t(p, "cac:PostalAddress/cbc:StreetName"),
                "additional_street": t(p, "cac:PostalAddress/cbc:AdditionalStreetName"),
                "city": t(p, "cac:PostalAddress/cbc:CityName"),
                "postal_code": t(p, "cac:PostalAddress/cbc:PostalZone"),
                "region": t(p, "cac:PostalAddress/cbc:CountrySubentity"),
                "country": t(p, "cac:PostalAddress/cac:Country/cbc:IdentificationCode"),
            },
        }
        if ep is not None and ep.text and ep.text.strip():
            out["endpoint"] = {"scheme": ep.get("schemeID"), "id": ep.text}
        c = p.find("cac:Contact", ns)
        if c is not None:
            out["contact"] = {"name": t(c, "cbc:Name"), "phone": t(c, "cbc:Telephone"),
                              "email": t(c, "cbc:ElectronicMail")}
        return _prune(out)

    lines = []
    for ln in root.findall("cac:CreditNoteLine" if credit else "cac:InvoiceLine", ns):
        qty = ln.find("cbc:CreditedQuantity" if credit else "cbc:InvoicedQuantity", ns)
        line_ac = _sum_ac(ln.findall("cac:AllowanceCharge", ns), t)
        lines.append(_prune({
            **line_ac,
            "id": t(ln, "cbc:ID"),
            "name": t(ln, "cac:Item/cbc:Name"),
            "description": t(ln, "cac:Item/cbc:Description"),
            "note": t(ln, "cbc:Note"),
            "seller_item_id": t(ln, "cac:Item/cac:SellersItemIdentification/cbc:ID"),
            "quantity": qty.text if qty is not None else None,
            "unit_code": qty.get("unitCode") if qty is not None else None,
            "unit_price": t(ln, "cac:Price/cbc:PriceAmount"),
            "base_quantity": t(ln, "cac:Price/cbc:BaseQuantity"),
            "vat_category": t(ln, "cac:Item/cac:ClassifiedTaxCategory/cbc:ID"),
            "vat_rate": t(ln, "cac:Item/cac:ClassifiedTaxCategory/cbc:Percent"),
            "line_total": t(ln, "cbc:LineExtensionAmount"),
        }))

    acs = []
    for ac in root.findall("cac:AllowanceCharge", ns):
        acs.append(_prune({
            "charge": t(ac, "cbc:ChargeIndicator") == "true",
            "amount": t(ac, "cbc:Amount"),
            "reason": t(ac, "cbc:AllowanceChargeReason"),
            "reason_code": t(ac, "cbc:AllowanceChargeReasonCode"),
            "vat_category": t(ac, "cac:TaxCategory/cbc:ID"),
            "vat_rate": t(ac, "cac:TaxCategory/cbc:Percent"),
        }))

    reasons = {}
    for cat in root.findall("cac:TaxTotal/cac:TaxSubtotal/cac:TaxCategory", ns):
        reason = t(cat, "cbc:TaxExemptionReason") or t(cat, "cbc:TaxExemptionReasonCode")
        if reason:
            reasons[t(cat, "cbc:ID")] = reason

    means = root.find("cac:PaymentMeans", ns)
    payment = None
    if means is not None or root.find("cac:PaymentTerms", ns) is not None:
        payment = _prune({
            "means_code": t(means, "cbc:PaymentMeansCode"),
            "reference": t(means, "cbc:PaymentID"),
            "iban": t(means, "cac:PayeeFinancialAccount/cbc:ID"),
            "account_name": t(means, "cac:PayeeFinancialAccount/cbc:Name"),
            "bic": t(means, "cac:PayeeFinancialAccount/cac:FinancialInstitutionBranch/cbc:ID"),
            "terms": t(root, "cac:PaymentTerms/cbc:Note"),
        })

    return _prune({
        "number": t(root, "cbc:ID"),
        "type_code": t(root, "cbc:CreditNoteTypeCode" if credit else "cbc:InvoiceTypeCode"),
        "issue_date": t(root, "cbc:IssueDate"),
        "due_date": t(root, "cbc:DueDate") or t(means, "cbc:PaymentDueDate"),
        "delivery_date": t(root, "cac:Delivery/cbc:ActualDeliveryDate"),
        "currency": t(root, "cbc:DocumentCurrencyCode"),
        "buyer_reference": t(root, "cbc:BuyerReference"),
        "order_reference": t(root, "cac:OrderReference/cbc:ID"),
        "preceding_invoice": t(root, "cac:BillingReference/cac:InvoiceDocumentReference/cbc:ID"),
        "preceding_invoice_date": t(root, "cac:BillingReference/cac:InvoiceDocumentReference/cbc:IssueDate"),
        "note": t(root, "cbc:Note"),
        "seller": party("cac:AccountingSupplierParty"),
        "buyer": party("cac:AccountingCustomerParty"),
        "lines": lines,
        "payment": payment,
        "prepaid_amount": t(root, "cac:LegalMonetaryTotal/cbc:PrepaidAmount"),
        "rounding_amount": t(root, "cac:LegalMonetaryTotal/cbc:PayableRoundingAmount"),
        "allowances_charges": acs,
        "exemption_reasons": reasons,
        "stated_totals": _prune({
            "line_total": t(root, "cac:LegalMonetaryTotal/cbc:LineExtensionAmount"),
            "tax_total": t(root, "cac:TaxTotal/cbc:TaxAmount"),
            "tax_inclusive": t(root, "cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount"),
            "payable": t(root, "cac:LegalMonetaryTotal/cbc:PayableAmount"),
        }),
        "customization_id": t(root, "cbc:CustomizationID"),
    })


def _sum_ac(elements, t) -> dict:
    """Line-level allowances/charges, summed per kind (the model keeps one of each)."""
    from decimal import Decimal

    out: dict = {}
    for kind, flag in (("allowance", "false"), ("charge", "true")):
        items = [e for e in elements if t(e, "cbc:ChargeIndicator") == flag]
        if items:
            out[f"{kind}_amount"] = str(sum(Decimal(t(e, "cbc:Amount") or "0") for e in items))
            reasons = [t(e, "cbc:AllowanceChargeReason") or t(e, "cbc:AllowanceChargeReasonCode") for e in items]
            out[f"{kind}_reason"] = "; ".join(r for r in reasons if r) or None
    return out


def _prune(d: dict) -> dict:
    return {k: v for k, v in d.items() if v not in (None, "", {}, [])}

