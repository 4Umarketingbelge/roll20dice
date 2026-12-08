"""UN/CEFACT Cross Industry Invoice (D16B) writer and reader: Factur-X/ZUGFeRD, XRechnung CII, EN 16931."""
from __future__ import annotations

from lxml import etree

from .formats import FORMATS
from .model import Invoice, Line, Party, fmt, fmt_money

RSM = "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
RAM = "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
UDT = "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100"
QDT = "urn:un:unece:uncefact:data:standard:QualifiedDataType:100"
NSMAP = {"rsm": RSM, "ram": RAM, "udt": UDT, "qdt": QDT}


def _el(parent, ns, name, text=None, **attrs):
    el = etree.SubElement(parent, f"{{{ns}}}{name}", **attrs)
    if text is not None:
        el.text = str(text)
    return el


def _ram(parent, name, text=None, **attrs):
    if text == "":
        text = None
    return _el(parent, RAM, name, text, **attrs)


def _opt(parent, name, text, **attrs):
    if text not in (None, ""):
        _ram(parent, name, text, **attrs)


def _date(parent, name, d, ns=UDT):
    wrapper = _ram(parent, name)
    _el(wrapper, ns, "DateTimeString", d.strftime("%Y%m%d"), format="102")


def to_cii(inv: Invoice, fmt_key: str = "factur-x") -> bytes:
    spec = FORMATS[fmt_key]
    totals = inv.totals()
    cur = inv.currency
    root = etree.Element(f"{{{RSM}}}CrossIndustryInvoice", nsmap=NSMAP)

    ctx = _el(root, RSM, "ExchangedDocumentContext")
    if spec.profile:
        _ram(_ram(ctx, "BusinessProcessSpecifiedDocumentContextParameter"), "ID", spec.profile)
    _ram(_ram(ctx, "GuidelineSpecifiedDocumentContextParameter"), "ID", spec.customization)

    doc = _el(root, RSM, "ExchangedDocument")
    _ram(doc, "ID", inv.number)
    _ram(doc, "TypeCode", inv.type_code)
    _date(doc, "IssueDateTime", inv.issue_date)
    if inv.note:
        _ram(_ram(doc, "IncludedNote"), "Content", inv.note)

    tx = _el(root, RSM, "SupplyChainTradeTransaction")
    for line in inv.lines:
        _line(tx, line)

    agreement = _ram(tx, "ApplicableHeaderTradeAgreement")
    _opt(agreement, "BuyerReference", inv.buyer_reference)
    _party(_ram(agreement, "SellerTradeParty"), inv.seller)
    _party(_ram(agreement, "BuyerTradeParty"), inv.buyer)
    if inv.order_reference:
        _ram(_ram(agreement, "BuyerOrderReferencedDocument"), "IssuerAssignedID", inv.order_reference)

    delivery = _ram(tx, "ApplicableHeaderTradeDelivery")
    if inv.delivery_date:
        if inv.buyer.address.country:
            ship = _ram(delivery, "ShipToTradeParty")
            _ram(_ram(ship, "PostalTradeAddress"), "CountryID", inv.buyer.address.country)
        _date(_ram(delivery, "ActualDeliverySupplyChainEvent"), "OccurrenceDateTime", inv.delivery_date)

    st = _ram(tx, "ApplicableHeaderTradeSettlement")
    if inv.payment:
        _opt(st, "PaymentReference", inv.payment.reference)
    _ram(st, "InvoiceCurrencyCode", cur)
    pay = inv.payment
    if pay and pay.means_code:
        means = _ram(st, "SpecifiedTradeSettlementPaymentMeans")
        _ram(means, "TypeCode", pay.means_code)
        if pay.iban:
            acct = _ram(means, "PayeePartyCreditorFinancialAccount")
            _ram(acct, "IBANID", pay.iban)
            _opt(acct, "AccountName", pay.account_name)
        if pay.bic:
            _ram(_ram(means, "PayeeSpecifiedCreditorFinancialInstitution"), "BICID", pay.bic)
    for b in totals.breakdown:
        tax = _ram(st, "ApplicableTradeTax")
        _ram(tax, "CalculatedAmount", fmt_money(b.tax_amount))
        _ram(tax, "TypeCode", "VAT")
        _opt(tax, "ExemptionReason", b.exemption_reason)
        _ram(tax, "BasisAmount", fmt_money(b.taxable_amount))
        _ram(tax, "CategoryCode", b.category)
        _opt(tax, "ExemptionReasonCode", b.exemption_code)
        if b.rate is not None:
            _ram(tax, "RateApplicablePercent", fmt(b.rate))
    for ac in inv.allowances_charges:
        el = _ram(st, "SpecifiedTradeAllowanceCharge")
        _el(_ram(el, "ChargeIndicator"), UDT, "Indicator", "true" if ac.charge else "false")
        _ram(el, "ActualAmount", fmt_money(ac.amount))
        _opt(el, "ReasonCode", ac.reason_code)
        _opt(el, "Reason", ac.reason)
        tax = _ram(el, "CategoryTradeTax")
        _ram(tax, "TypeCode", "VAT")
        _ram(tax, "CategoryCode", ac.vat_category)
        if ac.vat_category != "O":
            _ram(tax, "RateApplicablePercent", fmt(ac.vat_rate or 0))
    if (pay and pay.terms) or inv.due_date:
        terms = _ram(st, "SpecifiedTradePaymentTerms")
        _opt(terms, "Description", pay.terms if pay else None)
        if inv.due_date:
            _date(terms, "DueDateDateTime", inv.due_date)
    summ = _ram(st, "SpecifiedTradeSettlementHeaderMonetarySummation")
    _ram(summ, "LineTotalAmount", fmt_money(totals.line_total))
    if inv.allowances_charges:
        _ram(summ, "ChargeTotalAmount", fmt_money(totals.charge_total))
        _ram(summ, "AllowanceTotalAmount", fmt_money(totals.allowance_total))
    _ram(summ, "TaxBasisTotalAmount", fmt_money(totals.tax_exclusive))
    _ram(summ, "TaxTotalAmount", fmt_money(totals.tax_total), currencyID=cur)
    if totals.rounding:
        _ram(summ, "RoundingAmount", fmt_money(totals.rounding))
    _ram(summ, "GrandTotalAmount", fmt_money(totals.tax_inclusive))
    if totals.prepaid:
        _ram(summ, "TotalPrepaidAmount", fmt_money(totals.prepaid))
    _ram(summ, "DuePayableAmount", fmt_money(totals.payable))
    if inv.preceding_invoice:
        ref = _ram(st, "InvoiceReferencedDocument")
        _ram(ref, "IssuerAssignedID", inv.preceding_invoice)
        if inv.preceding_invoice_date:
            _date(ref, "FormattedIssueDateTime", inv.preceding_invoice_date, ns=QDT)

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)


def _party(el, p: Party) -> None:
    _ram(el, "Name", p.name)
    if p.legal_id or p.trading_name:
        org = _ram(el, "SpecifiedLegalOrganization")
        if p.legal_id:
            if p.legal_id_scheme:
                _ram(org, "ID", p.legal_id, schemeID=p.legal_id_scheme)
            else:
                _ram(org, "ID", p.legal_id)
        _opt(org, "TradingBusinessName", p.trading_name)
    c = p.contact
    if c and (c.name or c.phone or c.email):
        contact = _ram(el, "DefinedTradeContact")
        _opt(contact, "PersonName", c.name)
        if c.phone:
            _ram(_ram(contact, "TelephoneUniversalCommunication"), "CompleteNumber", c.phone)
        if c.email:
            _ram(_ram(contact, "EmailURIUniversalCommunication"), "URIID", c.email)
    a = p.address
    addr = _ram(el, "PostalTradeAddress")
    _opt(addr, "PostcodeCode", a.postal_code)
    _opt(addr, "LineOne", a.street)
    _opt(addr, "LineTwo", a.additional_street)
    _opt(addr, "CityName", a.city)
    _ram(addr, "CountryID", a.country)
    _opt(addr, "CountrySubDivisionName", a.region)
    if p.endpoint:
        _ram(_ram(el, "URIUniversalCommunication"), "URIID", p.endpoint.id, schemeID=p.endpoint.scheme)
    if p.vat_id:
        _ram(_ram(el, "SpecifiedTaxRegistration"), "ID", p.vat_id, schemeID="VA")


def _line(tx, line: Line) -> None:
    item = _ram(tx, "IncludedSupplyChainTradeLineItem")
    doc = _ram(item, "AssociatedDocumentLineDocument")
    _ram(doc, "LineID", line.id)
    if line.note:
        _ram(_ram(doc, "IncludedNote"), "Content", line.note)
    product = _ram(item, "SpecifiedTradeProduct")
    _opt(product, "SellerAssignedID", line.seller_item_id)
    _ram(product, "Name", line.name)
    _opt(product, "Description", line.description)
    agreement = _ram(item, "SpecifiedLineTradeAgreement")
    price = _ram(agreement, "NetPriceProductTradePrice")
    _ram(price, "ChargeAmount", fmt(line.unit_price))
    if line.base_quantity is not None:
        _ram(price, "BasisQuantity", fmt(line.base_quantity), unitCode=line.unit_code)
    _ram(_ram(item, "SpecifiedLineTradeDelivery"), "BilledQuantity", fmt(line.quantity), unitCode=line.unit_code)
    settlement = _ram(item, "SpecifiedLineTradeSettlement")
    tax = _ram(settlement, "ApplicableTradeTax")
    _ram(tax, "TypeCode", "VAT")
    _ram(tax, "CategoryCode", line.vat_category)
    if line.vat_category != "O":
        _ram(tax, "RateApplicablePercent", fmt(line.vat_rate or 0))
    for is_charge, amount, reason in ((False, line.allowance_amount, line.allowance_reason),
                                      (True, line.charge_amount, line.charge_reason)):
        if amount:
            ac = _ram(settlement, "SpecifiedTradeAllowanceCharge")
            _el(_ram(ac, "ChargeIndicator"), UDT, "Indicator", "true" if is_charge else "false")
            _ram(ac, "ActualAmount", fmt_money(amount))
            _ram(ac, "Reason", reason or ("Charge" if is_charge else "Discount"))
    _ram(_ram(settlement, "SpecifiedTradeSettlementLineMonetarySummation"), "LineTotalAmount",
         fmt_money(line.net_amount))


# ---------------------------------------------------------------------- reader

def from_cii(root: etree._Element) -> dict:
    ns = NSMAP

    def t(node, path):
        if node is None:
            return None
        r = node.find(path, ns)
        return r.text.strip() if r is not None and r.text else None

    def d(node, path):
        raw = t(node, path)
        if raw and len(raw) == 8 and raw.isdigit():
            return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
        return raw

    tx = root.find("rsm:SupplyChainTradeTransaction", ns)
    ag = tx.find("ram:ApplicableHeaderTradeAgreement", ns) if tx is not None else None
    st = tx.find("ram:ApplicableHeaderTradeSettlement", ns) if tx is not None else None

    def party(name):
        p = ag.find(f"ram:{name}", ns) if ag is not None else None
        if p is None:
            return {}
        legal = p.find("ram:SpecifiedLegalOrganization/ram:ID", ns)
        uri = p.find("ram:URIUniversalCommunication/ram:URIID", ns)
        vat = None
        for reg in p.findall("ram:SpecifiedTaxRegistration/ram:ID", ns):
            if reg.get("schemeID") == "VA":
                vat = reg.text
        out = {
            "name": t(p, "ram:Name"),
            "trading_name": t(p, "ram:SpecifiedLegalOrganization/ram:TradingBusinessName"),
            "vat_id": vat,
            "legal_id": legal.text if legal is not None else None,
            "legal_id_scheme": legal.get("schemeID") if legal is not None else None,
            "address": _prune({
                "street": t(p, "ram:PostalTradeAddress/ram:LineOne"),
                "additional_street": t(p, "ram:PostalTradeAddress/ram:LineTwo"),
                "city": t(p, "ram:PostalTradeAddress/ram:CityName"),
                "postal_code": t(p, "ram:PostalTradeAddress/ram:PostcodeCode"),
                "region": t(p, "ram:PostalTradeAddress/ram:CountrySubDivisionName"),
                "country": t(p, "ram:PostalTradeAddress/ram:CountryID"),
            }),
        }
        if uri is not None and uri.text and uri.text.strip():
            out["endpoint"] = {"scheme": uri.get("schemeID"), "id": uri.text}
        c = p.find("ram:DefinedTradeContact", ns)
        if c is not None:
            out["contact"] = _prune({
                "name": t(c, "ram:PersonName"),
                "phone": t(c, "ram:TelephoneUniversalCommunication/ram:CompleteNumber"),
                "email": t(c, "ram:EmailURIUniversalCommunication/ram:URIID"),
            })
        return _prune(out)

    lines = []
    for item in tx.findall("ram:IncludedSupplyChainTradeLineItem", ns) if tx is not None else []:
        qty = item.find("ram:SpecifiedLineTradeDelivery/ram:BilledQuantity", ns)
        line_ac = _sum_ac(item.findall("ram:SpecifiedLineTradeSettlement/ram:SpecifiedTradeAllowanceCharge", ns), t)
        lines.append(_prune({
            **line_ac,
            "id": t(item, "ram:AssociatedDocumentLineDocument/ram:LineID"),
            "note": t(item, "ram:AssociatedDocumentLineDocument/ram:IncludedNote/ram:Content"),
            "name": t(item, "ram:SpecifiedTradeProduct/ram:Name"),
            "description": t(item, "ram:SpecifiedTradeProduct/ram:Description"),
            "seller_item_id": t(item, "ram:SpecifiedTradeProduct/ram:SellerAssignedID"),
            "quantity": qty.text if qty is not None else None,
            "unit_code": qty.get("unitCode") if qty is not None else None,
            "unit_price": t(item, "ram:SpecifiedLineTradeAgreement/ram:NetPriceProductTradePrice/ram:ChargeAmount"),
            "base_quantity": t(item, "ram:SpecifiedLineTradeAgreement/ram:NetPriceProductTradePrice/ram:BasisQuantity"),
            "vat_category": t(item, "ram:SpecifiedLineTradeSettlement/ram:ApplicableTradeTax/ram:CategoryCode"),
            "vat_rate": t(item, "ram:SpecifiedLineTradeSettlement/ram:ApplicableTradeTax/ram:RateApplicablePercent"),
            "line_total": t(item, "ram:SpecifiedLineTradeSettlement/ram:SpecifiedTradeSettlementLineMonetarySummation/ram:LineTotalAmount"),
        }))

    acs = []
    for ac in st.findall("ram:SpecifiedTradeAllowanceCharge", ns) if st is not None else []:
        acs.append(_prune({
            "charge": t(ac, "ram:ChargeIndicator/udt:Indicator") == "true",
            "amount": t(ac, "ram:ActualAmount"),
            "reason": t(ac, "ram:Reason"),
            "reason_code": t(ac, "ram:ReasonCode"),
            "vat_category": t(ac, "ram:CategoryTradeTax/ram:CategoryCode"),
            "vat_rate": t(ac, "ram:CategoryTradeTax/ram:RateApplicablePercent"),
        }))

    reasons = {}
    for tax in st.findall("ram:ApplicableTradeTax", ns) if st is not None else []:
        reason = t(tax, "ram:ExemptionReason") or t(tax, "ram:ExemptionReasonCode")
        if reason:
            reasons[t(tax, "ram:CategoryCode")] = reason

    means = st.find("ram:SpecifiedTradeSettlementPaymentMeans", ns) if st is not None else None
    terms = t(st, "ram:SpecifiedTradePaymentTerms/ram:Description")
    payment = None
    if means is not None or terms:
        payment = _prune({
            "means_code": t(means, "ram:TypeCode"),
            "iban": t(means, "ram:PayeePartyCreditorFinancialAccount/ram:IBANID"),
            "account_name": t(means, "ram:PayeePartyCreditorFinancialAccount/ram:AccountName"),
            "bic": t(means, "ram:PayeeSpecifiedCreditorFinancialInstitution/ram:BICID"),
            "reference": t(st, "ram:PaymentReference"),
            "terms": terms,
        })

    summ = "ram:SpecifiedTradeSettlementHeaderMonetarySummation"
    return _prune({
        "number": t(root, "rsm:ExchangedDocument/ram:ID"),
        "type_code": t(root, "rsm:ExchangedDocument/ram:TypeCode"),
        "issue_date": d(root, "rsm:ExchangedDocument/ram:IssueDateTime/udt:DateTimeString"),
        "due_date": d(st, "ram:SpecifiedTradePaymentTerms/ram:DueDateDateTime/udt:DateTimeString"),
        "delivery_date": d(tx, "ram:ApplicableHeaderTradeDelivery/ram:ActualDeliverySupplyChainEvent/"
                               "ram:OccurrenceDateTime/udt:DateTimeString"),
        "currency": t(st, "ram:InvoiceCurrencyCode"),
        "buyer_reference": t(ag, "ram:BuyerReference"),
        "order_reference": t(ag, "ram:BuyerOrderReferencedDocument/ram:IssuerAssignedID"),
        "preceding_invoice": t(st, "ram:InvoiceReferencedDocument/ram:IssuerAssignedID"),
        "preceding_invoice_date": d(st, "ram:InvoiceReferencedDocument/ram:FormattedIssueDateTime/qdt:DateTimeString"),
        "note": t(root, "rsm:ExchangedDocument/ram:IncludedNote/ram:Content"),
        "seller": party("SellerTradeParty"),
        "buyer": party("BuyerTradeParty"),
        "lines": lines,
        "payment": payment,
        "prepaid_amount": t(st, f"{summ}/ram:TotalPrepaidAmount"),
        "rounding_amount": t(st, f"{summ}/ram:RoundingAmount"),
        "allowances_charges": acs,
        "exemption_reasons": reasons,
        "stated_totals": _prune({
            "line_total": t(st, f"{summ}/ram:LineTotalAmount"),
            "tax_total": t(st, f"{summ}/ram:TaxTotalAmount"),
            "tax_inclusive": t(st, f"{summ}/ram:GrandTotalAmount"),
            "payable": t(st, f"{summ}/ram:DuePayableAmount"),
        }),
        "customization_id": t(root, "rsm:ExchangedDocumentContext/ram:GuidelineSpecifiedDocumentContextParameter/ram:ID"),
    })


def _sum_ac(elements, t) -> dict:
    from decimal import Decimal

    out: dict = {}
    for kind, flag in (("allowance", "false"), ("charge", "true")):
        items = [e for e in elements if t(e, "ram:ChargeIndicator/udt:Indicator") == flag]
        if items:
            out[f"{kind}_amount"] = str(sum(Decimal(t(e, "ram:ActualAmount") or "0") for e in items))
            reasons = [t(e, "ram:Reason") or t(e, "ram:ReasonCode") for e in items]
            out[f"{kind}_reason"] = "; ".join(r for r in reasons if r) or None
    return out


def _prune(d: dict) -> dict:
    return {k: v for k, v in d.items() if v not in (None, "", {}, [])}
