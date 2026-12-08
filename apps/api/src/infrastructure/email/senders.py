import logging

from src.infrastructure.email import templates

logger = logging.getLogger(__name__)


class ConsoleMailer:
    """Outside prod, when Resend is not configured: prints the e-mail, code included, instead of sending it.

    Prod never uses it: without Resend (D-07) prod has no mailer and auth stays off.
    """

    async def send_verification_code(self, to: str, code: str) -> None:
        self._print(to, *templates.verification_code(code))

    async def send_reset_code(self, to: str, code: str) -> None:
        self._print(to, *templates.reset_code(code))

    async def send_account_exists(self, to: str) -> None:
        self._print(to, *templates.account_exists())

    def _print(self, to: str, subject: str, html: str) -> None:
        logger.warning("[dev e-mail] to=%s subject=%s %s", to, subject, html)
