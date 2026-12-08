"""Canonical invoice model (a practical subset of EN 16931) and the totals it implies.

Everything that goes out (UBL, CII) is generated from this model, and everything
that comes in (UBL, CII) is parsed back into it. Amounts are Decimal, never float.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

TWO = Decimal("0.01")

INVOICE = "380"
CREDIT_NOTE = "381"

# VAT category codes of EN 16931 (UNCL5305 subset) and the exemption code used by default.
VAT_CATEGORIES = {
    "S": ("Standard rate", None),
    "Z": ("Zero rated", None),
    "E": ("Exempt from VAT", None),  # the reason must come from the user
    "AE": ("Reverse charge", ("VATEX-EU-AE", "Reverse charge")),
    "K": ("Intra-community supply", ("VATEX-EU-IC", "Intra-community supply")),
    "G": ("Export outside the EU", ("VATEX-EU-G", "Export outside the EU")),
    "O": ("Not subject to VAT", ("VATEX-EU-O", "Not subject to VAT")),
    "B": ("Transferred VAT (Italy split payment)", None),
    "L": ("Canary Islands IGIC", None),
    "M": ("Ceuta and Melilla IPSI", None),
}


class ModelError(ValueError):
    """The JSON could not be turned into an invoice at all (wrong types, missing objects)."""


def money(value: Decimal) -> Decimal:
    return value.quantize(TWO, rounding=ROUND_HALF_UP)


def dec(value: Any, path: str) -> Decimal:
    if isinstance(value, float):
        # floats lose cents; accept them but go through their shortest repr
        value = repr(value)
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ModelError(f"{path}: '{value}' is not a number") from None


def fmt(value: Decimal) -> str:
    """Plain decimal text without exponent and without needless trailing zeros (keeps 2 for money)."""
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def fmt_money(value: Decimal) -> str:
    return format(money(value), "f")


def parse_date(value: Any, path: str) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ModelError(f"{path}: '{value}' is not a date (YYYY-MM-DD)") from None


@dataclass
class Address:
    country: str = ""
    street: str | None = None
    additional_street: str | None = None
    city: str | None = None
    postal_code: str | None = None
    region: str | None = None


@dataclass
class Contact:
    name: str | None = None
    phone: str | None = None
    email: str | None = None


@dataclass
class Endpoint:
    """Electronic address (Peppol participant id): EAS scheme code + identifier."""

    scheme: str
    id: str


@dataclass
class Party:
    name: str
    address: Address
    vat_id: str | None = None
    legal_id: str | None = None
    legal_id_scheme: str | None = None
    trading_name: str | None = None
    endpoint: Endpoint | None = None
    contact: Contact | None = None


@dataclass
class Line:
    id: str
    name: str
    quantity: Decimal
    unit_price: Decimal
    vat_category: str = "S"
    vat_rate: Decimal | None = None
    unit_code: str = "C62"
    description: str | None = None
    seller_item_id: str | None = None
    base_quantity: Decimal | None = None
    note: str | None = None
    allowance_amount: Decimal | None = None  # line discount (BG-27)
    allowance_reason: str | None = None
    charge_amount: Decimal | None = None  # line surcharge (BG-28)
    charge_reason: str | None = None
    stated_net: Decimal | None = None  # set when reading a received invoice: the amount the sender wrote

    @property
    def net_amount(self) -> Decimal:
        return self.calculated_net if self.stated_net is None else self.stated_net

    @property
    def calculated_net(self) -> Decimal:
        price = self.unit_price
        if self.base_quantity not in (None, Decimal(0)):
            price = price / self.base_quantity
        return money(self.quantity * price - (self.allowance_amount or 0) + (self.charge_amount or 0))


@dataclass
class AllowanceCharge:
    """Document-level discount (charge=False, BG-20) or surcharge such as shipping (charge=True, BG-21)."""

    amount: Decimal
    charge: bool = False
    reason: str | None = None
    reason_code: str | None = None
    vat_category: str = "S"
    vat_rate: Decimal | None = None

    @property
    def signed(self) -> Decimal:
        return self.amount if self.charge else -self.amount


@dataclass
class Payment:
    means_code: str | None = "30"  # 30 credit transfer, 58 SEPA credit transfer, 49 direct debit, 48 card...
    iban: str | None = None
    bic: str | None = None
    account_name: str | None = None
    reference: str | None = None  # remittance information
    terms: str | None = None


@dataclass
class TaxBreakdown:
    category: str
    rate: Decimal | None
    taxable_amount: Decimal
    tax_amount: Decimal
    exemption_code: str | None = None
    exemption_reason: str | None = None


@dataclass
class Totals:
    line_total: Decimal
    allowance_total: Decimal
    charge_total: Decimal
    tax_exclusive: Decimal
    tax_total: Decimal
    tax_inclusive: Decimal
    prepaid: Decimal
    rounding: Decimal
    payable: Decimal
    breakdown: list[TaxBreakdown]


@dataclass
class Invoice:
    number: str
    issue_date: date
    seller: Party
    buyer: Party
    lines: list[Line]
    currency: str = "EUR"
    type_code: str = INVOICE
    due_date: date | None = None
    delivery_date: date | None = None
    buyer_reference: str | None = None
    order_reference: str | None = None
    preceding_invoice: str | None = None
    preceding_invoice_date: date | None = None
    note: str | None = None
    payment: Payment | None = None
    prepaid_amount: Decimal = Decimal("0")
    rounding_amount: Decimal = Decimal("0")
    allowances_charges: list[AllowanceCharge] = field(default_factory=list)
    exemption_reasons: dict[str, str] = field(default_factory=dict)

    @property
    def is_credit_note(self) -> bool:
        return self.type_code == CREDIT_NOTE

    def totals(self) -> Totals:
        groups: dict[tuple[str, Decimal | None], Decimal] = {}
        for line in self.lines:
            rate = None if line.vat_category == "O" else (line.vat_rate or Decimal(0))
            key = (line.vat_category, rate)
            groups[key] = groups.get(key, Decimal(0)) + line.net_amount
        for ac in self.allowances_charges:
            rate = None if ac.vat_category == "O" else (ac.vat_rate or Decimal(0))
            key = (ac.vat_category, rate)
            groups[key] = groups.get(key, Decimal(0)) + money(ac.signed)
        breakdown = []
        for (cat, rate), taxable in groups.items():
            tax = money(taxable * (rate or Decimal(0)) / 100)
            code, reason = None, None
            if cat in self.exemption_reasons:
                reason = self.exemption_reasons[cat]
            default = VAT_CATEGORIES.get(cat, (None, None))[1]
            if default:
                code = default[0]
                reason = reason or default[1]
            breakdown.append(TaxBreakdown(cat, rate, money(taxable), tax, code, reason))
        line_total = money(sum((l.net_amount for l in self.lines), Decimal(0)))
        allowances = money(sum((ac.amount for ac in self.allowances_charges if not ac.charge), Decimal(0)))
        charges = money(sum((ac.amount for ac in self.allowances_charges if ac.charge), Decimal(0)))
        exclusive = line_total - allowances + charges
        tax_total = money(sum((b.tax_amount for b in breakdown), Decimal(0)))
        inclusive = exclusive + tax_total
        prepaid = money(self.prepaid_amount)
        rounding = money(self.rounding_amount)
        return Totals(line_total, allowances, charges, exclusive, tax_total, inclusive, prepaid, rounding,
                      inclusive - prepaid + rounding, breakdown)

    # ------------------------------------------------------------------ JSON
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Invoice":
        if not isinstance(data, dict):
            raise ModelError("invoice: expected a JSON object")

        def req(obj: dict, key: str, path: str) -> Any:
            if not isinstance(obj, dict):
                raise ModelError(f"{path}: expected an object")
            value = obj.get(key)
            if value in (None, ""):
                raise ModelError(f"{path}.{key}: required")
            return value

        def party(obj: Any, path: str) -> Party:
            if not isinstance(obj, dict):
                raise ModelError(f"{path}: expected an object")
            addr = obj.get("address") or {}
            if not isinstance(addr, dict):
                raise ModelError(f"{path}.address: expected an object")
            ep = obj.get("endpoint")
            if ep is not None and not isinstance(ep, dict):
                raise ModelError(f"{path}.endpoint: expected an object with scheme and id")
            contact = obj.get("contact")
            return Party(
                name=str(req(obj, "name", path)),
                address=Address(
                    country=str(addr.get("country", "")).upper(),
                    street=addr.get("street"),
                    additional_street=addr.get("additional_street"),
                    city=addr.get("city"),
                    postal_code=None if addr.get("postal_code") is None else str(addr.get("postal_code")),
                    region=addr.get("region"),
                ),
                vat_id=_clean_id(obj.get("vat_id")),
                legal_id=_clean_str(obj.get("legal_id")),
                legal_id_scheme=_clean_str(obj.get("legal_id_scheme")),
                trading_name=obj.get("trading_name"),
                endpoint=Endpoint(str(req(ep, "scheme", f"{path}.endpoint")), str(req(ep, "id", f"{path}.endpoint")))
                if ep
                else None,
                contact=Contact(**{k: contact.get(k) for k in ("name", "phone", "email")})
                if isinstance(contact, dict)
                else None,
            )

        raw_lines = data.get("lines")
        if not isinstance(raw_lines, list) or not raw_lines:
            raise ModelError("lines: at least one line is required")
        lines = []
        for i, ln in enumerate(raw_lines, start=1):
            p = f"lines[{i - 1}]"
            if not isinstance(ln, dict):
                raise ModelError(f"{p}: expected an object")
            cat = str(ln.get("vat_category", "S")).upper()
            rate = ln.get("vat_rate")
            lines.append(
                Line(
                    id=str(ln.get("id", i)),
                    name=str(req(ln, "name", p)),
                    quantity=dec(req(ln, "quantity", p), f"{p}.quantity"),
                    unit_price=dec(req(ln, "unit_price", p), f"{p}.unit_price"),
                    vat_category=cat,
                    vat_rate=None if rate is None else dec(rate, f"{p}.vat_rate"),
                    unit_code=str(ln.get("unit_code", "C62")),
                    description=ln.get("description"),
                    seller_item_id=_clean_str(ln.get("seller_item_id")),
                    base_quantity=None if ln.get("base_quantity") is None else dec(ln["base_quantity"], f"{p}.base_quantity"),
                    note=ln.get("note"),
                    allowance_amount=_opt_dec(ln.get("allowance_amount"), f"{p}.allowance_amount"),
                    allowance_reason=ln.get("allowance_reason"),
                    charge_amount=_opt_dec(ln.get("charge_amount"), f"{p}.charge_amount"),
                    charge_reason=ln.get("charge_reason"),
                )
            )

        acs = []
        raw_acs = data.get("allowances_charges") or []
        if not isinstance(raw_acs, list):
            raise ModelError("allowances_charges: expected a list")
        for i, ac in enumerate(raw_acs):
            p = f"allowances_charges[{i}]"
            if not isinstance(ac, dict):
                raise ModelError(f"{p}: expected an object")
            acs.append(AllowanceCharge(
                amount=dec(req(ac, "amount", p), f"{p}.amount"),
                charge=bool(ac.get("charge", False)),
                reason=ac.get("reason"),
                reason_code=_clean_str(ac.get("reason_code")),
                vat_category=str(ac.get("vat_category", "S")).upper(),
                vat_rate=_opt_dec(ac.get("vat_rate"), f"{p}.vat_rate"),
            ))

        pay = data.get("payment")
        if pay is not None and not isinstance(pay, dict):
            raise ModelError("payment: expected an object")
        type_code = str(data.get("type_code", INVOICE))
        if data.get("type") == "credit_note":
            type_code = CREDIT_NOTE
        reasons = data.get("exemption_reasons") or {}
        if not isinstance(reasons, dict):
            raise ModelError("exemption_reasons: expected an object like {\"E\": \"reason\"}")
        return cls(
            number=str(req(data, "number", "invoice")),
            issue_date=parse_date(req(data, "issue_date", "invoice"), "issue_date"),  # type: ignore[arg-type]
            seller=party(data.get("seller"), "seller"),
            buyer=party(data.get("buyer"), "buyer"),
            lines=lines,
            currency=str(data.get("currency", "EUR")).upper(),
            type_code=type_code,
            due_date=parse_date(data.get("due_date"), "due_date"),
            delivery_date=parse_date(data.get("delivery_date"), "delivery_date"),
            buyer_reference=_clean_str(data.get("buyer_reference")),
            order_reference=_clean_str(data.get("order_reference")),
            preceding_invoice=_clean_str(data.get("preceding_invoice")),
            preceding_invoice_date=parse_date(data.get("preceding_invoice_date"), "preceding_invoice_date"),
            note=data.get("note"),
            payment=Payment(
                means_code=str(pay["means_code"]) if pay.get("means_code") else ("30" if pay.get("iban") else None),
                iban=_clean_id(pay.get("iban")),
                bic=_clean_id(pay.get("bic")),
                account_name=pay.get("account_name"),
                reference=pay.get("reference"),
                terms=pay.get("terms"),
            )
            if pay
            else None,
            prepaid_amount=dec(data.get("prepaid_amount", 0), "prepaid_amount"),
            rounding_amount=dec(data.get("rounding_amount", 0), "rounding_amount"),
            allowances_charges=acs,
            exemption_reasons={str(k).upper(): str(v) for k, v in reasons.items()},
        )

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(asdict(self))


def totals_to_dict(t: Totals) -> dict[str, Any]:
    return _jsonable(asdict(t))


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items() if v is not None and v != {}}
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, Decimal):
        return fmt(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def _opt_dec(value: Any, path: str) -> Decimal | None:
    return None if value in (None, "") else dec(value, path)


def _clean_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _clean_id(value: Any) -> str | None:
    text = _clean_str(value)
    return text.replace(" ", "").replace(".", "").replace("-", "").upper() if text else None
