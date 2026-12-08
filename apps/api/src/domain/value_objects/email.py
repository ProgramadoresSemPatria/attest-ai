def normalize_email(email: str) -> str:
    """One account per mailbox: `Ana@X.com` and `ana@x.com` are the same e-mail."""
    return email.strip().lower()
