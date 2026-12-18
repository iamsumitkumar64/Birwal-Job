import asyncio
import os
import logging
import smtplib
from email.message import EmailMessage
from pathlib import Path
from fastapi_mail import ConnectionConfig, FastMail, MessageSchema, MessageType
from infrastructure.database.config.config import settings
from infrastructure.service.email_client.formatter import ensure_html_formatted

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
        username = (mail_username or settings.MAIL_USERNAME or "").strip()
        password = (mail_password or settings.MAIL_PASSWORD or "").replace(" ", "").strip()
        sender_from = (mail_from or mail_username or settings.MAIL_FROM or "").strip()
        server = (mail_server or settings.MAIL_SERVER or "smtp.gmail.com").strip()
        port = int(mail_port or settings.MAIL_PORT or 587)
        from_name = (mail_from_name or settings.MAIL_FROM_NAME or "").strip()

        self._username = username
        self._password = password
        self._sender_from = sender_from
        self._server = server
        self._port = port
        self._from_name = from_name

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
            if not settings.USE_MAILPIT and "unexpected eof" in str(e).lower():
                logger.warning(f"FastMail EOF for {recipient_email}, retrying via smtplib STARTTLS...")
                await asyncio.to_thread(
                    self._send_via_smtplib,
                    recipient_email,
                    subject,
                    formatted_body_html,
                    attachments,
                )
                return True
            logger.error(f"Failed to deliver email to {recipient_email}: {e}")
            raise e

    def _send_via_smtplib(
        self,
        recipient_email: str,
        subject: str,
        body_html: str,
        attachments: list[str],
    ) -> None:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = f"{self._from_name} <{self._sender_from}>" if self._from_name else self._sender_from
        msg["To"] = recipient_email
        msg.set_content("Please view this email in an HTML-capable client.")
        msg.add_alternative(body_html, subtype="html")
        for att_path in attachments:
            p = Path(att_path)
            if p.exists():
                msg.add_attachment(
                    p.read_bytes(),
                    maintype="application",
                    subtype="pdf",
                    filename=p.name,
                )
        with smtplib.SMTP(self._server, self._port, timeout=20) as smtp:
            smtp.ehlo()
            smtp.starttls()
            smtp.ehlo()
            try:
                smtp.login(self._username, self._password)
            except (smtplib.SMTPAuthenticationError, smtplib.SMTPServerDisconnected) as auth_exc:
                raise RuntimeError(
                    "SMTP authentication failed (Gmail rejected credentials / closed connection). "
                    "Update your 16-character App Password in Profile & Setup."
                ) from auth_exc
            smtp.send_message(msg)

