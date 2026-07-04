"""Versendet Benachrichtigungen über die Telegram Bot API.

Verwendet die einfache HTTPS-API von Telegram (kein SDK nötig):
https://core.telegram.org/bots/api#sendmessage
"""
from __future__ import annotations

import html
import logging

import requests

from .models import Appointment
from .retry import network_retry

logger = logging.getLogger("lbv_monitor.telegram")

TELEGRAM_API_URL = "https://api.telegram.org/bot{token}/sendMessage"

MESSAGE_TEMPLATE = (
    "🚨 Neuer LBV-Termin gefunden!\n\n"
    "Dienstleistung: {service}\n\n"
    "Datum: {date}\n\n"
    "Uhrzeit: {time}\n\n"
    "Link: {url}"
)


class TelegramNotifier:
    def __init__(
        self,
        bot_token: str,
        chat_id: str,
        *,
        timeout_seconds: int = 30,
        max_retries: int = 3,
        backoff_base_seconds: float = 2.0,
    ):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.backoff_base_seconds = backoff_base_seconds

    def send_appointment_alert(self, appointment: Appointment) -> None:
        message = MESSAGE_TEMPLATE.format(
            service=html.escape(appointment.service),
            date=appointment.appointment_date.strftime("%d.%m.%Y"),
            time=html.escape(appointment.time) if appointment.time else "unbekannt",
            url=html.escape(appointment.url),
        )
        self._send(message)

    def send_text(self, message: str) -> None:
        """Für allgemeine Statusmeldungen (z.B. Start-/Fehlermeldungen)."""
        self._send(html.escape(message))

    def _send(self, message: str) -> None:
        retry_decorator = network_retry(
            max_attempts=self.max_retries,
            backoff_base_seconds=self.backoff_base_seconds,
            exceptions=(requests.exceptions.RequestException,),
        )
        retry_decorator(self._send_once)(message)

    def _send_once(self, message: str) -> None:
        url = TELEGRAM_API_URL.format(token=self.bot_token)
        response = requests.post(
            url,
            data={
                "chat_id": self.chat_id,
                "text": message,
                "parse_mode": "HTML",
                "disable_web_page_preview": False,
            },
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
        if not payload.get("ok"):
            raise RuntimeError(f"Telegram-API meldete einen Fehler: {payload}")
        logger.info("Telegram-Nachricht erfolgreich gesendet.")
