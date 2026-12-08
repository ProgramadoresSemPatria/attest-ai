"""E-mail bodies. Only text: who gets which e-mail is decided by the use cases."""


def _layout(title: str, body: str) -> str:
    return (
        '<div style="font-family: Arial, sans-serif; max-width: 480px; margin: 0 auto;">'
        f"<h2>{title}</h2>{body}"
        '<p style="color: #666; font-size: 12px;">If you did not ask for this, ignore this e-mail.</p>'
        "</div>"
    )


def _code(code: str) -> str:
    return f'<p style="font-size: 28px; font-weight: bold; letter-spacing: 6px;">{code}</p>'


def verification_code(code: str) -> tuple[str, str]:
    body = "<p>Use this code to confirm your e-mail on attest.ai. It expires in 15 minutes.</p>"
    return "Confirm your e-mail - attest.ai", _layout("Confirm your e-mail", body + _code(code))


def reset_code(code: str) -> tuple[str, str]:
    body = "<p>Use this code to set a new password on attest.ai. It expires in 10 minutes.</p>"
    return "Reset your password - attest.ai", _layout("Reset your password", body + _code(code))


def account_exists() -> tuple[str, str]:
    body = (
        "<p>Someone tried to create an attest.ai account with this e-mail, but it already has one. "
        "If it was you, log in, ask for a new confirmation code or reset your password.</p>"
    )
    return "Sign-up attempt - attest.ai", _layout("You already have an account", body)
