"""Delivery transports. Secrets and recipient addresses stay in the worker process."""

import os
import smtplib
from email.message import EmailMessage

import httpx


def delivery_mode():
    return "live" if os.getenv("DELIVERY_MODE") == "live" else "preview"


def available(channel, kind):
    if delivery_mode() == "preview":
        return True
    if channel == "email":
        return bool(os.getenv("SMTP_HOST") and os.getenv("SMTP_FROM"))
    if channel == "sms":
        return all(
            os.getenv(name)
            for name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM")
        )
    return all(
        os.getenv(name)
        for name in (
            "META_ACCESS_TOKEN",
            "META_PHONE_NUMBER_ID",
            "META_API_VERSION",
            "WHATSAPP_" + kind.upper() + "_TEMPLATE",
        )
    )


def send(channel, recipient, title, body, kind, variables):
    if channel == "email":
        message = EmailMessage()
        message["To"], message["From"], message["Subject"] = (
            recipient,
            os.environ["SMTP_FROM"],
            title,
        )
        message.set_content(body)
        with smtplib.SMTP(
            os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), timeout=12
        ) as mail:
            mail.starttls()
            if os.getenv("SMTP_USER"):
                mail.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            mail.send_message(message)
        return None
    if channel == "sms":
        sid = os.environ["TWILIO_ACCOUNT_SID"]
        response = httpx.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            auth=(sid, os.environ["TWILIO_AUTH_TOKEN"]),
            data={"To": recipient, "From": os.environ["TWILIO_FROM"], "Body": body},
            timeout=12,
        )
        return response.raise_for_status().json()["sid"]
    template = {
        "name": os.environ["WHATSAPP_" + kind.upper() + "_TEMPLATE"],
        "language": {"code": os.getenv("WHATSAPP_LANGUAGE", "en_US")},
        "components": [
            {
                "type": "body",
                "parameters": [{"type": "text", "text": str(v)} for v in variables],
            }
        ],
    }
    response = httpx.post(
        "https://graph.facebook.com/"
        + os.environ["META_API_VERSION"]
        + "/"
        + os.environ["META_PHONE_NUMBER_ID"]
        + "/messages",
        headers={"Authorization": "Bearer " + os.environ["META_ACCESS_TOKEN"]},
        json={
            "messaging_product": "whatsapp",
            "to": recipient.lstrip("+"),
            "type": "template",
            "template": template,
        },
        timeout=12,
    )
    return response.raise_for_status().json()["messages"][0]["id"]
