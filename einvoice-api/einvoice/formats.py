"""Output formats and which countries use them."""
from __future__ import annotations

from dataclasses import dataclass

PEPPOL_PROFILE = "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0"


@dataclass(frozen=True)
class Format:
    key: str
    name: str
    syntax: str  # "ubl" or "cii"
    customization: str  # UBL CustomizationID / CII guideline id
    profile: str | None
    official_rules: tuple[str, ...]  # rule sets from official.py that apply
    note: str = ""


FORMATS: dict[str, Format] = {
    f.key: f
    for f in (
        Format(
            "peppol-bis-3",
            "Peppol BIS Billing 3.0 (UBL)",
            "ubl",
            "urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0",
            PEPPOL_PROFILE,
            ("en16931-ubl", "peppol-ubl"),
            "Sent over the Peppol network through an access point.",
        ),
        Format(
            "xrechnung-ubl",
            "XRechnung 3.0 (UBL)",
            "ubl",
            "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0",
            PEPPOL_PROFILE,
            ("en16931-ubl",),
            "German CIUS. Official check here covers EN 16931; the national KoSIT rules are checked by this "
            "service's own rules (BR-DE subset).",
        ),
        Format(
            "xrechnung-cii",
            "XRechnung 3.0 (CII)",
            "cii",
            "urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0",
            PEPPOL_PROFILE,
            ("en16931-cii",),
            "German CIUS in UN/CEFACT CII syntax.",
        ),
        Format(
            "factur-x",
            "Factur-X / ZUGFeRD 2 — EN 16931 profile (XML part)",
            "cii",
            "urn:cen.eu:en16931:2017",
            None,
            ("en16931-cii",),
            "This is the factur-x.xml to embed in a PDF/A-3. PDF embedding is on the roadmap.",
        ),
        Format("en16931-ubl", "EN 16931 core (UBL 2.1)", "ubl", "urn:cen.eu:en16931:2017", None, ("en16931-ubl",)),
        Format("en16931-cii", "EN 16931 core (CII D16B)", "cii", "urn:cen.eu:en16931:2017", None, ("en16931-cii",)),
    )
}

# Recommended formats per country. "planned" formats are national syntaxes not built yet.
COUNTRIES: dict[str, dict] = {
    "BE": {"supported": ["peppol-bis-3"], "planned": []},
    "NL": {"supported": ["peppol-bis-3"], "planned": []},
    "LU": {"supported": ["peppol-bis-3"], "planned": []},
    "IE": {"supported": ["peppol-bis-3"], "planned": []},
    "AT": {"supported": ["peppol-bis-3", "en16931-ubl"], "planned": []},
    "DK": {"supported": ["peppol-bis-3"], "planned": ["OIOUBL"]},
    "SE": {"supported": ["peppol-bis-3"], "planned": []},
    "NO": {"supported": ["peppol-bis-3"], "planned": []},
    "FI": {"supported": ["peppol-bis-3"], "planned": ["Finvoice"]},
    "EE": {"supported": ["peppol-bis-3"], "planned": []},
    "HR": {"supported": ["en16931-ubl"], "planned": ["HR CIUS"]},
    "DE": {"supported": ["xrechnung-ubl", "xrechnung-cii", "factur-x"], "planned": ["ZUGFeRD PDF"]},
    "FR": {"supported": ["factur-x", "en16931-ubl", "en16931-cii"], "planned": ["Factur-X PDF", "FR CIUS extensions"]},
    "ES": {"supported": ["en16931-ubl"], "planned": ["Facturae 3.2.2"]},
    "IT": {"supported": [], "planned": ["FatturaPA"]},
    "PL": {"supported": [], "planned": ["KSeF FA(3)"]},
    "GR": {"supported": ["en16931-ubl"], "planned": ["myDATA"]},
    "AE": {"supported": [], "planned": ["PINT AE"]},
    "SA": {"supported": [], "planned": ["ZATCA UBL"]},
    "MY": {"supported": [], "planned": ["MyInvois UBL"]},
    "SG": {"supported": [], "planned": ["PINT SG"]},
    "AU": {"supported": [], "planned": ["PINT A-NZ"]},
    "NZ": {"supported": [], "planned": ["PINT A-NZ"]},
    "JP": {"supported": [], "planned": ["PINT JP"]},
}


def recommended_format(seller_country: str, buyer_country: str) -> str:
    """The buyer's country decides what it can receive; fall back to Peppol BIS."""
    for country in (buyer_country, seller_country):
        info = COUNTRIES.get(country.upper())
        if info and info["supported"]:
            return info["supported"][0]
    return "peppol-bis-3"
