"""The three things customers pay for: convert, validate, and check a received e-invoice."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from lxml import etree

from . import official
from .cii import from_cii, to_cii
from .formats import FORMATS, recommended_format
from .model import Invoice, ModelError, totals_to_dict
from .ubl import from_ubl, to_ubl
from .validate import ERROR, WARNING, Issue, has_errors, validate


ZERO_DECIMAL_CURRENCIES = {"HUF", "JPY", "KRW", "ISK", "CLP", "VND", "XAF", "XOF", "PYG", "UGX"}


def _report(issues: list[Issue], extra: dict[str, Any] | None = None) -> dict[str, Any]:
    out = {
        "valid": not has_errors(issues),
        "errors": sum(1 for i in issues if i.severity == ERROR),
        "warnings": sum(1 for i in issues if i.severity == WARNING),
        "issues": [i.to_dict() for i in issues],
    }
    if extra:
        out.update(extra)
    return out


def load(data: dict[str, Any]) -> tuple[Invoice | None, list[Issue]]:
    try:
        return Invoice.from_dict(data), []
    except ModelError as exc:
        path, _, msg = str(exc).partition(": ")
        return None, [Issue("INPUT", ERROR, path, msg or str(exc))]


def render(inv: Invoice, fmt: str) -> bytes:
    return (to_ubl if FORMATS[fmt].syntax == "ubl" else to_cii)(inv, fmt)


def convert(data: dict[str, Any], fmt: str | None = None, official_check: bool = True) -> dict[str, Any]:
    """JSON -> e-invoice XML. The XML is returned only when there are no errors."""
    inv, issues = load(data)
    if inv is None:
        return _report(issues)
    fmt = fmt or recommended_format(inv.seller.address.country, inv.buyer.address.country)
    issues = validate(inv, fmt)
    if fmt not in FORMATS:
        return _report(issues)
    if has_errors(issues):
        return _report(issues, {"format": fmt, "totals": totals_to_dict(inv.totals())})
    xml = render(inv, fmt)
    extra: dict[str, Any] = {"format": fmt, "totals": totals_to_dict(inv.totals())}
    if official_check:
        off, info = _official(xml, FORMATS[fmt].official_rules)
        issues += off
        extra["official"] = info
    report = _report(issues, extra)
    if report["valid"]:
        report["xml"] = xml.decode("utf-8")
    return report


def validate_json(data: dict[str, Any], fmt: str | None = None) -> dict[str, Any]:
    inv, issues = load(data)
    if inv is None:
        return _report(issues)
    return _report(validate(inv, fmt), {"totals": totals_to_dict(inv.totals())})


def check_xml(xml: bytes, official_check: bool = True) -> dict[str, Any]:
    """Received an e-invoice? Detect its format, read it, and tell what is wrong with it."""
    try:
        root = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    except etree.XMLSyntaxError as exc:
        return _report([Issue("XML", ERROR, "", f"Not well-formed XML: {exc}")])

    local = etree.QName(root).localname
    ns = etree.QName(root).namespace or ""
    if local in ("Invoice", "CreditNote") and "ubl" in ns:
        syntax, data = "ubl", from_ubl(root)
    elif local == "CrossIndustryInvoice":
        syntax, data = "cii", from_cii(root)
    else:
        return _report([Issue("FORMAT", ERROR, "", f"Unsupported document <{local}>: expected a UBL Invoice/"
                                                    "CreditNote or a CII CrossIndustryInvoice.")])

    detected = _detect_format(syntax, data.get("customization_id", ""))
    stated = data.pop("stated_totals", {})
    data.pop("customization_id", None)
    extra: dict[str, Any] = {"syntax": syntax, "format": detected, "invoice": data}

    issues: list[Issue] = []
    inv, load_issues = load(data)
    issues += load_issues
    if inv is not None:
        for raw, line in zip(data.get("lines", []), inv.lines):
            if raw.get("line_total") not in (None, ""):
                try:
                    line.stated_net = Decimal(raw["line_total"])
                except InvalidOperation:
                    pass
        issues += [i for i in validate(inv, detected) if i.code != "FORMAT"]
        issues += _compare_totals(inv, stated, data.get("lines", []))
        extra["totals"] = totals_to_dict(inv.totals())
    if official_check:
        rule_sets = FORMATS[detected].official_rules if detected in FORMATS else (
            ("en16931-ubl",) if syntax == "ubl" else ("en16931-cii",))
        off, info = _official(xml, rule_sets, root)
        if info["rules_run"]:
            # The official rules decide whether the document is valid. Our own checks stay in the
            # report as advice: a mistyped VAT number or IBAN can sit in a formally valid invoice.
            for i in issues:
                if i.source == "einvoice" and i.code not in ("INPUT",):
                    i.severity = WARNING
        issues += off
        extra["official"] = info
    return _report(_dedupe(issues), extra)


def _detect_format(syntax: str, customization: str) -> str | None:
    if "peppol.eu:2017:poacc:billing:3.0" in customization and syntax == "ubl":
        return "peppol-bis-3"
    if "xrechnung" in customization:
        return f"xrechnung-{syntax}"
    if customization.startswith("urn:cen.eu:en16931:2017"):
        return "factur-x" if syntax == "cii" else "en16931-ubl"
    return None


def _compare_totals(inv: Invoice, stated: dict, raw_lines: list[dict]) -> list[Issue]:
    """Recalculate the invoice and flag every amount the sender got wrong."""
    issues = []
    totals = inv.totals()
    expected = {"line_total": totals.line_total, "tax_total": totals.tax_total,
                "tax_inclusive": totals.tax_inclusive, "payable": totals.payable}
    labels = {"line_total": "Sum of lines", "tax_total": "VAT total", "tax_inclusive": "Total with VAT",
              "payable": "Amount due"}
    # currencies without minor units (HUF, JPY...) are often rounded to whole units per VAT group
    tolerance = Decimal("1") if inv.currency in ZERO_DECIMAL_CURRENCIES else Decimal("0.01")
    for key, value in stated.items():
        try:
            got = Decimal(value)
        except InvalidOperation:
            continue
        if abs(got - expected[key]) > tolerance:
            issues.append(Issue("CALC-" + key.upper(), ERROR, key,
                                f"{labels[key]} on the invoice is {got}, but the lines add up to {expected[key]}."))
    for i, line in enumerate(inv.lines):
        if line.stated_net is not None and abs(line.stated_net - line.calculated_net) > Decimal("0.02"):
            issues.append(Issue("CALC-LINE", WARNING, f"lines[{i}]",
                                f"Line {line.id} says {line.stated_net}, but quantity × price is "
                                f"{line.calculated_net} (Peppol rule R120 rejects this)."))
    return issues


def _official(xml: bytes, rule_sets: tuple[str, ...], root=None) -> tuple[list[Issue], dict]:
    if root is None:
        root = etree.fromstring(xml)
    issues: list[Issue] = []
    schema = official.schema_check(xml, root)
    if schema:
        issues += schema
    rule_issues, ran, missing = official.run_rules(xml, rule_sets)
    issues += rule_issues
    return issues, {"schema_checked": schema is not None, "rules_run": ran, "rules_missing": missing}


def _dedupe(issues: list[Issue]) -> list[Issue]:
    seen, out = set(), []
    for i in issues:
        key = (i.code, i.path, i.message)
        if key not in seen:
            seen.add(key)
            out.append(i)
    return out
