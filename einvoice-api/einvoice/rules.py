"""Download the official validation artefacts (pinned versions) and compile the Peppol Schematron.

Sources:
  * CEN/TC 434 EN 16931 validation artefacts  — github.com/ConnectingEurope/eInvoicing-EN16931 (EUPL 1.2)
  * OpenPeppol BIS Billing 3.0 rules           — github.com/OpenPEPPOL/peppol-bis-invoice-3
  * OASIS UBL 2.1 schemas                      — docs.oasis-open.org
  * SchXslt Schematron compiler                — Maven Central (name.dmaus.schxslt)
"""
from __future__ import annotations

import io
import shutil
import urllib.request
import zipfile
from pathlib import Path

from .official import rules_dir

EN16931_TAG = "validation-1.3.17"
PEPPOL_TAG = "3.1.0"
SCHXSLT_VERSION = "1.10.1"

RAW = "https://raw.githubusercontent.com"
EN16931 = f"{RAW}/ConnectingEurope/eInvoicing-EN16931/{EN16931_TAG}"
PEPPOL = f"{RAW}/OpenPEPPOL/peppol-bis-invoice-3/{PEPPOL_TAG}"
CII_XSD = "cii/schema/D16B%20SCRDM%20(Subset)/uncoupled%20clm/CII/uncefact/data/standard"
UBL_ZIP = "https://docs.oasis-open.org/ubl/os-UBL-2.1/UBL-2.1.zip"
SCHXSLT_JAR = (f"https://repo1.maven.org/maven2/name/dmaus/schxslt/schxslt/{SCHXSLT_VERSION}/"
               f"schxslt-{SCHXSLT_VERSION}.jar")


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "einvoice-rules-fetcher"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def _save(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def fetch(log=print) -> Path:
    base = rules_dir()
    base.mkdir(parents=True, exist_ok=True)

    log(f"EN 16931 rules {EN16931_TAG}")
    _save(base / "en16931/EN16931-UBL-validation.xslt", _get(f"{EN16931}/ubl/xslt/EN16931-UBL-validation.xslt"))
    _save(base / "en16931/EN16931-CII-validation.xslt", _get(f"{EN16931}/cii/xslt/EN16931-CII-validation.xslt"))
    for name in ("CrossIndustryInvoice_100pD16B.xsd", "CrossIndustryInvoice_QualifiedDataType_100pD16B.xsd",
                 "CrossIndustryInvoice_ReusableAggregateBusinessInformationEntity_100pD16B.xsd",
                 "CrossIndustryInvoice_UnqualifiedDataType_100pD16B.xsd"):
        _save(base / "xsd/cii" / name, _get(f"{EN16931}/{CII_XSD}/{name}"))

    log("UBL 2.1 schemas (OASIS)")
    with zipfile.ZipFile(io.BytesIO(_get(UBL_ZIP))) as z:
        target = base / "xsd/ubl"
        if target.exists():
            shutil.rmtree(target)
        for member in z.namelist():
            if member.startswith("xsd/") and member.endswith(".xsd"):
                _save(target / member[len("xsd/"):], z.read(member))

    log(f"Peppol BIS 3 rules {PEPPOL_TAG} (compiling Schematron)")
    jar = base / f"schxslt-{SCHXSLT_VERSION}"
    if not jar.exists():
        with zipfile.ZipFile(io.BytesIO(_get(SCHXSLT_JAR))) as z:
            z.extractall(jar)
    from saxonche import PySaxonProcessor

    with PySaxonProcessor(license=False) as proc:
        compiler = proc.new_xslt30_processor().compile_stylesheet(
            stylesheet_file=str(jar / "xslt/2.0/pipeline-for-svrl.xsl"))
        for syntax in ("UBL", "CII"):
            sch = base / f"peppol/PEPPOL-EN16931-{syntax}.sch"
            _save(sch, _get(f"{PEPPOL}/rules/sch/PEPPOL-EN16931-{syntax}.sch"))
            compiler.transform_to_file(source_file=str(sch), output_file=str(sch.with_suffix(".xslt")))

    (base / "VERSIONS.txt").write_text(
        f"EN16931 {EN16931_TAG}\nPeppol BIS Billing {PEPPOL_TAG}\nUBL 2.1 (OASIS)\nSchXslt {SCHXSLT_VERSION}\n")
    log(f"Rules ready in {base}")
    return base
