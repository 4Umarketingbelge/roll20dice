import pytest

from einvoice.identifiers import check_iban, check_scheme_id, check_vat


@pytest.mark.parametrize("vat", [
    "BE0123456749", "BE0403019261", "DE136695976", "FR40303265045", "NL004495445B01", "ATU13585627",
    "IT00743110157", "LU26375245", "DK13585628", "FI20774740", "PT501964843", "SE556188840401",
    "PL5260250995", "ESA12345678", "GB123456789", "EL094259216",
])
def test_valid_vat(vat):
    assert check_vat(vat) is None


@pytest.mark.parametrize("vat,needle", [
    ("BE0123456748", "checksum"), ("DE136695977", "checksum"), ("FR41303265045", "checksum"),
    ("PL5260250994", "checksum"), ("0123456749", "prefix"), ("BE12345", "format"), ("ATU13585628", "checksum"),
])
def test_invalid_vat(vat, needle):
    assert needle in check_vat(vat)


def test_iban():
    assert check_iban("BE68539007547034") is None
    assert check_iban("DE89 3704 0044 0532 0130 00") is None
    assert "checksum" in check_iban("BE68539007547035")
    assert "format" in check_iban("12345")


def test_scheme_ids():
    assert check_scheme_id("0208", "0123456749") is None
    assert "checksum" in check_scheme_id("0208", "0123456748")
    assert check_scheme_id("0088", "5790000435968") is None
    assert check_scheme_id("9930", "DE136695976") is None
    assert "not a known" in check_scheme_id("1234", "x")
