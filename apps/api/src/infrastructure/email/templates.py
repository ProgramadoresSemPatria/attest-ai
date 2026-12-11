"""E-mail bodies, in pt-BR. Only text: who gets which e-mail is decided by the use cases."""


def _layout(title: str, body: str) -> str:
    return (
        '<div lang="pt-BR" style="font-family: Arial, sans-serif; max-width: 480px; margin: 0 auto;">'
        f"<h2>{title}</h2>{body}"
        '<p style="color: #666; font-size: 12px;">Se você não pediu isto, ignore este e-mail.</p>'
        "</div>"
    )


def _code(code: str) -> str:
    return f'<p style="font-size: 28px; font-weight: bold; letter-spacing: 6px;">{code}</p>'


def verification_code(code: str) -> tuple[str, str]:
    body = "<p>Use este código para confirmar seu e-mail no attest.ai. Ele expira em 15 minutos.</p>"
    return "Confirme seu e-mail - attest.ai", _layout("Confirme seu e-mail", body + _code(code))


def reset_code(code: str) -> tuple[str, str]:
    body = "<p>Use este código para definir uma nova senha no attest.ai. Ele expira em 10 minutos.</p>"
    return "Redefina sua senha - attest.ai", _layout("Redefina sua senha", body + _code(code))


def account_exists() -> tuple[str, str]:
    body = (
        "<p>Alguém tentou criar uma conta no attest.ai com este e-mail, mas ele já tem uma. "
        "Se foi você, entre com sua senha, com Google ou com GitHub, peça um novo código de confirmação "
        "ou redefina sua senha.</p>"
    )
    return "Tentativa de cadastro - attest.ai", _layout("Você já tem uma conta", body)
