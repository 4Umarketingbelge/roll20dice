import copy
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def be_invoice():
    return json.loads((ROOT / "examples/invoice.json").read_text())


@pytest.fixture
def de_invoice():
    return json.loads((ROOT / "examples/invoice-de.json").read_text())


def base(**overrides):
    """A domestic Belgian invoice that passes every format; tests change one thing at a time."""
    inv = {
        "number": "T-1",
        "issue_date": "2026-12-01",
        "due_date": "2026-12-31",
        "buyer_reference": "REF-1",
        "seller": {
            "name": "Seller BV", "vat_id": "BE0123456749",
            "endpoint": {"scheme": "0208", "id": "0123456749"},
            "address": {"street": "Street 1", "city": "Gent", "postal_code": "9000", "country": "BE"},
            "contact": {"name": "Jan", "phone": "+32 9 000 00 00", "email": "jan@seller.example"},
        },
        "buyer": {
            "name": "Buyer NV", "vat_id": "BE0403019261",
            "endpoint": {"scheme": "0208", "id": "0403019261"},
            "address": {"street": "Street 2", "city": "Antwerpen", "postal_code": "2000", "country": "BE"},
        },
        "lines": [{"name": "Item", "quantity": 2, "unit_price": "10.50", "vat_rate": 21}],
        "payment": {"means_code": "58", "iban": "BE68539007547034", "terms": "30 days"},
    }
    inv = copy.deepcopy(inv)
    inv.update(overrides)
    return inv
