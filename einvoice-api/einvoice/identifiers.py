"""Checks for identifiers that break real-world invoices: VAT numbers, IBANs and Peppol ids.

A typo in a VAT number or IBAN is the most common reason a valid-looking e-invoice
is rejected or paid to nowhere, so these are checked with their checksums, not only
their shape.
"""
from __future__ import annotations

import re

# Electronic Address Scheme (EAS) codes most used on Peppol, with a label.
# The official list is longer; unknown codes get a warning, not an error.
EAS = {
    "0002": "FR SIRENE",
    "0007": "SE Organisationsnummer",
    "0009": "FR SIRET",
    "0060": "DUNS",
    "0088": "GLN (GS1)",
    "0096": "DK P-number",
    "0106": "NL KvK",
    "0130": "EU institutions",
    "0135": "IT SIA",
    "0151": "AU ABN",
    "0183": "CH UIDB",
    "0184": "DK CVR",
    "0188": "JP Corporate number",
    "0190": "NL OIN",
    "0191": "EE company code",
    "0192": "NO Organisasjonsnummer",
    "0195": "SG UEN",
    "0196": "IS Kennitala",
    "0198": "DK SE number",
    "0201": "IT IPA",
    "0204": "DE Leitweg-ID",
    "0208": "BE Enterprise number",
    "0209": "GS1 identification keys",
    "0210": "IT Codice Fiscale",
    "0211": "IT Partita IVA",
    "0212": "FI organisation id",
    "0213": "FI VAT",
    "0215": "FI Net service id",
    "0216": "FI OVTcode",
    "0221": "JP Invoice registration number",
    "0230": "MY National e-invoicing framework",
    "0235": "AE TIN",
    "0240": "BE Register of legal persons",
    "0242": "OpenPeppol service provider",
    "9901": "DK CPR",
    "9910": "HU VAT",
    "9913": "EU Business Registers Network",
    "9914": "AT Umsatzsteuer-ID",
    "9915": "AT Verwaltungsorgane",
    "9918": "IBAN",
    "9919": "AT Firmenbuch",
    "9920": "ES VAT",
    "9922": "AD VAT",
    "9923": "AL VAT",
    "9924": "BA VAT",
    "9925": "BE VAT",
    "9926": "BG VAT",
    "9927": "CH VAT",
    "9928": "CY VAT",
    "9929": "CZ VAT",
    "9930": "DE VAT",
    "9931": "EE VAT",
    "9932": "GB VAT",
    "9933": "GR VAT",
    "9934": "HR VAT",
    "9935": "IE VAT",
    "9936": "LI VAT",
    "9937": "LT VAT",
    "9938": "LU VAT",
    "9939": "LV VAT",
    "9940": "MC VAT",
    "9941": "ME VAT",
    "9942": "MK VAT",
    "9943": "MT VAT",
    "9944": "NL VAT",
    "9945": "PL VAT",
    "9946": "PT VAT",
    "9947": "RO VAT",
    "9948": "RS VAT",
    "9949": "SI VAT",
    "9950": "SK VAT",
    "9951": "SM VAT",
    "9952": "TR VAT",
    "9953": "VA VAT",
    "9957": "FR VAT",
    "9959": "US EIN",
    "AN": "OFTP (ODETTE)",
    "AQ": "X.400",
    "AS": "AS2",
    "AU": "File transfer",
    "EM": "Electronic mail",
}

# ISO 3166-1 alpha-2 country codes used as VAT prefixes ("EL" is Greece in VAT numbers).
_VAT_PREFIX = re.compile(r"^(EL|XI|[A-Z]{2})[0-9A-Z+*]{2,13}$")


def _digits(s: str) -> list[int]:
    return [int(c) for c in s]


def _luhn_ok(number: str) -> bool:
    total = 0
    for i, d in enumerate(reversed(_digits(number))):
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _mod97_be(number: str) -> bool:
    return 97 - int(number[:8]) % 97 == int(number[8:])


def _de(number: str) -> bool:
    product = 10
    for d in _digits(number[:8]):
        s = (d + product) % 10 or 10
        product = (2 * s) % 11
    check = 11 - product
    return (0 if check == 10 else check) == int(number[8])


def _fr(body: str) -> bool:
    key, siren = body[:2], body[2:]
    if not key.isdigit():
        return True  # alphanumeric keys use another algorithm; accept the shape
    return int(key) == (12 + 3 * (int(siren) % 97)) % 97


def _nl(body: str) -> bool:
    digits = body[:9]
    weighted = sum(d * w for d, w in zip(_digits(digits[:8]), range(9, 1, -1))) - int(digits[8])
    if weighted % 11 == 0:
        return True
    # sole-proprietor numbers since 2020 use ISO 7064 mod 97 over "NL" + body
    converted = "".join(str(ord(c) - 55) if c.isalpha() else c for c in "NL" + body)
    return int(converted) % 97 == 1


def _pl(number: str) -> bool:
    weights = (6, 5, 7, 2, 3, 4, 5, 6, 7)
    check = sum(d * w for d, w in zip(_digits(number[:9]), weights)) % 11
    return check != 10 and check == int(number[9])


def _at(body: str) -> bool:
    d = _digits(body[1:])

    def cross(n: int) -> int:
        return n // 10 + n % 10

    s = d[0] + cross(2 * d[1]) + d[2] + cross(2 * d[3]) + d[4] + cross(2 * d[5]) + d[6]
    return (10 - (s + 4) % 10) % 10 == d[7]


# prefix -> (shape of the part after the prefix, checksum or None)
_VAT_RULES = {
    "BE": (r"[01]\d{9}", _mod97_be),
    "DE": (r"\d{9}", _de),
    "FR": (r"[0-9A-HJ-NP-Z]{2}\d{9}", _fr),
    "NL": (r"\d{9}B\d{2}", _nl),
    "PL": (r"\d{10}", _pl),
    "IT": (r"\d{11}", _luhn_ok),
    "AT": (r"U\d{8}", _at),
    "ES": (r"[0-9A-Z]\d{7}[0-9A-Z]", None),
    "LU": (r"\d{8}", lambda n: int(n[:6]) % 89 == int(n[6:])),
    "DK": (r"\d{8}", lambda n: sum(d * w for d, w in zip(_digits(n), (2, 7, 6, 5, 4, 3, 2, 1))) % 11 == 0),
    "SE": (r"\d{10}01", lambda n: _luhn_ok(n[:10])),
    "FI": (r"\d{8}", lambda n: (11 - sum(d * w for d, w in zip(_digits(n[:7]), (7, 9, 10, 5, 8, 4, 2))) % 11) % 11 == int(n[7])),
    "PT": (r"\d{9}", lambda n: (lambda r: (0 if r < 2 else 11 - r) == int(n[8]))(sum(d * w for d, w in zip(_digits(n[:8]), range(9, 1, -1))) % 11)),
}


def check_vat(vat_id: str) -> str | None:
    """Return a problem description, or None if the VAT number looks right."""
    vat = vat_id.replace(" ", "").upper()
    if not _VAT_PREFIX.match(vat):
        return "must start with a 2-letter country prefix (e.g. BE, DE, FR, EL for Greece)"
    prefix, body = vat[:2], vat[2:]
    rule = _VAT_RULES.get(prefix)
    if not rule:
        return None
    shape, checksum = rule
    if not re.fullmatch(shape, body):
        return f"wrong format for a {prefix} VAT number"
    if checksum and not checksum(body):
        return "checksum is wrong (typo?)"
    return None


def check_iban(iban: str) -> str | None:
    value = iban.replace(" ", "").upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", value):
        return "wrong IBAN format"
    rearranged = value[4:] + value[:4]
    numeric = "".join(str(int(c, 36)) for c in rearranged)
    if int(numeric) % 97 != 1:
        return "IBAN checksum is wrong (typo?)"
    return None


def _gln(n: str) -> bool:
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(_digits(n[:-1]))))
    return (10 - total % 10) % 10 == int(n[-1])


def _no_org(n: str) -> bool:
    r = sum(d * w for d, w in zip(_digits(n[:8]), (3, 2, 7, 6, 5, 4, 3, 2))) % 11
    check = 0 if r == 0 else 11 - r
    return check != 10 and check == int(n[8])


# scheme -> (shape, checksum); used for endpoint ids and legal ids
_SCHEME_RULES = {
    "0002": (r"\d{9}", _luhn_ok),
    "0007": (r"\d{10}", _luhn_ok),
    "0009": (r"\d{14}", _luhn_ok),
    "0088": (r"\d{13}", _gln),
    "0106": (r"\d{8}", None),
    "0184": (r"\d{8}", None),
    "0192": (r"\d{9}", _no_org),
    "0208": (r"[01]\d{9}", _mod97_be),
    "0151": (r"\d{11}", None),
}


def check_scheme_id(scheme: str, identifier: str) -> str | None:
    """Check an identifier against its EAS / ICD scheme. VAT schemes (99xx) use the VAT check."""
    if scheme not in EAS:
        return f"scheme '{scheme}' is not a known Peppol EAS code"
    if scheme.startswith("99") and "VAT" in EAS[scheme]:
        problem = check_vat(identifier)
        return f"VAT number {problem}" if problem else None
    rule = _SCHEME_RULES.get(scheme)
    if not rule:
        return None
    shape, checksum = rule
    if not re.fullmatch(shape, identifier):
        return f"wrong format for {EAS[scheme]}"
    if checksum and not checksum(identifier):
        return f"checksum of the {EAS[scheme]} is wrong (typo?)"
    return None
