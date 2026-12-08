"""Run the official validation artefacts: XML Schemas plus the EN 16931 and Peppol Schematron rules.

The artefacts are downloaded once with `python -m einvoice fetch-rules` (see rules.py) into
EINVOICE_RULES_DIR (default ~/.cache/einvoice/rules). When they are missing, official checks
are reported as unavailable instead of failing the request.
"""
from __future__ import annotations

import os
import re
import threading
from functools import lru_cache
from pathlib import Path

from lxml import etree

from .validate import ERROR, WARNING, Issue

SVRL = "http://purl.oclc.org/dsdl/svrl"

# rule set -> (file inside the rules dir, human name)
RULE_SETS = {
    "en16931-ubl": ("en16931/EN16931-UBL-validation.xslt", "EN 16931 (UBL)"),
    "en16931-cii": ("en16931/EN16931-CII-validation.xslt", "EN 16931 (CII)"),
    "peppol-ubl": ("peppol/PEPPOL-EN16931-UBL.xslt", "Peppol BIS 3.0 (UBL)"),
    "peppol-cii": ("peppol/PEPPOL-EN16931-CII.xslt", "Peppol BIS 3.0 (CII)"),
}
SCHEMAS = {
    "ubl-invoice": "xsd/ubl/maindoc/UBL-Invoice-2.1.xsd",
    "ubl-creditnote": "xsd/ubl/maindoc/UBL-CreditNote-2.1.xsd",
    "cii": "xsd/cii/CrossIndustryInvoice_100pD16B.xsd",
}


def rules_dir() -> Path:
    return Path(os.environ.get("EINVOICE_RULES_DIR", Path.home() / ".cache" / "einvoice" / "rules"))


def available() -> dict[str, bool]:
    base = rules_dir()
    out = {k: (base / f).exists() for k, (f, _) in RULE_SETS.items()}
    out.update({k: (base / f).exists() for k, f in SCHEMAS.items()})
    return out


_lock = threading.Lock()


@lru_cache(maxsize=None)
def _processor():
    from saxonche import PySaxonProcessor

    return PySaxonProcessor(license=False)


@lru_cache(maxsize=None)
def _executable(path: str):
    return _processor().new_xslt30_processor().compile_stylesheet(stylesheet_file=path)


@lru_cache(maxsize=None)
def _schema(path: str) -> etree.XMLSchema:
    return etree.XMLSchema(etree.parse(path))


def schema_check(xml: bytes, root: etree._Element) -> list[Issue] | None:
    ns = etree.QName(root).namespace or ""
    local = etree.QName(root).localname
    key = {"Invoice": "ubl-invoice", "CreditNote": "ubl-creditnote"}.get(local) if "ubl" in ns else (
        "cii" if local == "CrossIndustryInvoice" else None)
    if not key:
        return None
    path = rules_dir() / SCHEMAS[key]
    if not path.exists():
        return None
    schema = _schema(str(path))
    with _lock:
        ok = schema.validate(root)
        errors = list(schema.error_log)
    if ok:
        return []
    return [Issue("XSD", ERROR, f"line {e.line}", e.message, source="xml-schema") for e in errors[:50]]


def run_rules(xml: bytes, rule_sets: tuple[str, ...]) -> tuple[list[Issue], list[str], list[str]]:
    """Returns (issues, rule sets run, rule sets missing)."""
    issues: list[Issue] = []
    ran, missing = [], []
    for key in rule_sets:
        rel, name = RULE_SETS[key]
        path = rules_dir() / rel
        if not path.exists():
            missing.append(key)
            continue
        with _lock:  # the Saxon processor is not thread-safe
            proc = _processor()
            node = proc.parse_xml(xml_text=xml.decode("utf-8"))
            report = _executable(str(path)).transform_to_string(xdm_node=node)
        ran.append(key)
        issues.extend(_svrl(report, name))
    return issues, ran, missing


def _short_path(location: str) -> str:
    """/Q{urn:...}Invoice[1]/Q{urn:...}AccountingSupplierParty[1] -> Invoice/AccountingSupplierParty"""
    path = re.sub(r"Q\{[^}]*\}|\w+:", "", location)
    return re.sub(r"\[1\]", "", path).strip("/")


def _svrl(report: str, source: str) -> list[Issue]:
    tree = etree.fromstring(report.encode("utf-8"))
    out = []
    for fa in tree.iter(f"{{{SVRL}}}failed-assert", f"{{{SVRL}}}successful-report"):
        flag = (fa.get("flag") or fa.get("role") or "fatal").lower()
        text_el = fa.find(f"{{{SVRL}}}text")
        text = " ".join((text_el.text or "").split()) if text_el is not None else ""
        out.append(Issue(
            fa.get("id") or "SCH",
            WARNING if flag in ("warning", "information", "info") else ERROR,
            _short_path(fa.get("location") or ""),
            text,
            source=source,
        ))
    return out
