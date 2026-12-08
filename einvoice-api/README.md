# einvoice — e-invoices that pass the official rules, from one simple JSON

E-invoicing is becoming mandatory in dozens of countries (Peppol in Belgium and the Nordics,
XRechnung in Germany, Factur-X in France, more every year). Each one has its own XML format and
hundreds of business rules. **einvoice** hides all of that behind one JSON shape:

* **`POST /v1/convert`** — JSON in, a compliant e-invoice out:
  Peppol BIS Billing 3.0, XRechnung 3.0 (UBL and CII), Factur-X / ZUGFeRD (EN 16931 profile),
  EN 16931 core (UBL and CII).
* **`POST /v1/check`** — send a *received* UBL or CII e-invoice; get its data as JSON plus every
  problem in plain language: wrong totals, mistyped IBAN or VAT number, broken official rules.
* **`POST /v1/validate`** — check the JSON and get the totals before you generate anything.

Every document is checked against the **official artefacts** before it is returned:
the OASIS UBL 2.1 / UN/CEFACT CII D16B XML schemas, the CEN EN 16931 Schematron rules and the
OpenPeppol BIS 3.0 rules. On top of that, einvoice checks what the official rules do not:
VAT number and IBAN checksums (catching typos before the invoice is sent or paid), and
recalculates every amount.

## Quick start

```bash
pip install -r requirements.txt
python -m einvoice fetch-rules          # once: downloads + compiles the official rules (~60 MB)
python -m einvoice convert examples/invoice.json -f peppol-bis-3 -o invoice.xml
python -m einvoice check invoice.xml
uvicorn einvoice.api:app --port 8000     # API with interactive docs at http://localhost:8000/docs
```

Docker (rules are baked into the image):

```bash
docker build -t einvoice . && docker run -p 8000:8000 -e EINVOICE_API_KEYS=change-me einvoice
```

## The JSON

```json
{
  "number": "INV-2026-0042",
  "issue_date": "2026-12-08",
  "due_date": "2027-01-07",
  "buyer_reference": "PO-7781",
  "seller": {
    "name": "Pixel Studio SRL", "vat_id": "BE0123456749",
    "endpoint": {"scheme": "0208", "id": "0123456749"},
    "address": {"street": "Rue de la Loi 16", "city": "Brussels", "postal_code": "1000", "country": "BE"}
  },
  "buyer": {
    "name": "Client NV", "vat_id": "BE0403019261",
    "endpoint": {"scheme": "0208", "id": "0403019261"},
    "address": {"city": "Antwerp", "postal_code": "2000", "country": "BE"}
  },
  "lines": [
    {"name": "Consulting", "quantity": 10, "unit_code": "HUR", "unit_price": 95, "vat_rate": 21}
  ],
  "payment": {"iban": "BE68539007547034", "terms": "30 days"}
}
```

Also supported: credit notes (`"type": "credit_note"` + `preceding_invoice`), document-level
discounts and charges (`allowances_charges`), line discounts/charges, prepaid amounts, rounding,
price base quantities, and all EN 16931 VAT categories: standard (`S`), zero (`Z`), exempt (`E` with a
reason in `exemption_reasons`), reverse charge (`AE`), intra-community (`K`), export (`G`), not subject
(`O`), plus `B`, `L`, `M`. Amounts are exact decimals; send them as strings or numbers.

Leave out `format` and einvoice picks the right one for the buyer's country (`GET /v1/countries`).

## API

| Method | Path | What it does |
|---|---|---|
| POST | `/v1/convert?format=peppol-bis-3` | JSON → XML. Returns a JSON report with `xml`, or the XML itself with `Accept: application/xml`. `422` with the problems if the invoice is not valid. |
| POST | `/v1/check` | Raw XML body (UBL Invoice/CreditNote or CII). Detects the format, extracts the data, reports problems. |
| POST | `/v1/validate?format=…` | Checks the JSON, returns totals. |
| GET | `/v1/formats`, `/v1/countries`, `/health` | Metadata, and which official rule sets are installed. |

Set `EINVOICE_API_KEYS=key1,key2` to require an `X-API-Key` header.

Every problem has a stable code, its source and a location:

```json
{"code": "BR-CO-16", "severity": "error", "path": "Invoice/LegalMonetaryTotal/PayableAmount",
 "message": "[BR-CO-16]-Amount due for payment (BT-115) = Invoice total amount with VAT ...",
 "source": "EN 16931 (UBL)"}
```

## How it is verified

`pytest` runs 166 tests, including:

* 10 invoice scenarios (multi-rate with discounts and shipping, credit note, reverse charge,
  intra-community supply, export, exempt, not subject to VAT, negative lines and rounding in USD…)
  × 6 formats, each generated document passing the XML schema and the official EN 16931 / Peppol
  rules with **zero** findings;
* the same 60 documents read back by `/v1/check` with identical totals;
* tampering tests (changed amount, mistyped IBAN, broken date), garbage input and XXE protection.

All 42 official EN 16931 and Peppol sample invoices are read by `/v1/check`; the only one reported invalid is a sample that the official Peppol rules themselves reject.

Official rule versions (pinned in `einvoice/rules.py`): EN 16931 validation artefacts
`validation-1.3.17`, Peppol BIS Billing `3.1.0`, UBL 2.1, CII D16B.

## Limits of this version (roadmap)

* XRechnung: the EN 16931 rules and the main German rules (BR-DE-1…15) are checked; the full KoSIT
  Schematron is not bundled yet.
* Factur-X / ZUGFeRD: produces the XML; embedding it into a PDF/A-3 is next.
* National formats not built yet: Poland KSeF FA(3), Italy FatturaPA, Spain Facturae, PINT
  (UAE, Singapore, Australia/NZ, Japan, Malaysia), Saudi ZATCA.
* Sending over Peppol requires a certified access point; einvoice prepares and checks the document.

## Licences

einvoice's own code belongs to the repository owner. The official artefacts are downloaded at install time from their
publishers (EN 16931 artefacts: EUPL 1.2; Peppol rules: OpenPeppol; UBL: OASIS) and are not
part of this repository.
