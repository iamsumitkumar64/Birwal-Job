import os
import logging
from pathlib import Path
from fastapi_mail import ConnectionConfig, FastMail, MessageSchema, MessageType
from infrastructure.database.config.config import settings
from infrastructure.email_client.formatter import ensure_html_formatted

logger = logging.getLogger("email_client")

class EmailClient:
    def __init__(
        self,
        mail_username: str | None = None,
        mail_password: str | None = None,
        mail_from: str | None = None,
        mail_server: str | None = None,
        mail_port: int | None = None,
        mail_from_name: str | None = None,
    ):
        username = mail_username or settings.MAIL_USERNAME
        password = mail_password or settings.MAIL_PASSWORD
        sender_from = mail_from or mail_username or settings.MAIL_FROM
        server = mail_server or settings.MAIL_SERVER
        port = mail_port or settings.MAIL_PORT
        from_name = mail_from_name or settings.MAIL_FROM_NAME

        # Determine whether to use local Mailpit (for testing) or real SMTP (e.g. Gmail)
        if settings.USE_MAILPIT:
            self.conf = ConnectionConfig(
                MAIL_USERNAME="test",
                MAIL_PASSWORD="test",
                MAIL_FROM=sender_from,
                MAIL_PORT=settings.MAILPIT_PORT,
                MAIL_SERVER=settings.MAILPIT_HOST,
                MAIL_STARTTLS=False,
                MAIL_SSL_TLS=False,
                USE_CREDENTIALS=False,
                VALIDATE_CERTS=False,
            )
        else:
            self.conf = ConnectionConfig(
                MAIL_USERNAME=username,
                MAIL_PASSWORD=password,
                MAIL_FROM=sender_from,
                MAIL_PORT=port,
                MAIL_SERVER=server,
                MAIL_FROM_NAME=from_name,
                MAIL_STARTTLS=True,
                MAIL_SSL_TLS=False,
                USE_CREDENTIALS=True,
                VALIDATE_CERTS=True,
            )
        self.fastmail = FastMail(self.conf)

    async def send_email(
        self,
        recipient_email: str,
        subject: str,
        body_html: str,
        resume_attachment_path: str | None = None,
    ) -> bool:
        """
        Send a single personalized email with optional resume attachment.
        """
        attachments = []
        if resume_attachment_path and os.path.exists(resume_attachment_path):
            attachments.append(str(os.path.abspath(resume_attachment_path)))

        formatted_body_html = ensure_html_formatted(body_html)

        message = MessageSchema(
            subject=subject,
            recipients=[recipient_email],
            body=formatted_body_html,
            subtype=MessageType.html,
            attachments=attachments,
        )

        try:
            await self.fastmail.send_message(message)
            return True
        except Exception as e:
            logger.error(f"Failed to deliver email to {recipient_email}: {e}")
            raise e

