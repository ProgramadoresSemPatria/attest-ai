import logging

from src.infrastructure.email import templates

logger = logging.getLogger(__name__)


class ConsoleMailer:
    """Development only: prints the e-mail, code included, instead of sending it.

    The e-mail provider is still open (D-07 in the PRD); until it is chosen, prod has no mailer.
    """

    async def send_verification_code(self, to: str, code: str) -> None:
        self._print(to, *templates.verification_code(code))

    async def send_reset_code(self, to: str, code: str) -> None:
        self._print(to, *templates.reset_code(code))

    async def send_account_exists(self, to: str) -> None:
        self._print(to, *templates.account_exists())

    def _print(self, to: str, subject: str, html: str) -> None:
        logger.warning("[dev e-mail] to=%s subject=%s %s", to, subject, html)
