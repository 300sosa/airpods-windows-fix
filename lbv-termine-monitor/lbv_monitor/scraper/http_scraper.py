"""Leichtgewichtiger Scraper auf Basis von requests + BeautifulSoup.

Wird als erste, schnelle Strategie versucht (siehe Anforderung 2: "Falls
Requests + BeautifulSoup ausreichen, bevorzuge diese Lösung"). Reicht die
einfache HTTP-Anfrage nicht aus - etwa weil der Kalender per JavaScript
nachgeladen wird, oder weil eine Bot-Schutzmaßnahme eine automatisierte
Anfrage ohne echten Browser blockiert (z.B. HTTP 403, eine JS-Challenge-Seite
oder ein Captcha) - wirft diese Klasse `RequiresBrowserError`. Der Aufrufer
(siehe monitor.py) fängt das ab und wechselt transparent auf den
Playwright-Browser-Scraper.

Wichtig: Es werden hier ausschließlich normale, öffentlich abrufbare HTML-
Seiten gelesen, wie sie auch ein Browser abrufen würde. Es wird keinerlei
Schutzmaßnahme (Captcha, Login, Ratenbegrenzung) umgangen - wird eine
Blockade erkannt, wird sauber auf den Browser-Scraper wechselt, welcher die
Seite exakt wie ein normaler Nutzer aufruft.
"""
from __future__ import annotations

import logging
from typing import List, Optional

import requests

from ..models import Appointment
from ..retry import network_retry
from .exceptions import RequiresBrowserError
from .parsing import find_available_appointments, page_has_no_slots

logger = logging.getLogger("lbv_monitor.scraper.http")

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

# Anzeichen dafür, dass eine simple HTTP-Anfrage nicht ausreicht und stattdessen
# ein echter Browser (Playwright) benötigt wird.
BOT_PROTECTION_MARKERS = [
    "captcha",
    "cloudflare",
    "bitte aktivieren sie javascript",
    "please enable javascript",
    "access denied",
    "just a moment",
]


class HttpScraper:
    def __init__(
        self,
        *,
        timeout_seconds: int = 30,
        max_retries: int = 3,
        backoff_base_seconds: float = 2.0,
    ):
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.backoff_base_seconds = backoff_base_seconds
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)

    def fetch_appointments(
        self,
        url: str,
        service_name: str,
        extra_no_slots_phrases: Optional[List[str]] = None,
    ) -> List[Appointment]:
        html = self._get(url)
        self._raise_if_bot_protected(html)

        text = _visible_text(html)
        if page_has_no_slots(text, extra_no_slots_phrases):
            logger.info("HTTP-Scraper: Seite meldet explizit 'keine Termine frei'.")
            return []

        appointments = find_available_appointments(html, service_name, url)
        logger.info("HTTP-Scraper: %d möglicher Termin-Kandidat(en) gefunden.", len(appointments))
        return appointments

    def _get(self, url: str) -> str:
        retry_decorator = network_retry(
            max_attempts=self.max_retries,
            backoff_base_seconds=self.backoff_base_seconds,
            exceptions=(requests.exceptions.RequestException,),
        )
        return retry_decorator(self._get_once)(url)

    def _get_once(self, url: str) -> str:
        response = self.session.get(url, timeout=self.timeout_seconds)
        if response.status_code in (403, 429) or response.status_code >= 500:
            raise RequiresBrowserError(
                f"HTTP {response.status_code} von {url} - "
                "vermutlich Bot-Schutz oder JS-Anforderung. Wechsle ggf. auf Browser-Scraper."
            )
        response.raise_for_status()
        return response.text

    @staticmethod
    def _raise_if_bot_protected(html: str) -> None:
        lowered = html.lower()
        if any(marker in lowered for marker in BOT_PROTECTION_MARKERS):
            raise RequiresBrowserError(
                "Seite enthält Hinweise auf Bot-Schutz/JavaScript-Anforderung."
            )
        if len(lowered.strip()) < 200:
            # Verdächtig kurze Antwort -> vermutlich eine leere JS-Shell.
            raise RequiresBrowserError(
                "Antwort der Website ist ungewöhnlich kurz - vermutlich wird "
                "der Inhalt per JavaScript nachgeladen."
            )


def _visible_text(html: str) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return soup.get_text(" ", strip=True)
