import pytest

from umail.render.addresses import format_address


@pytest.mark.parametrize(
    ("name", "address", "expected"),
    [
        ("", "a@x.com", "a@x.com"),
        ("Ana", "a@x.com", "Ana <a@x.com>"),
        ("  Ana   Maria ", "a@x.com", "Ana Maria <a@x.com>"),
        ("Ludwig, Patricia", "p@x.com", '"Ludwig, Patricia" <p@x.com>'),
        ("Dr. Who", "w@x.com", '"Dr. Who" <w@x.com>'),
        ('Say "hi"', "s@x.com", '"Say \\"hi\\"" <s@x.com>'),
        ("José Faturação", "j@x.com", "José Faturação <j@x.com>"),
    ],
)
def test_format_address(name: str, address: str, expected: str) -> None:
    assert format_address(name, address) == expected
