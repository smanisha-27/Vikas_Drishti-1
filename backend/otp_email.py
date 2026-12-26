"""SMTP delivery of email verification codes.

Settings come from Streamlit secrets or environment variables, using the same
names as the corporator notification feature: SMTP_HOST, SMTP_PORT, SMTP_USER,
SMTP_PASSWORD, SMTP_FROM. Codes are never written to logs.
"""
from __future__ import annotations

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

log = logging.getLogger(__name__)


def setting(name: str, default: str = "") -> str:
    try:
        import streamlit as st
        value = st.secrets.get(name, "")
    except Exception:  # no secrets file
        value = ""
    return str(value or os.getenv(name, default) or "").strip()


def smtp_configured() -> bool:
    sender = setting("SMTP_FROM") or setting("SMTP_USER")
    return all([setting("SMTP_HOST"), setting("SMTP_USER"), setting("SMTP_PASSWORD"), sender])


def verification_required() -> bool:
    """Strict mode for public deployments: no account without a verified email."""
    return setting("AUTH_REQUIRE_EMAIL_VERIFICATION").lower() in ("1", "true", "yes", "on")


def send_otp_email(recipient: str, code: str, minutes: int) -> bool:
    """True only if the SMTP server accepted the message."""
    if not smtp_configured():
        return False
    message = EmailMessage()
    message["From"] = setting("SMTP_FROM") or setting("SMTP_USER")
    message["To"] = recipient
    message["Subject"] = "Your Vikas Drishti verification code"
    message.set_content(
        f"Your Vikas Drishti verification code is {code}.\n\n"
        f"It expires in {minutes} minutes. If you did not request an account, ignore this email."
    )
    try:
        port = int(setting("SMTP_PORT", "587"))
        context = ssl.create_default_context()
        if port == 465:
            with smtplib.SMTP_SSL(setting("SMTP_HOST"), port, timeout=20, context=context) as server:
                server.login(setting("SMTP_USER"), setting("SMTP_PASSWORD"))
                server.send_message(message)
        else:
            with smtplib.SMTP(setting("SMTP_HOST"), port, timeout=20) as server:
                server.starttls(context=context)
                server.login(setting("SMTP_USER"), setting("SMTP_PASSWORD"))
                server.send_message(message)
        return True
    except Exception as exc:  # log the error class only: no code, address or credentials
        log.warning("Verification email could not be sent (%s).", type(exc).__name__)
        return False
