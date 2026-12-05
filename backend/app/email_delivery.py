import smtplib
from email.message import EmailMessage

from fastapi import HTTPException

from app.config import settings


def ensure_email_delivery_configured() -> None:
    if not settings.smtp_host or not settings.smtp_from_email:
        raise HTTPException(
            status_code=503,
            detail="Email OTP is not configured. Set SMTP_HOST and SMTP_FROM_EMAIL on the API.",
        )
    if bool(settings.smtp_username) != bool(settings.smtp_password):
        raise HTTPException(
            status_code=503,
            detail="Configure both SMTP_USERNAME and SMTP_PASSWORD, or leave both empty.",
        )


def send_email_otp(recipient: str, code: str) -> None:
    ensure_email_delivery_configured()
    message = EmailMessage()
    message["Subject"] = "Your RentSoko verification code"
    message["From"] = settings.smtp_from_email
    message["To"] = recipient
    message.set_content(
        f"Your RentSoko sign-in verification code is {code}.\n\n"
        f"It expires in {settings.otp_expire_minutes} minutes and can only be used once. "
        "If you did not request this code, you can ignore this email."
    )

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            if settings.smtp_starttls:
                smtp.starttls()
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password or "")
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        raise HTTPException(
            status_code=502,
            detail="Could not deliver the verification email. Check SMTP settings and try again.",
        ) from error
