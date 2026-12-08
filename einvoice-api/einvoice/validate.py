"""Fast business-rule checks with messages a non-specialist understands.

Codes follow EN 16931 (BR-*), Peppol (PEPPOL-*) and XRechnung (BR-DE-*) where a rule
matches one of theirs; ID-* codes are this service's identifier checks.
The official Schematron rules (official.py) remain the final word.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from decimal import Decimal

from .formats import FORMATS
from .identifiers import EAS, check_iban, check_scheme_id, check_vat
from .model import VAT_CATEGORIES, Invoice, Party

ERROR = "error"
WARNING = "warning"


@dataclass
class Issue:
    code: str
    severity: str
    path: str
    message: str
    source: str = "einvoice"

    def to_dict(self) -> dict:
        return asdict(self)


def has_errors(issues: list[Issue]) -> bool:
    return any(i.severity == ERROR for i in issues)


def validate(inv: Invoice, fmt: str | None = None) -> list[Issue]:
    out: list[Issue] = []

    def err(code: str, path: str, msg: str) -> None:
        out.append(Issue(code, ERROR, path, msg))

    def warn(code: str, path: str, msg: str) -> None:
        out.append(Issue(code, WARNING, path, msg))

    if not re.fullmatch(r"[A-Z]{3}", inv.currency):
        err("BR-CL-04", "currency", "Currency must be an ISO 4217 code such as EUR, USD, GBP.")
    if inv.type_code not in ("380", "381", "383", "384", "386", "389", "751"):
        warn("BR-CL-01", "type_code", f"Unusual document type code '{inv.type_code}'.")

    for role, party in (("seller", inv.seller), ("buyer", inv.buyer)):
        _party(party, role, err, warn)

    categories = {line.vat_category for line in inv.lines} | {ac.vat_category for ac in inv.allowances_charges}
    for i, line in enumerate(inv.lines):
        p = f"lines[{i}]"
        if line.vat_category not in VAT_CATEGORIES:
            err("BR-CL-18", f"{p}.vat_category", f"Unknown VAT category '{line.vat_category}'. Use one of: "
                + ", ".join(VAT_CATEGORIES) + ".")
        if line.unit_price < 0:
            err("BR-27", f"{p}.unit_price", "Unit price cannot be negative; use a negative quantity instead.")
        if line.base_quantity is not None and line.base_quantity <= 0:
            err("BR-DEC", f"{p}.base_quantity", "Base quantity must be positive.")
        if not re.fullmatch(r"[A-Z0-9]{2,3}", line.unit_code):
            err("BR-CL-23", f"{p}.unit_code", "Unit code must be a UN/ECE Rec 20 code such as C62 (piece), "
                "HUR (hour), DAY, KGM, MTR, LTR.")
        cat, rate = line.vat_category, line.vat_rate
        if cat == "O":
            if rate not in (None, Decimal(0)):
                err("BR-O-05", f"{p}.vat_rate", "Lines not subject to VAT (O) must not have a VAT rate.")
        elif rate is None:
            err("BR-CO-04", f"{p}.vat_rate", "VAT rate is required (use 0 for zero-rated or exempt lines).")
        elif cat == "S" and rate <= 0:
            err("BR-S-05", f"{p}.vat_rate", "Standard-rated lines (S) need a VAT rate above 0.")
        elif cat in ("Z", "E", "AE", "K", "G") and rate != 0:
            err(f"BR-{ 'IC' if cat == 'K' else cat}-05", f"{p}.vat_rate",
                f"Lines in category {cat} ({VAT_CATEGORIES[cat][0]}) must have VAT rate 0.")
        elif rate < 0 or rate > 100:
            err("BR-CO-04", f"{p}.vat_rate", "VAT rate must be between 0 and 100.")

    for i, ac in enumerate(inv.allowances_charges):
        p = f"allowances_charges[{i}]"
        kind = "charge" if ac.charge else "allowance"
        if not (ac.reason or ac.reason_code):
            err("BR-38" if ac.charge else "BR-33", f"{p}.reason", f"Document {kind} needs a reason, e.g. "
                + ("\"Shipping\"." if ac.charge else "\"Loyalty discount\"."))
        if ac.vat_category != "O" and ac.vat_rate is None:
            err("BR-37" if ac.charge else "BR-32", f"{p}.vat_rate", f"Document {kind} needs a VAT rate.")
        categories_ac = ac.vat_category
        if categories_ac not in VAT_CATEGORIES:
            err("BR-CL-18", f"{p}.vat_category", f"Unknown VAT category '{categories_ac}'.")

    seller_vat = inv.seller.vat_id
    if categories & {"S", "Z", "E", "AE", "K", "G", "L", "M", "B"} and not seller_vat:
        err("BR-S-02", "seller.vat_id", "Seller VAT number is required when VAT is charged or a VAT "
            "exemption is applied.")
    if "AE" in categories and not (inv.buyer.vat_id or inv.buyer.legal_id):
        err("BR-AE-02", "buyer.vat_id", "Reverse charge needs the buyer's VAT number.")
    if "K" in categories:
        if not inv.buyer.vat_id:
            err("BR-IC-02", "buyer.vat_id", "Intra-community supply needs the buyer's VAT number.")
        if not inv.delivery_date:
            err("BR-IC-11", "delivery_date", "Intra-community supply needs the delivery date.")
    if "E" in categories and "E" not in inv.exemption_reasons:
        err("BR-E-10", "exemption_reasons.E", "Exempt lines need the legal reason, e.g. "
            "{\"E\": \"Exempt under Article 132 of Directive 2006/112/EC\"}.")
    if "O" in categories:
        if categories != {"O"}:
            err("BR-O-11", "lines", "An invoice with lines not subject to VAT (O) cannot contain other VAT "
                "categories.")
        if seller_vat or inv.buyer.vat_id:
            err("BR-O-02", "seller.vat_id", "Invoices not subject to VAT (O) must not carry VAT numbers.")

    totals = inv.totals()
    if not inv.is_credit_note and totals.payable > 0 and not inv.due_date and not (inv.payment and inv.payment.terms):
        err("BR-CO-25", "due_date", "An invoice with an amount due needs a due date or payment terms.")
    if inv.due_date and inv.due_date < inv.issue_date:
        warn("DATE-01", "due_date", "Due date is before the issue date.")
    if inv.prepaid_amount > totals.tax_inclusive:
        warn("AMT-01", "prepaid_amount", "Prepaid amount is larger than the invoice total.")
    if inv.is_credit_note and not inv.preceding_invoice:
        warn("BR-55", "preceding_invoice", "A credit note should reference the invoice it corrects.")

    pay = inv.payment
    if pay:
        if pay.means_code in ("30", "58") and not pay.iban:
            err("BR-61", "payment.iban", "Credit transfer needs the account number (IBAN).")
        if pay.iban and pay.iban[:2].isalpha() and pay.iban[2:4].isdigit():
            problem = check_iban(pay.iban)
            if problem:
                err("ID-IBAN", "payment.iban", problem + ".")
        if pay.bic and not re.fullmatch(r"[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?", pay.bic):
            err("ID-BIC", "payment.bic", "BIC must be 8 or 11 characters, e.g. GEBABEBB.")

    if fmt:
        _format_rules(inv, fmt, err, warn)
    return out


def _party(party: Party, role: str, err, warn) -> None:
    country = party.address.country
    if not re.fullmatch(r"[A-Z]{2}", country or ""):
        err("BR-09" if role == "seller" else "BR-11", f"{role}.address.country",
            "Country must be an ISO 3166 two-letter code such as BE, DE, US.")
    if party.vat_id:
        problem = check_vat(party.vat_id)
        if problem:
            err("BR-CO-09" if "prefix" in problem else "ID-VAT", f"{role}.vat_id", f"VAT number {problem}.")
        elif country and party.vat_id[:2] not in (country, "EL" if country == "GR" else country):
            warn("ID-VAT-COUNTRY", f"{role}.vat_id", f"VAT prefix {party.vat_id[:2]} differs from the "
                 f"address country {country}.")
    if party.legal_id and party.legal_id_scheme:
        problem = check_scheme_id(party.legal_id_scheme, party.legal_id)
        if problem:
            err("ID-LEGAL", f"{role}.legal_id", problem + ".")
    if party.endpoint:
        problem = check_scheme_id(party.endpoint.scheme, party.endpoint.id)
        if problem:
            (warn if "not a known" in problem else err)("ID-ENDPOINT", f"{role}.endpoint", problem + ".")
    if party.contact and party.contact.email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", party.contact.email):
        err("ID-EMAIL", f"{role}.contact.email", "E-mail address looks wrong.")


def _format_rules(inv: Invoice, fmt: str, err, warn) -> None:
    if fmt not in FORMATS:
        err("FORMAT", "format", f"Unknown format '{fmt}'. Use one of: {', '.join(FORMATS)}.")
        return
    if fmt == "peppol-bis-3" or fmt.startswith("xrechnung"):
        for role, party in (("seller", inv.seller), ("buyer", inv.buyer)):
            if party.endpoint and fmt == "peppol-bis-3" and not party.endpoint.scheme.isdigit():
                err("PEPPOL-EN16931-CL008", f"{role}.endpoint.scheme", f"Scheme '{party.endpoint.scheme}' "
                    "(e-mail, AS2...) is not allowed on Peppol; use a registry or VAT scheme such as 0208, 9930.")
            if not party.endpoint:
                code = "PEPPOL-EN16931-R020" if role == "seller" else "PEPPOL-EN16931-R010"
                err(code, f"{role}.endpoint", f"The {role}'s electronic address (Peppol id) is required, e.g. "
                    "{\"scheme\": \"0208\", \"id\": \"0123456749\"}. Known schemes: "
                    + ", ".join(list(EAS)[:6]) + "…")
    if fmt == "peppol-bis-3" and not (inv.buyer_reference or inv.order_reference):
        err("PEPPOL-EN16931-R003", "buyer_reference", "Peppol needs a buyer reference or an order reference.")
    if fmt.startswith("xrechnung"):
        if not inv.buyer_reference:
            err("BR-DE-15", "buyer_reference", "XRechnung needs the buyer reference (Leitweg-ID for public "
                "buyers).")
        c = inv.seller.contact
        if not (c and c.name):
            err("BR-DE-5", "seller.contact.name", "XRechnung needs a seller contact name.")
        if not (c and c.phone):
            err("BR-DE-6", "seller.contact.phone", "XRechnung needs a seller contact phone number.")
        if not (c and c.email):
            err("BR-DE-7", "seller.contact.email", "XRechnung needs a seller contact e-mail.")
        for role, party, codes in (("seller", inv.seller, ("BR-DE-3", "BR-DE-4")),
                                   ("buyer", inv.buyer, ("BR-DE-8", "BR-DE-9"))):
            if not party.address.city:
                err(codes[0], f"{role}.address.city", "XRechnung needs the city.")
            if not party.address.postal_code:
                err(codes[1], f"{role}.address.postal_code", "XRechnung needs the postal code.")
        if not inv.payment:
            err("BR-DE-1", "payment", "XRechnung needs payment instructions.")
