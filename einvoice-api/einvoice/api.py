"""HTTP API. Run: uvicorn einvoice.api:app --port 8000   (interactive docs at /docs)

Set EINVOICE_API_KEYS="key1,key2" to require an X-API-Key header.
"""
from __future__ import annotations

import os
from typing import Any

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

from . import __version__, official, service
from .formats import COUNTRIES, FORMATS

MAX_BODY = 5 * 1024 * 1024

EXAMPLE = {
    "number": "INV-2026-0042",
    "issue_date": "2026-12-08",
    "due_date": "2027-01-07",
    "buyer_reference": "PO-7781",
    "seller": {
        "name": "Pixel Studio SRL", "vat_id": "BE0123456749",
        "endpoint": {"scheme": "0208", "id": "0123456749"},
        "address": {"street": "Rue de la Loi 16", "city": "Brussels", "postal_code": "1000", "country": "BE"},
    },
    "buyer": {
        "name": "Client NV", "vat_id": "BE0403019261",
        "endpoint": {"scheme": "0208", "id": "0403019261"},
        "address": {"street": "Meir 1", "city": "Antwerp", "postal_code": "2000", "country": "BE"},
    },
    "lines": [{"name": "Consulting", "quantity": 10, "unit_code": "HUR", "unit_price": 95, "vat_rate": 21}],
    "payment": {"iban": "BE68539007547034", "terms": "30 days"},
}

app = FastAPI(
    title="einvoice API",
    version=__version__,
    description=(
        "One JSON in, a compliant e-invoice out: Peppol BIS Billing 3.0, XRechnung 3.0 (UBL/CII), "
        "Factur-X/ZUGFeRD (EN 16931 profile) and EN 16931 core. Every document is checked against the "
        "official EN 16931 and Peppol Schematron rules and the XML schemas before it is returned.\n\n"
        "Received an e-invoice? POST it to /v1/check to find out what is wrong with it, in plain language."
    ),
)


def api_key(x_api_key: str | None = Header(default=None)) -> None:
    keys = {k.strip() for k in os.environ.get("EINVOICE_API_KEYS", "").split(",") if k.strip()}
    if keys and x_api_key not in keys:
        raise HTTPException(status_code=401, detail="Missing or invalid X-API-Key header.")


@app.get("/", include_in_schema=False)
def root() -> dict[str, Any]:
    return {"service": "einvoice", "version": __version__, "docs": "/docs"}


@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "official_rules": official.available()}


@app.get("/v1/formats")
def formats() -> list[dict[str, Any]]:
    return [{"key": f.key, "name": f.name, "syntax": f.syntax, "customization_id": f.customization,
             "official_rules": list(f.official_rules), "note": f.note} for f in FORMATS.values()]


@app.get("/v1/countries")
def countries() -> dict[str, Any]:
    return COUNTRIES


@app.post("/v1/validate", dependencies=[Depends(api_key)])
def validate(invoice: dict = Body(..., examples=[EXAMPLE]),
             format: str | None = Query(None, description="Also apply this format's rules")) -> dict[str, Any]:
    """Check an invoice JSON and return the calculated totals, without producing XML."""
    return service.validate_json(invoice, format)


@app.post("/v1/convert", dependencies=[Depends(api_key)])
def convert(request: Request,
            invoice: dict = Body(..., examples=[EXAMPLE]),
            format: str | None = Query(None, description="Output format; default: best for the buyer's country"),
            official_check: bool = Query(True, alias="official", description="Run the official rules")):
    """JSON in, e-invoice XML out. With `Accept: application/xml` the XML itself is returned."""
    report = service.convert(invoice, format, official_check)
    wants_xml = "application/xml" in request.headers.get("accept", "")
    if not report["valid"]:
        return JSONResponse(report, status_code=422)
    if wants_xml:
        return Response(report["xml"], media_type="application/xml",
                        headers={"X-Einvoice-Format": report["format"]})
    return report


@app.post("/v1/check", dependencies=[Depends(api_key)])
async def check(request: Request,
                official_check: bool = Query(True, alias="official")) -> dict[str, Any]:
    """POST a received UBL or CII e-invoice (raw XML body). Returns its data as JSON and every problem found."""
    body = await request.body()
    if len(body) > MAX_BODY:
        raise HTTPException(status_code=413, detail="Document larger than 5 MB.")
    if not body.strip():
        raise HTTPException(status_code=400, detail="Send the e-invoice XML as the request body.")
    from starlette.concurrency import run_in_threadpool

    return await run_in_threadpool(service.check_xml, body, official_check)
