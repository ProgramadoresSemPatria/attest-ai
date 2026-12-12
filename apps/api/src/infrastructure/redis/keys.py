"""Every Redis key the API writes, in one place."""

from src.application.ports.auth import CodePurpose


def refresh(digest: str) -> str:
    return f"refresh:{digest}"


def refresh_family(family: str) -> str:
    return f"refresh_family:{family}"


def refresh_spent(digest: str) -> str:
    return f"refresh_spent:{digest}"


def code(purpose: CodePurpose, email: str) -> str:
    return f"code:{purpose}:{email}"


def code_attempts(purpose: CodePurpose, email: str) -> str:
    return f"code_attempts:{purpose}:{email}"


def attempts(key: str) -> str:
    return f"attempts:{key}"


def ai_circuit_open(provider: str) -> str:
    return f"ai_circuit_open:{provider}"


def ai_circuit_cooldown(provider: str) -> str:
    return f"ai_circuit_cooldown:{provider}"


def job_lock(name: str) -> str:
    return f"job_lock:{name}"
