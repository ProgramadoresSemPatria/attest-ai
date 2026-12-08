import re

MIN_LENGTH = 8
MAX_BYTES = 72

# Lowercase and uppercase are ASCII letters; a special character is anything but a letter or digit.
_STRONG = re.compile(rf"(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[\W_]).{{{MIN_LENGTH},}}", re.DOTALL)


def is_strong_password(password: str) -> bool:
    """BR-011: 8+ characters, upper, lower, digit and special character, at most 72 bytes (bcrypt)."""
    return _STRONG.fullmatch(password) is not None and len(password.encode()) <= MAX_BYTES
