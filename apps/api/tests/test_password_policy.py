import pytest

from src.domain.policies.password import is_strong_password


@pytest.mark.parametrize(
    "password", ["Strong-pass-1", "Aa1!aaaa", "Ação-forte-9", "Strong pass 1", "Strong_pass1"]
)
def test_br011_accepts_strong_passwords(password: str) -> None:
    assert is_strong_password(password)


@pytest.mark.parametrize(
    "password",
    [
        "Aa1!aaa",  # 7 characters
        "strong-pass-1",  # no uppercase
        "STRONG-PASS-1",  # no lowercase
        "Strong-pass-x",  # no digit
        "Strongpass1",  # no special character
        "ÇÃÕ-forte-9",  # uppercase must be A-Z
        "Aa1!" + "a" * 69,  # 73 bytes
        "Aa1!" + "é" * 35,  # 39 characters but 74 bytes
    ],
)
def test_br011_refuses_weak_or_oversized_passwords(password: str) -> None:
    assert not is_strong_password(password)
